"""FastAPI entrypoint for the evaluations service."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.datasets import router as datasets_router
from api.db import close_pool, ensure_schema
from api.runs import router as runs_router
from api.upload import router as upload_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("ensuring evaluations schema")
    ensure_schema()
    yield
    close_pool()


app = FastAPI(title="text2sql evaluations", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(runs_router)
app.include_router(upload_router)
app.include_router(datasets_router)


@app.get("/healthz")
def healthz():
    return {"ok": True}
