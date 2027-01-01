import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from time import perf_counter, sleep
from urllib.parse import urlparse
from urllib.request import url2pathname

from contracts.models import Extraction, Job
from db.db import database
from services.compliance.engine import reconcile


class StageError(Exception):
    pass


def attempt(sid, stage, operation):
    for number in range(1, 4):
        try:
            return operation()
        except Exception as exc:
            code = "ERR_" + stage
            if stage == "OCR" and isinstance(
                exc, (TimeoutError, subprocess.TimeoutExpired)
            ):
                code = "ERR_OCR_TIMEOUT"
            with database() as db:
                db.execute(
                    "INSERT INTO stage_attempts(session_id,stage,attempt,error_code,dead_letter) "
                    "VALUES(?,?,?,?,?)",
                    (sid, stage, number, code, number == 3),
                )
            if number == 3:
                raise StageError(code) from exc
            sleep(0.2 * number)


def child_env():
    return {k: v for k, v in os.environ.items() if k.upper() != "INVOICE_TOKENS"}


def extract(path, sid, dpi):
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with database() as db:
        db.execute(
            "INSERT INTO ocr_grants VALUES (?,?,?,unixepoch()+60)",
            (digest, sid, path.name),
        )
    request = json.dumps(
        {"uri": path.as_uri(), "session_id": sid, "dpi": dpi, "token": token}
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "apps.api.ocr_process", "extract"],
            env={**child_env(), "INVOICE_DATA": str(path.parents[2])},
            input=request.encode(),
            capture_output=True,
            check=True,
            timeout=60,
        )
        return Extraction.model_validate_json(proc.stdout).model_dump()
    finally:
        with database() as db:
            db.execute("DELETE FROM ocr_grants WHERE token_hash=?", (digest,))


def run(job: Job, change_status):
    path = Path(url2pathname(urlparse(job.file_uri).path)).resolve()
    sid = job.session_id
    if path.parent.name != sid or path.name not in {"input.pdf", "input.img"}:
        raise ValueError("Invalid invoice path")
    change_status("OCR_RUNNING")
    t = perf_counter()
    doc = attempt(sid, "OCR", lambda: extract(path, sid, job.config.dpi))
    mid = perf_counter()
    change_status("MATCHING_RUNNING", doc)
    match_start = perf_counter()
    compliance = attempt(
        sid,
        "MATCHING",
        lambda: reconcile(
            doc,
            job.contract_json,
            job.config.match_review_min,
            job.config.match_accept_min,
        ),
    )
    return {
        "schema_version": "1.0",
        "session_id": job.session_id,
        "extraction": doc,
        "compliance": compliance,
        "latency_ms": {
            "ocr_ms": round((mid - t) * 1000, 2),
            "match_ms": round((perf_counter() - match_start) * 1000, 2),
        },
    }
