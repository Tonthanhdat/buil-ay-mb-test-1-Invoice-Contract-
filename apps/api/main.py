import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from time import perf_counter
from uuid import uuid4

import pymupdf
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from contracts.models import Completed, Contract, Job, Receipt, Review, SessionResponse
from db.db import ROOT, database, init

from .worker import run


@asynccontextmanager
async def lifespan(app):
    init()
    # PyMuPDF calls stay on a single worker.
    with ThreadPoolExecutor(max_workers=1) as worker:
        app.state.worker = worker
        yield


app = FastAPI(lifespan=lifespan)


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    body = exc.detail if isinstance(exc.detail, dict) else {"message": exc.detail}
    return JSONResponse({"schema_version": "1.0", **body}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"schema_version": "1.0", "message": str(exc)}, status_code=422)


@app.exception_handler(OSError)
async def io_error(request, exc):
    return JSONResponse(
        {"schema_version": "1.0", "error_code": "ERR_STORAGE_IO"}, status_code=500
    )


def folder(sid):
    return ROOT / "sessions" / sid


VERSION = "1.0.0"


def receipt(sid, status):
    return {
        "schema_version": "1.0",
        "session_id": sid,
        "status": status,
        "poll_after_ms": 1200,
    }


def process(job, start, keys):
    sid = job.session_id
    path = folder(sid)

    def change_status(status):
        with database() as db:
            db.execute("UPDATE sessions SET status=? WHERE id=?", (status, sid))

    try:
        out = run(job, change_status)
        doc = out["extraction"]
        result = Completed(
            **receipt(sid, "COMPLETED"),
            **keys,
            contract_id=job.contract_json.contract_id,
            artifacts={"pdf_pages_url": f"/sessions/{sid}/pages"},
            latency_ms={
                **out["latency_ms"],
                "total_ms": round((perf_counter() - start) * 1000, 2),
            },
            extraction=doc,
            reviews=[],
            **{k: v for k, v in out["compliance"].items() if k != "schema_version"},
        ).model_dump()
        (path / "result.json").write_text(json.dumps(result, ensure_ascii=False))
        with database() as db:
            db.execute(
                "INSERT OR REPLACE INTO extractions VALUES (?,?)",
                (sid, json.dumps(doc)),
            )
            db.executemany(
                "INSERT INTO discrepancies VALUES (?,?)",
                [(sid, json.dumps(x)) for x in result["discrepancies"]],
            )
            db.execute("UPDATE sessions SET status='COMPLETED' WHERE id=?", (sid,))
    except Exception as exc:
        code = "ERR_PIPELINE"
        if isinstance(exc, TimeoutError):
            code = "ERR_OCR_TIMEOUT"
        elif isinstance(exc, (pymupdf.FileDataError, ValueError, RuntimeError)):
            code = "ERR_PDF_CORRUPT"
        elif isinstance(exc, OSError):
            code = "ERR_STORAGE_IO"
        logging.getLogger(__name__).exception("Session %s failed", sid)
        with database() as db:
            db.execute(
                "UPDATE sessions SET status='FAILED',error=?,error_code=? WHERE id=?",
                (str(exc), code, sid),
            )


