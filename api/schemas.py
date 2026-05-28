"""Pydantic response models."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class RunSummary(BaseModel):
    id: int
    name: str
    model: Optional[str] = None
    few_shot: Optional[int] = None
    precision: Optional[str] = None
    dataset_name: Optional[str] = None
    dataset_id: Optional[int] = None
    dataset_ref: Optional[str] = None
    training_params: Optional[dict] = None
    status: str
    source: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    total: Optional[int] = None
    n_pass: Optional[int] = None
    n_empty: Optional[int] = None
    n_fail: Optional[int] = None
    n_no_sql: Optional[int] = None
    n_correct_fmt: Optional[int] = None
    pass_pct: Optional[float] = None
    exec_pct: Optional[float] = None
    format_pct: Optional[float] = None
    error: Optional[str] = None


class RunDetail(RunSummary):
    difficulty: list[dict] = []
    persona: list[dict] = []
    errors: dict[str, int] = {}


class ExampleRow(BaseModel):
    id: int
    run_id: int
    idx: int
    question: str
    raw_output: Optional[str] = None
    generated_sql: Optional[str] = None
    correct_format: Optional[bool] = None
    status: Optional[str] = None
    error: Optional[str] = None
    row_count: Optional[int] = None
    exec_time_ms: Optional[int] = None
    difficulty: Optional[str] = None
    persona: Optional[str] = None
    expected_sql: Optional[str] = None


class ExampleListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    rows: list[ExampleRow]


class UploadResponse(BaseModel):
    id: int
    name: str
    status: str
