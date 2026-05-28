"""Main synthetic data generator."""

import json
import logging
import random
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from anthropic import Anthropic

from synth.models import (
    Persona,
    Need,
    NeedDifficultyConfig,
    Difficulty,
    GeneratedExample,
)
from synth.personas import load_all_personas
from synth.config import settings, load_schema
from synth.validation.executor import SQLExecutor
from synth.generation.prompts import (
    QUESTIONS_PROMPT,
    SQL_PROMPT,
    SQL_REGENERATE_PROMPT,
    DIFFICULTY_HINTS_QUESTIONS,
    DIFFICULTY_HINTS_SQL,
)
from synth.generation.sql_checks import check_sql

logger = logging.getLogger(__name__)


class SyntheticGenerator:
    """Generator for synthetic Text-to-SQL examples using need-based personas."""

    def __init__(
        self,
        client: Anthropic | None = None,
        model: str | None = None,
        schema: str | None = None,
        db_url: str | None = None,
    ):
        self.model = model or settings.default_model
        self.schema = schema or load_schema()
        self.sql_executor = SQLExecutor(db_url)
        self.personas = load_all_personas()

        if self._is_openai_model(self.model):
            try:
                import openai
                self._openai_client = openai.OpenAI()
            except ImportError:
                raise ImportError("openai package required for OpenAI models: uv add openai")
            self.client = None
        else:
            self.client = client or Anthropic()
            self._openai_client = None

    def generate_for_need(
        self,
        persona: Persona,
        need: Need,
        difficulty: Difficulty,
        n_examples: int = 5,
        language: str = "en",
        on_example: callable = None,
    ) -> list[GeneratedExample]:
        """Generate N examples for a specific persona/need/difficulty combination.

        Two-step process:
        1. Generate N natural language questions
        2. For each question, generate the corresponding SQL query

        Args:
            on_example: Called after each SQL is generated with the new example.
        """
        config = need.get_config(difficulty)
        if not config:
            return []

        combo_label = f"{persona.id}/{need.id}/{difficulty.value}"

        # Step 1: Generate questions
        questions = self._generate_questions(
            persona=persona,
            need=need,
            config=config,
            difficulty=difficulty,
            n_examples=n_examples,
            language=language,
            combo_label=combo_label,
        )

        if not questions:
            logger.error("[%s] Failed to generate questions, skipping", combo_label)
            return []

        # Step 2: Generate SQL for each question
        examples = []
        for question in questions:
            result = self._generate_sql(
                question=question,
                config=config,
                difficulty=difficulty,
                combo_label=combo_label,
            )
            if result:
                example = GeneratedExample(
                    id=self._generate_id(),
                    utterance=question,
                    sql=result.sql,
                    persona_id=persona.id,
                    need_id=need.id,
                    difficulty=difficulty,
                    generation_model=self.model,
                    reasoning=result.reasoning,
                    row_count=result.row_count,
                    columns_returned=result.columns,
                    sample_results=result.sample_rows,
                    fix_attempts=result.fix_attempts,
                )
                examples.append(example)
                if on_example:
                    on_example(example)
            else:
                logger.warning("[%s] Failed to generate SQL for: %s", combo_label, question[:80])

        return examples

    def _generate_questions(
        self,
        persona: Persona,
        need: Need,
        config: NeedDifficultyConfig,
        difficulty: Difficulty,
        n_examples: int,
        language: str,
        combo_label: str,
    ) -> list[str]:
        """Step 1: Generate N natural language questions."""
        prompt = self._build_questions_prompt(
            persona=persona,
            need=need,
            config=config,
            difficulty=difficulty,
            n_examples=n_examples,
            language=language,
        )

        for attempt in range(1, settings.max_retries + 2):
            try:
                response_text = self._chat(
                    messages=[{"role": "user", "content": prompt}],
                    temperature=settings.generation_temperature,
                )
                questions = self._parse_questions(response_text, combo_label)

                if questions:
                    if attempt > 1:
                        logger.info("[%s] Questions succeeded on attempt %d (%d questions)",
                                    combo_label, attempt, len(questions))
                    return questions

                logger.warning("[%s] Questions attempt %d/%d: parsed 0 questions",
                               combo_label, attempt, settings.max_retries + 1)

            except Exception as e:
                logger.warning("[%s] Questions attempt %d/%d failed: %s",
                               combo_label, attempt, settings.max_retries + 1, e)

        logger.error("[%s] All question attempts failed", combo_label)
        return []

    @dataclass
    class SQLResult:
        sql: str
        reasoning: str | None = None
        row_count: int | None = None
        columns: list[str] | None = None
        sample_rows: list | None = None
        fix_attempts: int = 0

    def _generate_sql(
        self,
        question: str,
        config: NeedDifficultyConfig,
        difficulty: Difficulty,
        combo_label: str,
        max_fix_attempts: int = 10,
    ) -> "SyntheticGenerator.SQLResult | None":
        """Step 2: Generate SQL for a single question, then validate and fix.

        Agentic loop:
        1. Generate SQL from the question
        2. Execute against DB
        3. If error, send error back to LLM for correction (up to max_fix_attempts)
        """
        prompt = self._build_sql_prompt(
            question=question,
            config=config,
            difficulty=difficulty,
        )

        # Initial generation (with retry for API failures)
        sql = None
        reasoning = None
        for attempt in range(1, settings.max_retries + 2):
            try:
                response_text = self._chat(
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                )
                sql = self._extract_sql(response_text)
                if sql and "SELECT" in sql.upper():
                    reasoning = self._extract_thinking(response_text)
                    break
                logger.warning("[%s] SQL attempt %d/%d: no valid SQL in response",
                               combo_label, attempt, settings.max_retries + 1)
                sql = None
            except Exception as e:
                logger.warning("[%s] SQL attempt %d/%d failed: %s",
                               combo_label, attempt, settings.max_retries + 1, e)

        if not sql:
            return None

        # Validation + fix loop
        messages = [{"role": "user", "content": prompt}, {"role": "assistant", "content": f"<sql>\n{sql}\n</sql>"}]

        for fix in range(max_fix_attempts):
            # Static checks first (fast, no DB hit)
            static_error = check_sql(sql)
            if static_error:
                logger.info("[%s] SQL check %d/%d: %s", combo_label, fix + 1, max_fix_attempts, static_error[:80])
                fix_prompt = (
                    f"The query has schema errors:\n{static_error}\n\n"
                    f"Fix the SQL query. Return the corrected SQL inside <sql></sql> tags, nothing else."
                )
                messages.append({"role": "user", "content": fix_prompt})
                try:
                    fixed_sql = self._extract_sql(self._chat(messages=messages, temperature=0.0))
                    if fixed_sql and "SELECT" in fixed_sql.upper():
                        messages.append({"role": "assistant", "content": f"<sql>\n{fixed_sql}\n</sql>"})
                        sql = fixed_sql
                        continue  # Re-check with static checks
                    else:
                        logger.warning("[%s] Fix %d returned no valid SQL", combo_label, fix + 1)
                        break
                except Exception as e:
                    logger.warning("[%s] Fix %d API call failed: %s", combo_label, fix + 1, e)
                    break

            # Static checks passed — execute against DB
            exec_result = self.sql_executor.execute(sql)

            if exec_result.success:
                if fix > 0:
                    logger.info("[%s] SQL validated (fixed after %d correction(s), %d rows)",
                                combo_label, fix, exec_result.row_count or 0)
                    reasoning = self._refresh_reasoning(question, sql)
                else:
                    logger.info("[%s] SQL validated (%d rows)", combo_label, exec_result.row_count or 0)
                return self.SQLResult(
                    sql=sql,
                    reasoning=reasoning,
                    row_count=exec_result.row_count,
                    columns=exec_result.columns,
                    sample_rows=[list(r) for r in (exec_result.sample_rows or [])],
                    fix_attempts=fix,
                )

            # DB execution failed
            error_msg = exec_result.error or "Unknown execution error"
            logger.info("[%s] SQL fix %d/%d: %s", combo_label, fix + 1, max_fix_attempts, error_msg[:80])

            fix_prompt = (
                f"The query failed with this error:\n{error_msg}\n\n"
                f"Fix the SQL query. Return the corrected SQL inside <sql></sql> tags, nothing else."
            )
            messages.append({"role": "user", "content": fix_prompt})

            try:
                fixed_sql = self._extract_sql(self._chat(messages=messages, temperature=0.0))
                if fixed_sql and "SELECT" in fixed_sql.upper():
                    messages.append({"role": "assistant", "content": f"<sql>\n{fixed_sql}\n</sql>"})
                    sql = fixed_sql
                else:
                    logger.warning("[%s] Fix %d returned no valid SQL", combo_label, fix + 1)
                    break
            except Exception as e:
                logger.warning("[%s] Fix %d API call failed: %s", combo_label, fix + 1, e)
                break

        # Final check after all fix attempts
        exec_result = self.sql_executor.execute(sql)
        if exec_result.success:
            logger.info("[%s] SQL fixed after %d correction(s)", combo_label, max_fix_attempts)
            reasoning = self._refresh_reasoning(question, sql)
            return self.SQLResult(
                sql=sql,
                reasoning=reasoning,
                row_count=exec_result.row_count,
                columns=exec_result.columns,
                sample_rows=[list(r) for r in (exec_result.sample_rows or [])],
                fix_attempts=max_fix_attempts,
            )

        logger.warning("[%s] SQL still failing after %d fixes: %s",
                       combo_label, max_fix_attempts, (exec_result.error or "")[:80])
        return self.SQLResult(sql=sql, reasoning=reasoning, fix_attempts=max_fix_attempts)  # Return anyway — validation will filter

    def generate_batch(
        self,
        target_distribution: dict[Difficulty, int],
        n_per_need: int = 5,
        language: str = "en",
        progress_callback: callable = None,
        on_example_saved: callable = None,
        existing_examples: list[GeneratedExample] | None = None,
        persona_filter: list[str] | None = None,
    ) -> list[GeneratedExample]:
        """Generate batch following target distribution across all personas/needs.

        Args:
            on_example_saved: Called after each example is generated (for incremental save).
            existing_examples: Previously generated examples (for resume). Combos with
                enough examples are skipped, partially-filled combos are topped up.
        """
        # Count existing examples per combo (filtered by persona if applicable)
        existing_counts: dict[str, int] = {}
        existing_by_diff: dict[Difficulty, int] = {d: 0 for d in Difficulty}
        for ex in (existing_examples or []):
            # When filtering by persona, only count existing from that persona
            if persona_filter and ex.persona_id not in persona_filter:
                continue
            diff = ex.difficulty if isinstance(ex.difficulty, Difficulty) else Difficulty(ex.difficulty)
            key = f"{ex.persona_id}/{ex.need_id}/{diff.value}"
            existing_counts[key] = existing_counts.get(key, 0) + 1
            existing_by_diff[diff] = existing_by_diff.get(diff, 0) + 1

        new_examples = []

        # Collect all valid combinations (optionally filtered by persona)
        all_combinations = []
        for persona in self.personas.values():
            if persona_filter and persona.id not in persona_filter:
                continue
            for combo in persona.get_all_combinations():
                all_combinations.append(combo)

        # Group by difficulty
        combos_by_difficulty = {d: [] for d in Difficulty}
        for combo in all_combinations:
            persona, need, difficulty = combo
            combos_by_difficulty[difficulty].append((persona, need))

        total_generated = sum(existing_by_diff.values())
        total_target = sum(target_distribution.values())

        for difficulty, target_count in target_distribution.items():
            available_combos = combos_by_difficulty[difficulty]
            if not available_combos:
                continue

            already_for_diff = existing_by_diff.get(difficulty, 0)
            if already_for_diff >= target_count:
                logger.info("[%s] Already have %d/%d, skipping", difficulty.value, already_for_diff, target_count)
                continue

            # Distribute evenly, spread remainder across first combos
            base_per_combo = target_count // len(available_combos)
            remainder = target_count % len(available_combos)

            # Shuffle and generate
            random.shuffle(available_combos)
            generated_for_diff = already_for_diff

            for i, (persona, need) in enumerate(available_combos):
                if generated_for_diff >= target_count:
                    break

                # How many this combo should have in total
                combo_target = min(n_per_need, base_per_combo + (1 if i < remainder else 0))

                # Subtract already existing for this combo
                combo_key = f"{persona.id}/{need.id}/{difficulty.value}"
                already_have = existing_counts.get(combo_key, 0)
                n_to_generate = min(combo_target - already_have, target_count - generated_for_diff)

                if n_to_generate <= 0:
                    continue

                if already_have > 0:
                    logger.info("[%s] Resuming: have %d, generating %d more",
                                combo_key, already_have, n_to_generate)

                def on_example(example):
                    nonlocal total_generated
                    total_generated += 1
                    if progress_callback:
                        progress_callback(total_generated, total_target, example)
                    if on_example_saved:
                        on_example_saved(example)

                combo_examples = self.generate_for_need(
                    persona=persona,
                    need=need,
                    difficulty=difficulty,
                    n_examples=n_to_generate,
                    language=language,
                    on_example=on_example,
                )

                new_examples.extend(combo_examples)
                generated_for_diff += len(combo_examples)

        return new_examples

    def _build_questions_prompt(
        self,
        persona: Persona,
        need: Need,
        config: NeedDifficultyConfig,
        difficulty: Difficulty,
        n_examples: int,
        language: str,
    ) -> str:
        """Build prompt for Step 1: generating natural language questions."""
        lang_instruction = "Generate questions in English." if language == "en" else "Genera domande in Italiano."

        return QUESTIONS_PROMPT.format(
            persona_name=persona.name,
            persona_description=persona.description,
            persona_vocabulary=', '.join(persona.vocabulary),
            need_description=need.description,
            difficulty=difficulty.value,
            difficulty_hint=DIFFICULTY_HINTS_QUESTIONS[difficulty.value],
            tables=', '.join(config.tables),
            columns=', '.join(config.columns),
            question_examples=chr(10).join('- ' + q for q in config.question_examples),
            n_examples=n_examples,
            lang_instruction=lang_instruction,
        )

    def _build_sql_prompt(
        self,
        question: str,
        config: NeedDifficultyConfig,
        difficulty: Difficulty,
    ) -> str:
        """Build prompt for Step 2: generating SQL for a question."""
        return SQL_PROMPT.format(
            schema=self.schema,
            difficulty=difficulty.value,
            difficulty_hint=DIFFICULTY_HINTS_SQL[difficulty.value],
            question=question,
        )

    def _parse_questions(self, response_text: str, combo_label: str) -> list[str]:
        """Parse LLM response into a list of question strings."""
        try:
            start = response_text.find('[')
            end = response_text.rfind(']') + 1
            if start == -1 or end == 0:
                logger.warning("[%s] No JSON array found in questions response. First 200 chars: %s",
                               combo_label, response_text[:200])
                return []

            json_str = response_text[start:end]
            questions = json.loads(json_str)

            # Handle both ["q1", "q2"] and [{"question": "q1"}, ...] formats
            result = []
            for item in questions:
                if isinstance(item, str):
                    q = item.strip()
                elif isinstance(item, dict):
                    q = item.get("question", "").strip()
                else:
                    continue
                if q:
                    result.append(q)

            return result

        except json.JSONDecodeError as e:
            logger.warning("[%s] Questions JSON parse error: %s. First 300 chars: %s",
                           combo_label, e, response_text[start:start+300] if start >= 0 else "N/A")
            return []

    @staticmethod
    def _is_openai_model(model: str) -> bool:
        return model.startswith(("gpt-", "o1-", "o3-", "o4-"))

    def _chat(self, messages: list[dict], temperature: float = 0.0, max_tokens: int = 8192) -> str:
        """Call the appropriate LLM API and return the response text."""
        if self._is_openai_model(self.model):
            response = self._openai_client.chat.completions.create(
                model=self.model,
                max_completion_tokens=max_tokens,
                messages=messages,
                temperature=temperature,
            )
            return response.choices[0].message.content
        else:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                messages=messages,
                temperature=temperature,
            )
            return response.content[0].text

    def _refresh_reasoning(self, question: str, sql: str) -> str | None:
        """Re-generate reasoning to match the final fixed SQL."""
        prompt = (
            f"The following SQL correctly answers this question about a tissue paper manufacturing database.\n"
            f"Explain your reasoning step by step inside <think></think> tags: which table(s) you used, "
            f"which columns map to the question, how date filters were handled, and what SQL constructs were needed.\n\n"
            f"Question: {question}\n\nSQL:\n{sql}"
        )
        try:
            return self._extract_thinking(self._chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
            ))
        except Exception:
            return None

    @staticmethod
    def _extract_thinking(text: str) -> str | None:
        """Extract chain-of-thought reasoning from <think> tags."""
        match = re.search(r"<think>(.*?)</think>", text, re.DOTALL)
        if match:
            return match.group(1).strip()
        return None

    @staticmethod
    def _extract_sql(text: str) -> str:
        """Extract SQL from <sql> tags."""
        text = text.strip()
        match = re.search(r"<sql>(.*?)</sql>", text, re.DOTALL)
        if match:
            return match.group(1).strip()
        # Fallback: bare SELECT/WITH
        match = re.search(r"(SELECT\b.+|WITH\b.+)", text, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(1).strip()
        return text

    def _generate_id(self) -> str:
        """Generate unique ID for example."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        unique = uuid.uuid4().hex[:6]
        return f"synth_{timestamp}_{unique}"

    def regenerate_sql(
        self,
        example: GeneratedExample,
        hint: str | None = None,
    ) -> GeneratedExample:
        """Regenerate SQL for an example, optionally with a hint."""
        question = example.utterance
        if hint:
            question = f"{question}\n\nHint: {hint}"

        prompt = SQL_REGENERATE_PROMPT.format(
            schema=self.schema,
            question=question,
            difficulty=example.difficulty.value,
        )

        sql = self._extract_sql(self._chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
        ))

        return GeneratedExample(
            id=example.id,
            utterance=example.utterance,
            sql=sql,
            persona_id=example.persona_id,
            need_id=example.need_id,
            difficulty=example.difficulty,
            generation_model=self.model,
        )
