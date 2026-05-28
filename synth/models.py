"""Core data models for synthetic data generation."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field


class Difficulty(str, Enum):
    """Query difficulty levels."""
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ErrorCategory(str, Enum):
    """Categories of validation errors."""
    SYNTAX_ERROR = "syntax_error"
    COLUMN_HALLUCINATION = "column_hallucination"
    TABLE_HALLUCINATION = "table_hallucination"
    WRONG_AGGREGATION = "wrong_aggregation"
    MISSING_CAST = "missing_cast"
    INCOMPLETE_FILTER = "incomplete_filter"
    WRONG_TABLE = "wrong_table"
    OVERKILL_COMPLEXITY = "overkill_complexity"
    TIMEOUT = "timeout"
    EMPTY_RESULT = "empty_result"
    RUNTIME_ERROR = "runtime_error"
    SEMANTIC_MISMATCH = "semantic_mismatch"
    UNKNOWN = "unknown"

    @property
    def is_recoverable(self) -> bool:
        """Check if this error type can be fixed with a retry."""
        recoverable = {
            self.SYNTAX_ERROR,
            self.WRONG_AGGREGATION,
            self.MISSING_CAST,
            self.INCOMPLETE_FILTER,
        }
        return self in recoverable


class NeedDifficultyConfig(BaseModel):
    """Configuration for a need at a specific difficulty level."""
    tables: list[str] = Field(description="Tables to use for this difficulty")
    columns: list[str] = Field(description="Columns available at this difficulty")
    question_examples: list[str] = Field(default_factory=list, description="Example questions")


class Need(BaseModel):
    """A specific need that a persona has."""
    id: str
    description: str
    easy: NeedDifficultyConfig | None = None
    medium: NeedDifficultyConfig | None = None
    hard: NeedDifficultyConfig | None = None

    def get_difficulties(self) -> list[Difficulty]:
        """Get list of available difficulties for this need."""
        difficulties = []
        if self.easy:
            difficulties.append(Difficulty.EASY)
        if self.medium:
            difficulties.append(Difficulty.MEDIUM)
        if self.hard:
            difficulties.append(Difficulty.HARD)
        return difficulties

    def get_config(self, difficulty: Difficulty) -> NeedDifficultyConfig | None:
        """Get configuration for a specific difficulty."""
        return getattr(self, difficulty.value, None)


class Persona(BaseModel):
    """User persona for query generation (new needs-based structure)."""
    id: str
    name: str
    description: str
    vocabulary: list[str] = Field(default_factory=list, description="Domain vocabulary")
    needs: list[Need] = Field(default_factory=list, description="Persona's query needs")

    def get_all_combinations(self) -> list[tuple["Persona", Need, Difficulty]]:
        """Get all valid (persona, need, difficulty) combinations."""
        combinations = []
        for need in self.needs:
            for difficulty in need.get_difficulties():
                combinations.append((self, need, difficulty))
        return combinations


# Legacy models for backward compatibility
class Intent(BaseModel):
    """Query intent type (legacy - use Need instead)."""
    id: str
    name: str
    description: str
    sql_patterns: list[str] = Field(description="SQL components typical for this intent")
    example_phrases: list[str] = Field(description="NL phrases that indicate this intent")
    typical_difficulty: list[Difficulty] = Field(default_factory=lambda: list(Difficulty))


class SQLTemplate(BaseModel):
    """SQL pattern template for generation (legacy - now LLM generates directly)."""
    id: str
    difficulty: Difficulty
    pattern: str = Field(description="SQL with placeholders: SELECT {agg}({metric}) FROM {table}")
    description: str
    required_components: list[str] = Field(default_factory=list)
    example_sql: str | None = None


class GeneratedExample(BaseModel):
    """A generated (utterance, SQL) pair."""
    id: str
    utterance: str
    sql: str
    persona_id: str
    need_id: str  # Changed from intent_id
    difficulty: Difficulty
    is_negative: bool = False
    negative_category: str | None = None
    generation_model: str | None = None
    reasoning: str | None = None
    # Query execution results
    row_count: int | None = None
    columns_returned: list[str] | None = None
    sample_results: list | None = None
    fix_attempts: int = 0

    class Config:
        use_enum_values = True


@dataclass
class AutoValidation:
    """Layer 1: Automatic validation results."""
    syntax_ok: bool = False
    execution_ok: bool = False
    error_message: str | None = None
    error_type: ErrorCategory | None = None
    row_count: int | None = None
    columns_returned: list[str] | None = None
    sample_results: list[tuple] | None = None
    columns_valid: bool = False
    tables_valid: bool = False
    cast_compliant: bool = False
    safe: bool = True
    execution_time_ms: float | None = None

    @property
    def auto_score(self) -> float:
        """Score 0-1 based on automatic checks."""
        checks = [
            self.syntax_ok,
            self.execution_ok,
            self.columns_valid,
            self.tables_valid,
            self.cast_compliant,
            self.safe,
            self.row_count is not None and self.row_count > 0,
        ]
        return sum(checks) / len(checks) if checks else 0.0


@dataclass
class HeuristicValidation:
    """Layer 2: Heuristic validation results."""
    complexity_match: float = 0.0
    intent_alignment: float = 0.0
    result_plausibility: float = 0.0
    completeness: float = 0.0

    @property
    def heuristic_score(self) -> float:
        """Average heuristic score 0-1."""
        scores = [
            self.complexity_match,
            self.intent_alignment,
            self.result_plausibility,
            self.completeness,
        ]
        return sum(scores) / len(scores)


@dataclass
class LLMScoring:
    """Layer 3: LLM-based quality scoring."""
    naturalness: int = 0  # 1-5
    semantic_match: int = 0  # 1-5
    completeness: int = 0  # 1-5
    efficiency: int = 0  # 1-5
    notes: str | None = None

    @property
    def llm_score(self) -> float:
        """Average LLM score normalized to 0-1."""
        scores = [self.naturalness, self.semantic_match, self.completeness, self.efficiency]
        return sum(scores) / len(scores) / 5.0


@dataclass
class ValidationResult:
    """Complete validation result across all layers."""
    example_id: str

    # Layer 1
    auto: AutoValidation = field(default_factory=AutoValidation)

    # Layer 2
    heuristics: HeuristicValidation = field(default_factory=HeuristicValidation)

    # Layer 3 (optional)
    llm: LLMScoring | None = None

    # Final decision
    status: Literal["accepted", "rejected", "review", "retry"] = "review"
    rejection_reason: str | None = None
    retry_count: int = 0

    @property
    def final_score(self) -> float:
        """Calculate weighted final score."""
        auto_weight = 0.3
        heuristic_weight = 0.2
        llm_weight = 0.5

        score = self.auto.auto_score * auto_weight
        score += self.heuristics.heuristic_score * heuristic_weight

        if self.llm:
            score += self.llm.llm_score * llm_weight
        else:
            # Redistribute weights if no LLM score
            score = score / (auto_weight + heuristic_weight)

        return score

    def should_proceed_to_llm(self, auto_threshold: float = 0.7, heuristic_threshold: float = 0.6) -> bool:
        """Check if example should proceed to LLM scoring."""
        return (
            self.auto.auto_score >= auto_threshold
            and self.heuristics.heuristic_score >= heuristic_threshold
        )


class ValidatedExample(GeneratedExample):
    """A generated example with validation results."""
    validation: ValidationResult | None = None
    final_score: float | None = None
    status: Literal["accepted", "rejected", "review", "retry"] = "review"


class NegativeExample(BaseModel):
    """A negative example (impossible query)."""
    id: str
    utterance: str
    expected_response: str
    category: Literal["missing_data", "capability", "granularity", "time_range", "ambiguous"]
    reason: str
    persona_id: str | None = None
