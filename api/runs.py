"""Run listing and detail endpoints."""

from __future__ import annotations

from collections import Counter
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from psycopg.rows import dict_row

from api.db import eval_conn
from api.schemas import ExampleListResponse, ExampleRow, RunDetail, RunSummary

router = APIRouter(prefix="/runs", tags=["runs"])


def _pct(num: int | None, den: int | None) -> float | None:
    if not den or num is None:
        return None
    return num / den * 100


def _to_summary(row: dict) -> RunSummary:
    return RunSummary(
        **row,
        pass_pct=_pct(row.get("n_pass"), row.get("total")),
        exec_pct=_pct(
            (row.get("n_pass") or 0) + (row.get("n_empty") or 0),
            row.get("total"),
        ),
        format_pct=_pct(row.get("n_correct_fmt"), row.get("total")),
    )


@router.get("", response_model=list[RunSummary])
def list_runs(
    source: Optional[str] = Query(None, pattern="^(upload|import)$"),
    dataset_id: Optional[int] = Query(None),
    limit: int = Query(500, le=2000),
):
    clauses: list[str] = []
    params: list = []
    if source:
        clauses.append("r.source = %s")
        params.append(source)
    if dataset_id is not None:
        clauses.append("r.dataset_id = %s")
        params.append(dataset_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT r.*, d.name AS dataset_ref
            FROM eval_runs r
            LEFT JOIN datasets d ON d.id = r.dataset_id
            {where}
            ORDER BY r.created_at DESC
            LIMIT %s
            """,
            [*params, limit],
        )
        return [_to_summary(r) for r in cur.fetchall()]


@router.get("/compare")
def compare_runs(ids: str = Query(..., description="Comma-separated run IDs")):
    try:
        id_list = [int(x) for x in ids.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(400, "Invalid ids")
    if not id_list:
        raise HTTPException(400, "ids is empty")

    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM eval_runs WHERE id = ANY(%s) ORDER BY created_at",
            (id_list,),
        )
        runs = [_to_summary(r).model_dump() for r in cur.fetchall()]
    return {"runs": runs}


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: int):
    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT r.*, d.name AS dataset_ref
            FROM eval_runs r LEFT JOIN datasets d ON d.id = r.dataset_id
            WHERE r.id = %s
            """,
            (run_id,),
        )
        run = cur.fetchone()
        if run is None:
            raise HTTPException(404, "Run not found")

        # Breakdowns
        cur.execute(
            """
            SELECT difficulty, status, correct_format
            FROM eval_examples WHERE run_id = %s
            """,
            (run_id,),
        )
        rows = cur.fetchall()

    difficulty = _difficulty_breakdown(rows)
    persona = _persona_breakdown(_fetch_persona_rows(run_id))
    errors = _error_breakdown(run_id)

    base = _to_summary(run).model_dump()
    return RunDetail(**base, difficulty=difficulty, persona=persona, errors=errors)


@router.delete("/{run_id}")
def delete_run(run_id: int):
    with eval_conn() as conn:
        cur = conn.execute("DELETE FROM eval_runs WHERE id = %s", (run_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "Run not found")
        conn.commit()
    return {"deleted": run_id}


@router.get("/{run_id}/examples", response_model=ExampleListResponse)
def list_examples(
    run_id: int,
    status: Optional[str] = None,
    persona: Optional[str] = None,
    difficulty: Optional[str] = None,
    limit: int = Query(100, le=1000),
    offset: int = Query(0, ge=0),
):
    filters = ["run_id = %s"]
    params: list = [run_id]
    if status:
        filters.append("status = %s")
        params.append(status)
    if persona:
        filters.append("persona = %s")
        params.append(persona)
    if difficulty:
        filters.append("difficulty = %s")
        params.append(difficulty)
    where = " AND ".join(filters)

    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT count(*) AS c FROM eval_examples WHERE {where}", params)
        total = cur.fetchone()["c"]
        cur.execute(
            f"""
            SELECT * FROM eval_examples
            WHERE {where}
            ORDER BY idx ASC
            LIMIT %s OFFSET %s
            """,
            [*params, limit, offset],
        )
        rows = [ExampleRow(**r) for r in cur.fetchall()]
    return ExampleListResponse(total=total, limit=limit, offset=offset, rows=rows)


# --- helpers ---

def _difficulty_breakdown(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    for diff in ["easy", "medium", "hard"]:
        r = [x for x in rows if x["difficulty"] == diff]
        if not r:
            continue
        total = len(r)
        n_pass = sum(1 for x in r if x["status"] == "PASS")
        n_empty = sum(1 for x in r if x["status"] == "EMPTY")
        n_fail = sum(1 for x in r if x["status"] == "FAIL")
        n_fmt = sum(1 for x in r if x["correct_format"])
        out.append({
            "difficulty": diff,
            "total": total,
            "pass": n_pass,
            "empty": n_empty,
            "fail": n_fail,
            "pass_pct": n_pass / total * 100,
            "exec_pct": (n_pass + n_empty) / total * 100,
            "format_pct": n_fmt / total * 100,
        })
    return out


def _fetch_persona_rows(run_id: int) -> list[dict]:
    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT persona, status FROM eval_examples WHERE run_id = %s AND persona IS NOT NULL",
            (run_id,),
        )
        return cur.fetchall()


def _persona_breakdown(rows: list[dict]) -> list[dict]:
    personas = sorted({r["persona"] for r in rows})
    out = []
    for persona in personas:
        r = [x for x in rows if x["persona"] == persona]
        total = len(r)
        n_pass = sum(1 for x in r if x["status"] == "PASS")
        n_empty = sum(1 for x in r if x["status"] == "EMPTY")
        out.append({
            "persona": persona,
            "total": total,
            "pass_pct": n_pass / total * 100,
            "exec_pct": (n_pass + n_empty) / total * 100,
        })
    return out


def _error_breakdown(run_id: int) -> dict[str, int]:
    from synth.validation.evaluator import classify_error

    with eval_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT error FROM eval_examples WHERE run_id = %s AND status = 'FAIL'",
            (run_id,),
        )
        errors = [r[0] for r in cur.fetchall()]
    return dict(Counter(classify_error(e) for e in errors))
