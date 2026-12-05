import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, generate_latest
from pydantic import BaseModel

REGISTRY = CollectorRegistry()

APP_VERSION = os.getenv("APP_VERSION", "v1")
FAIL_CONFIRMATION = os.getenv("FAIL_CONFIRMATION", "false").lower() in ("1", "true", "yes")
DB_PATH = Path(os.getenv("DB_PATH", "/data/submissions.db"))
LOG_PATH = Path(os.getenv("LOG_PATH", "/data/app.jsonl"))

GROUP_CODE_PATTERN = re.compile(r"^SE-\d{2}$")

SUBMISSION_COUNTER = Counter(
    "submission_requests",
    "Total POST /submissions attempts by service version and HTTP status",
    ["version", "status"],
    registry=REGISTRY,
)


class SubmissionCreate(BaseModel):
    group_code: str
    submission_key: str


def _ensure_parent_dirs() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def get_connection(db_file: Optional[Path] = None) -> sqlite3.Connection:
    target = db_file or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_code TEXT NOT NULL,
            submission_key TEXT NOT NULL UNIQUE,
            created_by_version TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def log_event(
    request_id: str,
    event: str,
    http_status: int,
    submission_id: Optional[int] = None,
    detail: Optional[str] = None,
) -> None:
    _ensure_parent_dirs()
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": APP_VERSION,
        "request_id": request_id,
        "event": event,
        "status": http_status,
        "submission_id": submission_id,
    }
    if detail:
        record["detail"] = detail
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


@asynccontextmanager
async def lifespan(_: FastAPI):
    conn = get_connection()
    conn.close()
    yield


app = FastAPI(title="Submissions Service", version=APP_VERSION, lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": APP_VERSION}


@app.get("/metrics")
def metrics() -> Response:
    return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)


@app.post("/submissions")
def create_submission(payload: SubmissionCreate, request: Request):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    key = payload.submission_key.strip()

    if not GROUP_CODE_PATTERN.match(payload.group_code) or not key:
        SUBMISSION_COUNTER.labels(version=APP_VERSION, status="400").inc()
        log_event(request_id, "validation_failed", 400, detail="invalid group_code or submission_key")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid group_code (expected SE-XX) or submission_key",
        )

    conn = get_connection()
    try:
        existing = conn.execute(
            "SELECT id, group_code, submission_key, created_by_version, created_at FROM submissions WHERE submission_key = ?",
            (key,),
        ).fetchone()

        if existing is not None:
            SUBMISSION_COUNTER.labels(version=APP_VERSION, status="200").inc()
            log_event(request_id, "duplicate_submission", 200, submission_id=existing["id"])
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={
                    "id": existing["id"],
                    "group_code": existing["group_code"],
                    "submission_key": existing["submission_key"],
                    "created_by_version": existing["created_by_version"],
                    "duplicate": True,
                },
            )

        created_at = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO submissions (group_code, submission_key, created_by_version, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (payload.group_code, key, APP_VERSION, created_at),
        )
        conn.commit()
        submission_id = cur.lastrowid
        log_event(request_id, "submission_saved", 201, submission_id=submission_id)

        if APP_VERSION == "v2":
            time.sleep(0.02)
            if FAIL_CONFIRMATION:
                SUBMISSION_COUNTER.labels(version=APP_VERSION, status="503").inc()
                log_event(
                    request_id,
                    "confirmation_failed",
                    503,
                    submission_id=submission_id,
                    detail="simulated confirmation delivery failure",
                )
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "id": submission_id,
                        "detail": "Confirmation delivery failed (simulated fault)",
                    },
                )
            log_event(request_id, "confirmation_sent", 201, submission_id=submission_id)

        SUBMISSION_COUNTER.labels(version=APP_VERSION, status="201").inc()
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content={
                "id": submission_id,
                "group_code": payload.group_code,
                "submission_key": key,
                "created_by_version": APP_VERSION,
            },
        )
    except sqlite3.IntegrityError:
        row = conn.execute(
            "SELECT id, group_code, submission_key, created_by_version FROM submissions WHERE submission_key = ?",
            (key,),
        ).fetchone()
        SUBMISSION_COUNTER.labels(version=APP_VERSION, status="200").inc()
        sub_id = row["id"] if row else None
        log_event(request_id, "duplicate_race_resolved", 200, submission_id=sub_id)
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"id": sub_id, "submission_key": key, "duplicate": True},
        )
    finally:
        conn.close()


@app.get("/submissions/{submission_id}")
def get_submission(submission_id: int):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, group_code, submission_key, created_by_version, created_at FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
        return dict(row)
    finally:
        conn.close()