@app.post("/sessions", status_code=202, response_model=Receipt)
def create(invoice: UploadFile, contract: UploadFile):
    start = perf_counter()
    raw = invoice.file.read(15_000_001)
    content = contract.file.read(1_000_001)
    if len(raw) > 15_000_000 or len(content) > 1_000_000:
        raise HTTPException(413, "Giới hạn hóa đơn 15 MB và hợp đồng 1 MB")
    if not raw.startswith((b"%PDF-", b"\xff\xd8\xff", b"\x89PNG")):
        raise HTTPException(415, "Cần PDF, PNG hoặc JPEG")
    try:
        spec = Contract.model_validate(json.loads(content, parse_float=Decimal))
    except ValueError as exc:
        raise HTTPException(
            422, {"error_code": "ERR_CONTRACT_INVALID", "message": str(exc)}
        ) from exc
    canonical = json.dumps(spec.model_dump(mode="json"), sort_keys=True)
    keys = {
        "invoice_sha256": hashlib.sha256(raw).hexdigest(),
        "contract_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
        "pipeline_version": VERSION,
    }
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute(
            "SELECT id,status FROM sessions WHERE invoice_sha256=:invoice_sha256 AND contract_sha256=:contract_sha256 AND pipeline_version=:pipeline_version AND status!='FAILED'",
            keys,
        ).fetchone()
        if old:
            return receipt(old["id"], old["status"])
        sid = f"ses_{date.today():%Y%m%d}_{uuid4().hex[:12]}"
        path = folder(sid)
        path.mkdir(parents=True)
        file = path / ("input.pdf" if raw.startswith(b"%PDF") else "input.img")
        file.write_bytes(raw)
        (path / "contract.json").write_text(canonical)
        job = Job(
            schema_version="1.0",
            session_id=sid,
            file_uri=file.resolve().as_uri(),
            contract_json=spec,
            config={"dpi": 200, "match_review_min": 0.62, "match_accept_min": 0.82},
        )
        db.execute(
            "INSERT INTO sessions(id,status,invoice_sha256,contract_sha256,pipeline_version) VALUES (:id,'QUEUED',:invoice_sha256,:contract_sha256,:pipeline_version)",
            dict(id=sid, **keys),
        )
    app.state.worker.submit(process, job, start, keys)
    return receipt(sid, "QUEUED")


@app.get("/sessions/{sid}", response_model=SessionResponse)
def get(sid: str):
    with database() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy phiên")
        reviews = db.execute(
            "SELECT * FROM reviews WHERE session_id=? ORDER BY rowid", (sid,)
        )
        data = dict(
            **receipt(sid, row["status"]),
            error_code=row["error_code"],
            error=row["error"],
            reviews=list(map(dict, reviews)),
        )
    if row["status"] == "COMPLETED":
        data = {
            **json.loads((folder(sid) / "result.json").read_text()),
            "reviews": data["reviews"],
        }
    return data


def completed(sid):
    data = get(sid)
    if data["status"] != "COMPLETED":
        raise HTTPException(500 if data["status"] == "FAILED" else 409, data["status"])
    return data


@app.get("/sessions/{sid}/pages/{number}")
def page(sid: str, number: int):
    if not 1 <= number <= completed(sid)["extraction"]["page_count"]:
        raise HTTPException(404)
    return FileResponse(folder(sid) / "pages" / f"{number}.png")


@app.post("/sessions/{sid}/decision", response_model=Completed)
def decide(sid: str, review: Review):
    completed(sid)
    with database() as db:
        db.execute(
            "INSERT INTO reviews(session_id,decision,note) VALUES (?,?,?)",
            (sid, review.decision, review.note),
        )
    return get(sid)


@app.get("/sessions/{sid}/report")
def report(sid: str, format: str = "json"):
    result = completed(sid)
    if format == "md":
        body = f"# {result['contract_id']} • {result['decision']}\n\n{result['draft_email']}\n\n## Lịch sử\n"
        body += "\n".join(
            f"- {r['created_at']} {r['decision']} {r['note']}"
            for r in result["reviews"]
        )
    elif format == "json":
        body = json.dumps(result, ensure_ascii=False, indent=2)
    else:
        raise HTTPException(422, "json / md")
    return Response(
        body,
        media_type="text/markdown" if format == "md" else "application/json",
        headers={"Content-Disposition": f"attachment; filename=report.{format}"},
    )


@app.get("/samples/contract.json")
def sample_contract():
    return FileResponse("contracts/v1/fixtures/sow_37451664_contract.json")


app.mount("/samples", StaticFiles(directory="samples"))
app.mount("/", StaticFiles(directory="apps/web/dist", html=True, check_dir=False))
