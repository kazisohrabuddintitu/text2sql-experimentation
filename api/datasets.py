"""Dataset endpoints: upload, list, detail, download, delete."""

from __future__ import annotations

import hashlib
import json
import random
from typing import Literal, Optional

import psycopg
from fastapi import APIRouter, Body, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from api.db import eval_conn

router = APIRouter(prefix="/datasets", tags=["datasets"])


def _extract_example_fields(obj: dict) -> dict:
    """Pull question/expected_sql/metadata from a JSONL record.

    Supports two shapes:
    1. Flat: {question, expected_sql, difficulty, persona, need, is_negative, ...}
    2. ChatML: {messages: [{role: system}, {role: user, content: question},
                           {role: assistant, content: sql}], difficulty, ...}
    """
    if "messages" in obj:
        user_msg = next((m for m in obj["messages"] if m.get("role") == "user"), None)
        assistant_msg = next((m for m in obj["messages"] if m.get("role") == "assistant"), None)
        question = (user_msg or {}).get("content") or ""
        expected_sql = (assistant_msg or {}).get("content") or None
    else:
        question = obj.get("question") or obj.get("utterance") or ""
        expected_sql = obj.get("expected_sql") or obj.get("sql") or None

    return {
        "question": question,
        "expected_sql": expected_sql,
        "difficulty": obj.get("difficulty"),
        "persona": obj.get("persona") or obj.get("persona_id"),
        "need": obj.get("need") or obj.get("need_id"),
        "is_negative": obj.get("is_negative"),
    }


@router.get("")
def list_datasets():
    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT d.*,
                   p.name AS parent_name,
                   (SELECT count(*) FROM eval_runs r WHERE r.dataset_id = d.id) AS n_runs
            FROM datasets d
            LEFT JOIN datasets p ON p.id = d.parent_dataset_id
            ORDER BY d.created_at DESC
            """
        )
        return cur.fetchall()


@router.get("/{dataset_id}")
def get_dataset(dataset_id: int):
    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT d.*, p.name AS parent_name
            FROM datasets d LEFT JOIN datasets p ON p.id = d.parent_dataset_id
            WHERE d.id = %s
            """,
            (dataset_id,),
        )
        ds = cur.fetchone()
        if ds is None:
            raise HTTPException(404, "Dataset not found")
        # children
        cur.execute(
            "SELECT id, name, n_examples FROM datasets WHERE parent_dataset_id = %s ORDER BY id",
            (dataset_id,),
        )
        ds["children"] = cur.fetchall()
        cur.execute(
            "SELECT count(*) AS n FROM eval_runs WHERE dataset_id = %s", (dataset_id,)
        )
        ds["n_runs"] = cur.fetchone()["n"]
        # Breakdowns on examples
        cur.execute(
            """
            SELECT difficulty, count(*) AS n FROM dataset_examples
            WHERE dataset_id = %s GROUP BY difficulty
            """,
            (dataset_id,),
        )
        ds["by_difficulty"] = {r["difficulty"] or "unknown": r["n"] for r in cur.fetchall()}
        cur.execute(
            """
            SELECT persona, count(*) AS n FROM dataset_examples
            WHERE dataset_id = %s GROUP BY persona
            """,
            (dataset_id,),
        )
        ds["by_persona"] = {r["persona"] or "unknown": r["n"] for r in cur.fetchall()}
    return ds


@router.get("/{dataset_id}/examples")
def list_dataset_examples(
    dataset_id: int,
    difficulty: Optional[str] = None,
    persona: Optional[str] = None,
    limit: int = Query(500, le=5000),
    offset: int = Query(0, ge=0),
):
    filters = ["dataset_id = %s"]
    params: list = [dataset_id]
    if difficulty:
        filters.append("difficulty = %s")
        params.append(difficulty)
    if persona:
        filters.append("persona = %s")
        params.append(persona)
    where = " AND ".join(filters)

    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT count(*) AS c FROM dataset_examples WHERE {where}", params)
        total = cur.fetchone()["c"]
        cur.execute(
            f"""
            SELECT id, idx, question, expected_sql, difficulty, persona, need, is_negative
            FROM dataset_examples
            WHERE {where}
            ORDER BY idx ASC
            LIMIT %s OFFSET %s
            """,
            [*params, limit, offset],
        )
        rows = cur.fetchall()
    return {"total": total, "limit": limit, "offset": offset, "rows": rows}


@router.get("/{dataset_id}/jsonl")
def download_dataset_jsonl(dataset_id: int):
    with eval_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT name FROM datasets WHERE id = %s", (dataset_id,))
        ds = cur.fetchone()
        if ds is None:
            raise HTTPException(404, "Dataset not found")
        cur.execute(
            """
            SELECT raw, question, expected_sql, difficulty, persona, need, is_negative
            FROM dataset_examples WHERE dataset_id = %s ORDER BY idx
            """,
            (dataset_id,),
        )
        lines = []
        for row in cur.fetchall():
            payload = row["raw"] or {
                "question": row["question"],
                "expected_sql": row["expected_sql"],
                "difficulty": row["difficulty"],
                "persona": row["persona"],
                "need": row["need"],
                "is_negative": row["is_negative"],
            }
            lines.append(json.dumps(payload, ensure_ascii=False))

    content = "\n".join(lines) + "\n"
    return Response(
        content=content,
        media_type="application/jsonl",
        headers={"Content-Disposition": f'attachment; filename="{ds["name"]}.jsonl"'},
    )


