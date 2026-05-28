"""Upload endpoint: accept inference results, start background eval."""

from __future__ import annotations

import json
from datetime import datetime

import psycopg
from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile

from api.db import eval_conn
from api.schemas import UploadResponse
from api.worker import run_upload_eval

router = APIRouter(prefix="/runs", tags=["uploads"])


@router.post("/upload", response_model=UploadResponse)
async def upload_results(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    dataset_id: int = Form(...),
    name: str | None = Form(None),
    model: str | None = Form(None),
    few_shot: int | None = Form(None),
    precision: str | None = Form(None),
    training_params: str | None = Form(None),
):
    payload = await file.read()
    if not payload:
        raise HTTPException(400, "Empty file")

    filename = file.filename or "upload"
    run_name = (name or filename).strip()
    if not run_name:
        raise HTTPException(400, "Missing run name")

    parsed_params = _parse_training_params(training_params)

    # Validate dataset exists
    with eval_conn() as conn:
        row = conn.execute("SELECT id FROM datasets WHERE id = %s", (dataset_id,)).fetchone()
        if row is None:
            raise HTTPException(404, f"Dataset {dataset_id} not found")

    try:
        run_id = _create_run(run_name, dataset_id, model, few_shot, precision, parsed_params, filename)
    except psycopg.errors.UniqueViolation:
        run_name = f"{run_name}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"
        run_id = _create_run(run_name, dataset_id, model, few_shot, precision, parsed_params, filename)

    background_tasks.add_task(run_upload_eval, run_id, filename, payload)
    return UploadResponse(id=run_id, name=run_name, status="running")


def _parse_training_params(raw: str | None) -> dict | None:
    if not raw:
        return None
    raw = raw.strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HTTPException(400, f"training_params is not valid JSON: {e}")
    if not isinstance(parsed, dict):
        raise HTTPException(400, "training_params must be a JSON object")
    return parsed


def _create_run(name: str, dataset_id: int, model: str | None, few_shot: int | None,
                precision: str | None, training_params: dict | None, filename: str) -> int:
    tp_json = json.dumps(training_params) if training_params is not None else None
    with eval_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO eval_runs (name, dataset_id, model, few_shot, precision,
                                   training_params, dataset_name, status, source)
            VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, 'pending', 'upload')
            RETURNING id
            """,
            (name, dataset_id, model, few_shot, precision, tp_json, filename),
        ).fetchone()
        conn.commit()
    return row[0]
