"""Validation pipeline combining all three layers."""

from typing import Literal
from anthropic import Anthropic

from synth.models import (
    GeneratedExample,
    ValidatedExample,
    ValidationResult,
    AutoValidation,
    HeuristicValidation,
    ErrorCategory,
)
from synth.validation.executor import AutoValidator
from synth.validation.heuristics import HeuristicValidator
from synth.validation.scorer import QualityScorer
from synth.config import settings


class ValidationPipeline:
    """Complete validation pipeline with all three layers."""

    def __init__(
        self,
        db_url: str | None = None,
        client: Anthropic | None = None,
        auto_threshold: float | None = None,
        heuristic_threshold: float | None = None,
        llm_min_score: float | None = None,
        use_heuristics: bool = False,
    ):
        self.auto_validator = AutoValidator(db_url)
        self.heuristic_validator = HeuristicValidator()
        self.quality_scorer = QualityScorer(client)

        self.auto_threshold = auto_threshold or settings.auto_threshold
        self.heuristic_threshold = heuristic_threshold or settings.heuristic_threshold
        self.llm_min_score = llm_min_score or settings.llm_min_score
        self.use_heuristics = use_heuristics

    def validate(
        self,
        example: GeneratedExample,
        skip_llm: bool = False,
    ) -> ValidationResult:
        """Run full validation pipeline on an example."""
        result = ValidationResult(example_id=example.id)

        # Layer 1: Automatic validation
        result.auto = self.auto_validator.validate(example.sql)

        # Early rejection if execution failed
        if not result.auto.execution_ok:
            result.status = "rejected"
            result.rejection_reason = f"Execution failed: {result.auto.error_message}"
            return result

        # Early rejection if syntax failed
        if not result.auto.syntax_ok:
            result.status = "rejected"
            result.rejection_reason = f"Syntax error: {result.auto.error_message}"
            return result

        # Layer 2: Heuristic validation (optional)
        if self.use_heuristics:
            result.heuristics = self.heuristic_validator.validate(
                example, result.auto, None
            )
            if result.heuristics.heuristic_score < self.heuristic_threshold:
                result.status = "review"
                result.rejection_reason = f"Heuristic score {result.heuristics.heuristic_score:.2f} below threshold"
                return result

        # Reject empty results before spending LLM API calls
        if result.auto.row_count == 0:
            result.status = "rejected"
            result.rejection_reason = "Query returned 0 rows"
            return result

        # Layer 3: LLM scoring (if not skipped)
        if not skip_llm:
            result.llm = self.quality_scorer.score(example, result.auto)

            # Final decision based on LLM score
            avg_llm = (
                result.llm.naturalness +
                result.llm.semantic_match +
                result.llm.completeness +
                result.llm.efficiency
            ) / 4.0

            if avg_llm >= self.llm_min_score:
                result.status = "accepted"
            elif avg_llm >= self.llm_min_score - 0.5:
                result.status = "review"
                result.rejection_reason = f"LLM score {avg_llm:.1f} marginal"
            else:
                result.status = "rejected"
                result.rejection_reason = f"LLM score {avg_llm:.1f} < {self.llm_min_score}"
        else:
            # Without LLM, base decision on auto only (configurable thresholds)
            if result.auto.auto_score >= settings.auto_accept_threshold:
                result.status = "accepted"
            elif result.auto.auto_score >= settings.auto_review_threshold:
                result.status = "review"
                result.rejection_reason = f"Auto score {result.auto.auto_score:.2f} below accept threshold"
            else:
                result.status = "rejected"
                result.rejection_reason = f"Auto score {result.auto.auto_score:.2f} too low"

        return result

    def validate_batch(
        self,
        examples: list[GeneratedExample],
        skip_llm: bool = False,
        progress_callback: callable = None,
    ) -> list[tuple[GeneratedExample, ValidationResult]]:
        """Validate a batch of examples."""
        results = []

        for i, example in enumerate(examples):
            validation = self.validate(example, skip_llm=skip_llm)
            results.append((example, validation))

            if progress_callback:
                progress_callback(i + 1, len(examples), validation.status)

        return results

    def should_retry(self, result: ValidationResult) -> bool:
        """Check if an example should be retried."""
        if result.status != "rejected":
            return False

        # Only retry recoverable errors
        if result.auto.error_type and result.auto.error_type.is_recoverable:
            return result.retry_count < settings.max_retries

        return False

    def get_retry_hint(self, result: ValidationResult) -> str | None:
        """Get a hint for retrying generation."""
        if not result.auto.error_type:
            return None

        hints = {
            ErrorCategory.SYNTAX_ERROR: f"Fix SQL syntax error: {result.auto.error_message}",
            ErrorCategory.MISSING_CAST: "Remember: all columns are TEXT. Use CAST(column AS NUMERIC) for numeric operations.",
            ErrorCategory.WRONG_AGGREGATION: "Check the aggregation function matches the question intent.",
            ErrorCategory.INCOMPLETE_FILTER: "Add missing filter conditions based on the question.",
        }

        return hints.get(result.auto.error_type)

    def to_validated_example(
        self,
        example: GeneratedExample,
        result: ValidationResult,
    ) -> ValidatedExample:
        """Convert GeneratedExample to ValidatedExample."""
        return ValidatedExample(
            **example.model_dump(),
            validation=result,
            final_score=result.final_score,
            status=result.status,
        )