@router.post("")
async def create_dataset(
    file: UploadFile = File(...),
    name: str = Form(...),
    description: str | None = Form(None),
):
    payload = await file.read()
    if not payload:
        raise HTTPException(400, "Empty file")

    records: list[dict] = []
    try:
        for line in payload.decode("utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise HTTPException(400, f"Invalid JSONL: {e}")

    if not records:
        raise HTTPException(400, "No records in file")

    checksum = hashlib.sha256(payload).hexdigest()

    try:
        with eval_conn() as conn:
            row = conn.execute(
                """
                INSERT INTO datasets (name, description, n_examples, checksum)
                VALUES (%s, %s, %s, %s) RETURNING id
                """,
                (name, description, len(records), checksum),
            ).fetchone()
            dataset_id = row[0]

            with conn.cursor() as cur:
                rows = []
                for i, obj in enumerate(records):
                    f = _extract_example_fields(obj)
                    rows.append((
                        dataset_id, i,
                        f["question"], f["expected_sql"],
                        f["difficulty"], f["persona"], f["need"],
                        f["is_negative"],
                        json.dumps(obj),
                    ))
                cur.executemany(
                    """
                    INSERT INTO dataset_examples
                      (dataset_id, idx, question, expected_sql, difficulty, persona, need, is_negative, raw)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    rows,
                )
            conn.commit()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, f"Dataset named '{name}' already exists")

    return {"id": dataset_id, "name": name, "n_examples": len(records)}


class SplitRequest(BaseModel):
    train_name: str
    eval_name: str
    eval_ratio: float = Field(0.15, gt=0.0, lt=1.0)
    mode: Literal["stratified", "random"] = "stratified"
    seed: int = 42


@router.post("/{dataset_id}/split")
def split_dataset(dataset_id: int, req: SplitRequest):
    """Split a dataset into two children (train + eval).

    - **stratified**: ensures at least 1 example per (persona, difficulty)
      bucket goes to eval (replicates the synth export logic).
    - **random**: pure random shuffle, eval_ratio of total.

    Children get parent_dataset_id = source.id. The source is left intact.
    """
    if req.train_name == req.eval_name:
        raise HTTPException(400, "train_name and eval_name must differ")

    rng = random.Random(req.seed)

    with eval_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM datasets WHERE id = %s", (dataset_id,))
            parent = cur.fetchone()
            if parent is None:
                raise HTTPException(404, "Dataset not found")

            cur.execute(
                """
                SELECT id, idx, question, expected_sql, difficulty, persona, need,
                       is_negative, raw
                FROM dataset_examples WHERE dataset_id = %s ORDER BY idx
                """,
                (dataset_id,),
            )
            rows = cur.fetchall()

        if not rows:
            raise HTTPException(400, "Source dataset is empty")

        # Decide split
        eval_ids: set[int] = set()
        if req.mode == "stratified":
            buckets: dict[tuple, list[int]] = {}
            for r in rows:
                key = (r["persona"] or "_", r["difficulty"] or "_")
                buckets.setdefault(key, []).append(r["id"])
            for ids in buckets.values():
                rng.shuffle(ids)
                k = max(1, round(len(ids) * req.eval_ratio))
                eval_ids.update(ids[:k])
        else:
            shuffled = [r["id"] for r in rows]
            rng.shuffle(shuffled)
            k = max(1, round(len(shuffled) * req.eval_ratio))
            eval_ids = set(shuffled[:k])

        n_eval = len(eval_ids)
        n_train = len(rows) - n_eval

        # Pre-check name uniqueness so we don't half-create
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name FROM datasets WHERE name = ANY(%s)",
                ([req.train_name, req.eval_name],),
            )
            taken = [r[0] for r in cur.fetchall()]
            if taken:
                raise HTTPException(409, f"Name(s) already exist: {taken}")

        def _insert_child(name: str, member_rows: list[dict]) -> int:
            cur = conn.execute(
                """
                INSERT INTO datasets (name, description, n_examples, parent_dataset_id)
                VALUES (%s, %s, %s, %s) RETURNING id
                """,
                (
                    name,
                    f"{req.mode} split of '{parent['name']}' (seed={req.seed}, eval_ratio={req.eval_ratio})",
                    len(member_rows),
                    dataset_id,
                ),
            )
            new_id = cur.fetchone()[0]
            data = []
            for new_idx, r in enumerate(member_rows):
                raw = r["raw"]
                if isinstance(raw, dict):
                    raw_json = json.dumps(raw)
                elif raw is None:
                    raw_json = None
                else:
                    raw_json = json.dumps(raw)
                data.append((
                    new_id, new_idx,
                    r["question"], r["expected_sql"],
                    r["difficulty"], r["persona"], r["need"],
                    r["is_negative"], raw_json,
                ))
            with conn.cursor() as ic:
                ic.executemany(
                    """
                    INSERT INTO dataset_examples
                      (dataset_id, idx, question, expected_sql, difficulty, persona, need, is_negative, raw)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    data,
                )
            return new_id

        train_rows = [r for r in rows if r["id"] not in eval_ids]
        eval_rows = [r for r in rows if r["id"] in eval_ids]

        train_id = _insert_child(req.train_name, train_rows)
        eval_id = _insert_child(req.eval_name, eval_rows)

        conn.commit()

    return {
        "parent_id": dataset_id,
        "train": {"id": train_id, "name": req.train_name, "n_examples": n_train},
        "eval":  {"id": eval_id,  "name": req.eval_name,  "n_examples": n_eval},
        "mode": req.mode,
        "seed": req.seed,
    }


@router.delete("/{dataset_id}")
def delete_dataset(dataset_id: int):
    with eval_conn() as conn:
        cur = conn.execute("DELETE FROM datasets WHERE id = %s", (dataset_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "Dataset not found")
        conn.commit()
    return {"deleted": dataset_id}
