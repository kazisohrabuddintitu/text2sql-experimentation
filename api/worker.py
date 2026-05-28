"""Background worker that executes the evaluation pipeline."""

from __future__ import annotations

import io
import json
import logging

import pandas as pd

from api.db import MANUFACT_DB_URL, eval_conn
from synth.validation.evaluator import run_evaluation

log = logging.getLogger("api.worker")


def parse_upload(filename: str, payload: bytes) -> pd.DataFrame:
    """Parse Excel/CSV/JSONL into a DataFrame with at least question + raw_output."""
    suffix = filename.lower().rsplit(".", 1)[-1]
    buf = io.BytesIO(payload)

    if suffix == "csv":
        df = pd.read_csv(buf)
    elif suffix in ("xlsx", "xls"):
        df = pd.read_excel(buf, engine="openpyxl")
    elif suffix == "jsonl":
        records = []
        for line in payload.decode("utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
        df = pd.DataFrame(records)
    else:
        raise ValueError(f"Unsupported file extension: {suffix}")

    missing = [c for c in ("question", "raw_output") if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    return df


def _insert_examples(run_id: int, df: pd.DataFrame) -> None:
    cols = [
        "idx", "question", "raw_output", "generated_sql", "correct_format",
        "status", "error", "row_count", "exec_time_ms", "difficulty",
        "persona", "expected_sql",
    ]
    rows: list[tuple] = []
    for i, row in df.iterrows():
        rows.append((
            run_id,
            int(i),
            str(row.get("question", "")),
            _maybe_str(row.get("raw_output")),
            _maybe_str(row.get("generated_sql")),
            bool(row.get("correct_format")) if "correct_format" in df.columns else None,
            _maybe_str(row.get("status")),
            _maybe_str(row.get("error")),
            _maybe_int(row.get("row_count")),
            _maybe_int(row.get("exec_time_ms")),
            _maybe_str(row.get("difficulty")),
            _maybe_str(row.get("persona")),
            _maybe_str(row.get("expected_sql")),
        ))

    placeholders = ",".join(["%s"] * (len(cols) + 1))  # run_id + cols
    with eval_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO eval_examples (run_id, {', '.join(cols)}) VALUES ({placeholders})",
                rows,
            )
        conn.commit()


def _maybe_str(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and pd.isna(v):
        return None
    s = str(v)
    return s if s else None


def _maybe_int(v) -> int | None:
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return None
        return int(v)
    except (ValueError, TypeError):
        return None


def run_upload_eval(run_id: int, filename: str, payload: bytes) -> None:
    """Worker entrypoint: parse → run eval → persist results → close run."""
    try:
        df = parse_upload(filename, payload)
    except Exception as e:
        _fail_run(run_id, f"parse error: {e}")
        return

    with eval_conn() as conn:
        conn.execute("UPDATE eval_runs SET status = 'running' WHERE id = %s", (run_id,))
        conn.commit()

    try:
        df_out, metrics = run_evaluation(df, MANUFACT_DB_URL)
    except Exception as e:
        log.exception("eval failed")
        _fail_run(run_id, f"eval error: {e}")
        return

    try:
        _insert_examples(run_id, df_out)
        with eval_conn() as conn:
            conn.execute(
                """
                UPDATE eval_runs SET
                  status = 'done',
                  completed_at = now(),
                  total = %s,
                  n_pass = %s,
                  n_empty = %s,
                  n_fail = %s,
                  n_no_sql = %s,
                  n_correct_fmt = %s,
                  dataset_name = COALESCE(dataset_name, %s)
                WHERE id = %s
                """,
                (
                    metrics["total"],
                    metrics["n_pass"],
                    metrics["n_empty"],
                    metrics["n_fail"],
                    metrics["n_no_sql"],
                    metrics["n_correct_fmt"],
                    filename,
                    run_id,
                ),
            )
            conn.commit()
    except Exception as e:
        log.exception("persist failed")
        _fail_run(run_id, f"persist error: {e}")


def _fail_run(run_id: int, msg: str) -> None:
    with eval_conn() as conn:
        conn.execute(
            "UPDATE eval_runs SET status = 'failed', completed_at = now(), error = %s WHERE id = %s",
            (msg, run_id),
        )
        conn.commit()
