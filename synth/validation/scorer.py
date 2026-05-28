"""Layer 3: LLM-based quality scoring."""

import json
from anthropic import Anthropic

from synth.models import LLMScoring, GeneratedExample, AutoValidation
from synth.config import settings, load_schema


SCORING_PROMPT = """You are evaluating a Text-to-SQL training example for a manufacturing database.

## Database Schema
{schema}

## Example to Evaluate
**Natural Language Question:** {utterance}

**Generated SQL:**
```sql
{sql}
```

**Execution Result:** {execution_result}

## Scoring Criteria
Rate each criterion from 1-5:

1. **Naturalness (1-5)**: Does the question sound like something a real user would ask?
   - 5: Very natural, conversational
   - 3: Understandable but somewhat awkward
   - 1: Unnatural, robotic, or confusing

2. **Semantic Match (1-5)**: Does the SQL correctly answer the question?
   - 5: Perfect match, SQL answers exactly what was asked
   - 3: Partial match, answers related but not exact question
   - 1: Mismatch, SQL doesn't answer the question

3. **Completeness (1-5)**: Is the answer complete?
   - 5: Fully complete, includes all necessary components
   - 3: Mostly complete, minor omissions
   - 1: Incomplete, missing important parts

4. **SQL Efficiency (1-5)**: Is the SQL well-written?
   - 5: Optimal, clean, follows best practices
   - 3: Works but could be improved
   - 1: Inefficient, unnecessarily complex, or has issues

## Response Format
Respond with ONLY valid JSON (no markdown, no explanation):
{{"naturalness": N, "semantic_match": N, "completeness": N, "efficiency": N, "notes": "brief explanation"}}
"""


class QualityScorer:
    """Layer 3: LLM-based quality scoring."""

    def __init__(
        self,
        client: Anthropic | None = None,
        model: str | None = None,
        schema: str | None = None,
    ):
        self.client = client or Anthropic()
        self.model = model or settings.default_model
        self.schema = schema or load_schema()

    def score(
        self,
        example: GeneratedExample,
        auto_result: AutoValidation,
    ) -> LLMScoring:
        """Score a single example using LLM."""
        # Format execution result
        if auto_result.execution_ok:
            exec_info = f"Success. {auto_result.row_count} rows returned."
            if auto_result.sample_results:
                exec_info += f"\nSample: {auto_result.sample_results[:3]}"
        else:
            exec_info = f"Error: {auto_result.error_message}"

        prompt = SCORING_PROMPT.format(
            schema=self.schema[:4000],  # Truncate schema if too long
            utterance=example.utterance,
            sql=example.sql,
            execution_result=exec_info,
        )

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=256,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
            )

            response_text = response.content[0].text.strip()

            # Parse JSON response
            # Handle potential markdown wrapping
            if response_text.startswith("```"):
                lines = response_text.split("\n")
                response_text = "\n".join(
                    l for l in lines if not l.strip().startswith("```")
                )

            result = json.loads(response_text)

            return LLMScoring(
                naturalness=int(result.get("naturalness", 3)),
                semantic_match=int(result.get("semantic_match", 3)),
                completeness=int(result.get("completeness", 3)),
                efficiency=int(result.get("efficiency", 3)),
                notes=result.get("notes", ""),
            )

        except (json.JSONDecodeError, KeyError, TypeError) as e:
            # Return neutral scores on parse error
            return LLMScoring(
                naturalness=3,
                semantic_match=3,
                completeness=3,
                efficiency=3,
                notes=f"Scoring error: {str(e)}",
            )
        except Exception as e:
            return LLMScoring(
                naturalness=3,
                semantic_match=3,
                completeness=3,
                efficiency=3,
                notes=f"API error: {str(e)}",
            )

    def score_batch(
        self,
        examples: list[tuple[GeneratedExample, AutoValidation]],
    ) -> list[LLMScoring]:
        """Score multiple examples."""
        results = []
        for example, auto_result in examples:
            score = self.score(example, auto_result)
            results.append(score)
        return results
