"""Pure evaluation pipeline shared by CLI and API.

Given a DataFrame with `question` + `raw_output` columns, extract SQL,
execute against Postgres, and return an enriched DataFrame plus aggregate
metrics. Used by `synth evaluate` (CLI) and the FastAPI worker.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Callable

import pandas as pd

from synth.validation.executor import SQLExecutor


def extract_sql(text: str) -> str:
    """Extract SQL from raw model output. Tries <sql> tags first, then fallbacks."""
    text = str(text).strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    match = re.search(r"<sql>(.*?)</sql>", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    text_dedup = re.sub(r"(```sql\s*\n?)+", "```sql\n", text)
    match = re.search(r"```sql\s*\n(.+?)```", text_dedup, re.DOTALL)
    if match:
        return match.group(1).strip()
    match = re.search(r"```sql\s*\n(.+)", text_dedup, re.DOTALL)
    if match:
        return match.group(1).strip()
    if "```" in text_dedup:
        blocks = re.findall(r"```\w*\s*\n?(.+?)```", text_dedup, re.DOTALL)
        if blocks:
            return blocks[0].strip()
    match = re.search(r"(SELECT\b.+|WITH\b.+)", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text


def has_correct_format(text: str) -> bool:
    """Check if model used <sql> tags."""
    text = str(text).strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    return bool(re.search(r"<sql>.*?</sql>", text, re.DOTALL))


def classify_error(err: str | None) -> str:
    """Coarse error bucket used in the report."""
    if not err:
        return "other"
    el = err.lower()
    if "column" in el and "does not exist" in el:
        return "column_hallucination"
    if "syntax" in el or "unrecognized token" in el:
        return "syntax_error"
    if "relation" in el or "no such table" in el:
        return "table_error"
    if "division by zero" in el:
        return "division_by_zero"
    return "other"


def run_evaluation(
    df: pd.DataFrame,
    db_url: str,
    on_row: Callable[[int, int], None] | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Execute SQL evaluation over a dataframe.

    Adds the columns `generated_sql`, `correct_format`, `status`, `error`,
    `row_count`, `exec_time_ms` in-place on a copy and returns metrics.

    `on_row(i, total)` is called after each row — use for progress UI.
    """
    required = ["question", "raw_output"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    executor = SQLExecutor(db_url)
    df = df.copy()

    generated_sqls: list[str] = []
    correct_formats: list[bool] = []
    statuses: list[str] = []
    errors: list[str | None] = []
    row_counts: list[int] = []
    exec_times: list[int] = []

    total = len(df)
    for i, row in df.iterrows():
        raw = str(row.get("raw_output", "")).strip()
        sql = extract_sql(raw)
        generated_sqls.append(sql)
        correct_formats.append(has_correct_format(raw))

        if not sql or sql == "nan" or "SELECT" not in sql.upper():
            statuses.append("NO_SQL")
            errors.append("No SQL extracted from output")
            row_counts.append(0)
            exec_times.append(0)
            if on_row:
                on_row(i, total)
            continue

        result = executor.execute(sql)
        if result.success and result.row_count and result.row_count > 0:
            statuses.append("PASS")
        elif result.success:
            statuses.append("EMPTY")
        else:
            statuses.append("FAIL")

        errors.append(result.error[:300] if result.error else None)
        row_counts.append(result.row_count or 0)
        exec_times.append(int(result.execution_time_ms or 0))
        if on_row:
            on_row(i, total)

    df["generated_sql"] = generated_sqls
    df["correct_format"] = correct_formats
    df["status"] = statuses
    df["error"] = errors
    df["row_count"] = row_counts
    df["exec_time_ms"] = exec_times

    metrics = _compute_metrics(df)
    return df, metrics


def _compute_metrics(df: pd.DataFrame) -> dict:
    """Aggregate metrics + per-difficulty + per-persona + error breakdown."""
    n = len(df)
    statuses = df["status"].tolist()
    errors = df["error"].tolist()
    n_pass = statuses.count("PASS")
    n_empty = statuses.count("EMPTY")
    n_fail = statuses.count("FAIL")
    n_no_sql = statuses.count("NO_SQL")
    n_correct_fmt = int(df["correct_format"].sum())

    exec_rate = (n_pass + n_empty) / n * 100 if n > 0 else 0
    pass_rate = n_pass / n * 100 if n > 0 else 0

    difficulty_breakdown = []
    if "difficulty" in df.columns and df["difficulty"].notna().any():
        for diff in ["easy", "medium", "hard"]:
            mask = df["difficulty"] == diff
            d_total = int(mask.sum())
            if d_total == 0:
                continue
            d_pass = int(((df["status"] == "PASS") & mask).sum())
            d_empty = int(((df["status"] == "EMPTY") & mask).sum())
            d_fail = int(((df["status"] == "FAIL") & mask).sum())
            d_fmt = int(df.loc[mask, "correct_format"].sum())
            difficulty_breakdown.append({
                "difficulty": diff,
                "total": d_total,
                "pass": d_pass,
                "empty": d_empty,
                "fail": d_fail,
                "exec_pct": (d_pass + d_empty) / d_total * 100,
                "pass_pct": d_pass / d_total * 100,
                "format_pct": d_fmt / d_total * 100,
            })

    persona_breakdown = []
    if "persona" in df.columns and df["persona"].notna().any():
        for persona in sorted(df["persona"].dropna().unique()):
            mask = df["persona"] == persona
            p_total = int(mask.sum())
            p_pass = int(((df["status"] == "PASS") & mask).sum())
            p_empty = int(((df["status"] == "EMPTY") & mask).sum())
            persona_breakdown.append({
                "persona": persona,
                "total": p_total,
                "pass": p_pass,
                "empty": p_empty,
                "pass_pct": p_pass / p_total * 100,
                "exec_pct": (p_pass + p_empty) / p_total * 100,
            })

    error_breakdown = Counter()
    for status, err in zip(statuses, errors):
        if status == "FAIL":
            error_breakdown[classify_error(err)] += 1

    return {
        "total": n,
        "n_pass": n_pass,
        "n_empty": n_empty,
        "n_fail": n_fail,
        "n_no_sql": n_no_sql,
        "n_correct_fmt": n_correct_fmt,
        "exec_pct": exec_rate,
        "pass_pct": pass_rate,
        "difficulty": difficulty_breakdown,
        "persona": persona_breakdown,
        "errors": dict(error_breakdown),
    }
