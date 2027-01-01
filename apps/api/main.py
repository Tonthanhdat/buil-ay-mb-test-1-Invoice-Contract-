import hashlib
import json
import logging
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from contracts.models import Completed, Contract, Failed, Job, Pending, Receipt, Review
from db.db import ROOT, database, init

from .access import Principal, bearer, init_accounts, principal, router, uploader
from .worker import StageError, child_env, run


def migrate_snapshots():
    with database() as db:
        legacy = db.execute(
            "SELECT id FROM sessions WHERE status='COMPLETED' AND NOT EXISTS "
            "(SELECT 1 FROM snapshots WHERE session_id=sessions.id)"
        ).fetchall()
        for row in legacy:
            sid = row["id"]
            try:
                result = Completed.model_validate_json(
                    (folder(sid) / "result.json").read_bytes()
                ).model_dump()
                for entry in db.execute(
                    "SELECT * FROM reviews WHERE session_id=? ORDER BY rowid", (sid,)
                ):
                    result["reviews"].append(
                        {
                            **dict(entry),
                            "reason": entry["note"],
                            "actor_id": "legacy",
                            "audit_id": "legacy-" + str(len(result["reviews"])),
                            "snapshot_hash": "legacy",
                        }
                    )
                save_snapshot(db, result)
            except (OSError, ValueError):
                logging.exception("Could not migrate %s", sid)


@asynccontextmanager
async def lifespan(app):
    init()
    init_accounts()
    migrate_snapshots()
    # Serialize jobs; document parsing runs in a separate process.
    with ThreadPoolExecutor(max_workers=1) as worker:
        app.state.worker = worker
        yield


app = FastAPI(lifespan=lifespan)
app.include_router(router)


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path.rstrip("/")
    if request.method == "POST":
        if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
            return await http_error(request, HTTPException(403, "Yêu cầu khác nguồn"))
        if path == "/auth/login":
            if (
                request.headers.get("content-type", "").split(";")[0]
                != "application/json"
            ):
                return await http_error(request, HTTPException(415, "Cần JSON"))
            length = request.headers.get("content-length", "")
            if not length.isdigit() or len(length) > 5 or int(length) > 8192:
                return await http_error(request, HTTPException(413, "Dữ liệu quá lớn"))
    upload = path == "/sessions"
    decision = path.startswith("/sessions/") and path.endswith("/decision")
    if request.method == "POST" and (upload or decision):
        try:
            user = principal(request, await bearer(request))
            if upload:
                uploader(user)
            elif user.role != "reviewer":
                raise HTTPException(403, "Không có quyền duyệt")
            expected = "multipart/form-data" if upload else "application/json"
            if (
                request.headers.get("content-type", "")
                .partition(";")[0]
                .strip()
                .lower()
                != expected
            ):
                raise HTTPException(415, "Content-Type không hợp lệ")
            size = request.headers.get("content-length", "")
            if not size.isdecimal():
                raise HTTPException(411, "Thiếu Content-Length")
            if len(size) > 10 or int(size) > (16_100_000 if upload else 16_384):
                raise HTTPException(413, "Dữ liệu vượt giới hạn")
        except HTTPException as exc:
            return await http_error(request, exc)
    response = await call_next(request)
    if request.url.path.startswith(("/sessions", "/me", "/auth/")):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    body = exc.detail if isinstance(exc.detail, dict) else {"message": exc.detail}
    return JSONResponse(
        {"schema_version": "1.0", **body},
        status_code=exc.status_code,
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    if request.url.path.startswith("/auth/"):
        return JSONResponse(
            {"message": "Thông tin đăng nhập không hợp lệ."}, status_code=422
        )
    return JSONResponse({"schema_version": "1.0", "message": str(exc)}, status_code=422)


@app.exception_handler(sqlite3.Error)
@app.exception_handler(OSError)
async def io_error(request, exc):
    return JSONResponse(
        {"schema_version": "1.0", "error_code": "ERR_STORAGE_IO"}, status_code=500
    )


def folder(sid):
    return ROOT / "sessions" / sid


VERSION = "1.5.0"
ACTIONS = json.loads((Path(__file__).parents[1] / "actions.json").read_bytes())


def receipt(sid, status):
    return {
        "schema_version": "1.0",
        "session_id": sid,
        "status": status,
        "poll_after_ms": 1200,
    }


class Snapshot(Completed):
    snapshot_hash: str
    version: int
    audit_id: str | None = None


class Decision(Review):
    actor_id: str
    snapshot_hash: str = Field(pattern="^[a-f0-9]{64}$")
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S")


def save_snapshot(db, result):
    item = {**result, "version": result.get("version", 0) + 1}
    item.pop("snapshot_hash", None)
    body = json.dumps(item, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(body.encode()).hexdigest()
    db.execute(
        "INSERT INTO snapshots VALUES (?,?,?,?)",
        (item["session_id"], item["version"], digest, body),
    )
    return {**item, "snapshot_hash": digest}


def snapshot(db, sid, digest=None):
    sql = "SELECT hash,body FROM snapshots WHERE session_id=? "
    if digest is None:
        row = db.execute(sql + "ORDER BY version DESC LIMIT 1", (sid,)).fetchone()
    else:
        row = db.execute(sql + "AND hash=?", (sid, digest)).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy phiên bản")
    return {**json.loads(row["body"]), "snapshot_hash": row["hash"]}


def process(job, start, keys):
    sid = job.session_id
    path = folder(sid)

    def change_status(status, extraction=None):
        if extraction is not None:
            body = json.dumps(extraction, ensure_ascii=False)
            (path / "extraction.json").write_text(body, encoding="utf-8")
        with database() as db:
            if extraction is not None:
                db.execute("INSERT INTO extractions VALUES (?,?)", (sid, body))
            db.execute("UPDATE sessions SET status=? WHERE id=?", (status, sid))

    try:
        if job.file_uri not in {
            (path / name).resolve().as_uri() for name in ("input.pdf", "input.img")
        }:
            raise ValueError("Invalid file scope")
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
        (path / "result.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
        with database() as db:
            save_snapshot(db, result)
            db.executemany(
                "INSERT INTO discrepancies VALUES (?,?)",
                [(sid, json.dumps(x)) for x in result["discrepancies"]],
            )
            db.execute("UPDATE sessions SET status='COMPLETED' WHERE id=?", (sid,))
    except Exception as exc:
        code = "ERR_PIPELINE"
        if isinstance(exc, StageError):
            code = str(exc)
        elif isinstance(exc, TimeoutError):
            code = "ERR_OCR_TIMEOUT"
        elif isinstance(exc, (OSError, sqlite3.Error)):
            code = "ERR_STORAGE_IO"
        logging.getLogger(__name__).exception("Session %s failed", sid)
        with database() as db:
            db.execute(
                "UPDATE sessions SET status='FAILED',error=?,error_code=? WHERE id=?",
                ("Xử lý thất bại", code, sid),
            )


@app.get("/me", response_model=Principal)
def me(user=Depends(principal)):
    return user


@app.post(
    "/sessions",
    status_code=202,
    response_model=Receipt,
    responses={200: {"model": Snapshot}},
)
def create(invoice: UploadFile, contract: UploadFile, user=Depends(uploader)):

    raw = invoice.file.read(15_000_001)
    content = contract.file.read(1_000_001)
    if len(raw) > 15_000_000 or len(content) > 1_000_000:
        raise HTTPException(413, "Giới hạn hóa đơn 15 MB và hợp đồng 1 MB")
    allowed = {
        b"%PDF-": "application/pdf",
        b"\xff\xd8\xff": "image/jpeg",
        b"\x89PNG\r\n\x1a\n": "image/png",
    }
    mime = next((v for k, v in allowed.items() if raw.startswith(k)), None)
    if (
        not mime
        or invoice.content_type != mime
        or contract.content_type != "application/json"
    ):
        raise HTTPException(415, "MIME không hợp lệ")
    return enqueue(raw, content, mime)


def cached(db, cache_key, keys):
    row = db.execute(
        "SELECT id,status FROM session_cache JOIN sessions ON session_id=id "
        "WHERE cache_key=:cache_key AND invoice_sha256=:invoice_sha256 "
        "AND contract_sha256=:contract_sha256 AND pipeline_version=:pipeline_version "
        "AND status!='FAILED'",
        dict(cache_key=cache_key, **keys),
    ).fetchone()
    if not row:
        return None
    if row["status"] == "COMPLETED":
        return JSONResponse(snapshot(db, row["id"]))
    return receipt(row["id"], row["status"])


def parse_contract(content):
    def invalid_contract(message):
        return HTTPException(
            422, {"error_code": "ERR_CONTRACT_INVALID", "message": message}
        )

    try:
        payload = json.loads(content, parse_float=Decimal)
    except (ValueError, RecursionError) as exc:
        raise invalid_contract(
            "Không đọc được JSON. Kiểm tra cú pháp và mã hóa tệp."
        ) from exc
    if not isinstance(payload, dict):
        raise invalid_contract("Hợp đồng phải là một đối tượng JSON.")
    rows = payload.get("line_items")
    if isinstance(rows, list) and rows:
        # Legacy SOW exports do not carry the API schema version.
        if any(isinstance(row, dict) and "max_quantity" in row for row in rows):
            payload.setdefault("schema_version", "1.0")
        for number, row in enumerate(rows, 1):
            if not isinstance(row, dict):
                raise invalid_contract(f"Dòng {number} phải là một đối tượng JSON.")
            if "qty" not in row and "max_quantity" not in row:
                raise invalid_contract(f"Dòng {number} thiếu qty hoặc max_quantity.")
            if "qty" in row and "max_quantity" in row:
                raise invalid_contract(
                    f"Dòng {number} chỉ được khai báo qty hoặc max_quantity."
                )
    try:
        return Contract.model_validate(payload)
    except ValidationError as exc:
        messages = []
        for error in exc.errors(include_input=False, include_url=False):
            loc = error["loc"]
            prefix = ""
            if len(loc) >= 2 and loc[0] == "line_items":
                prefix = f"Dòng {loc[1] + 1}: "
                if len(loc) >= 4:
                    is_cap = "max_quantity" in rows[loc[1]]
                    if (loc[2] == "CappedItem") != is_cap:
                        continue
            field = loc[-1]
            reason = "thiếu" if error["type"] == "missing" else "không hợp lệ"
            messages.append(f"{prefix}{field} {reason}")
        raise invalid_contract(
            ". ".join(messages[:6]) or "Hợp đồng không hợp lệ."
        ) from exc


def enqueue(raw, content, mime):
    start = perf_counter()
    spec = parse_contract(content)
    canonical = json.dumps(spec.model_dump(mode="json"), sort_keys=True)
    digest = hashlib.sha256(raw)
    digest.update(canonical.encode())
    digest.update(VERSION.encode())
    cache_key = digest.hexdigest()
    keys = {
        "invoice_sha256": hashlib.sha256(raw).hexdigest(),
        "contract_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
        "pipeline_version": VERSION,
    }
    # Identical bytes were already inspected before admission to this cache.
    with database() as db:
        hit = cached(db, cache_key, keys)
        if hit is not None:
            return hit
    try:
        check = subprocess.run(
            [sys.executable, "-m", "apps.api.ocr_process", "inspect"],
            input=raw,
            env=child_env(),
            capture_output=True,
            timeout=10,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "Hết thời gian kiểm tra tài liệu") from exc
    if check.returncode or check.stdout.strip() != (
        b"pdf" if mime == "application/pdf" else b"image"
    ):
        raise HTTPException(
            422,
            {
                "error_code": "ERR_PDF_CORRUPT",
                "message": "Tài liệu không hợp lệ hoặc vượt giới hạn 30 trang",
            },
        )
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        # A concurrent upload may have won while inspection was running.
        hit = cached(db, cache_key, keys)
        if hit is not None:
            return hit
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
        db.execute(
            "INSERT OR REPLACE INTO session_cache VALUES (?,?)", (cache_key, sid)
        )
    app.state.worker.submit(process, job, start, keys)
    return receipt(sid, "QUEUED")


@app.post(
    "/sessions/{sid}/retry",
    status_code=202,
    response_model=Receipt,
    responses={200: {"model": Snapshot}},
)
def retry_failed(sid: str, user=Depends(uploader)):
    with database() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404)
    if row["status"] != "FAILED":
        raise HTTPException(409, "Chỉ thử lại phiên lỗi")
    path = folder(sid)
    original = path / "input.img"
    if not original.exists():
        original = path / "input.pdf"
    raw = original.read_bytes()
    content = (path / "contract.json").read_bytes()
    if (
        hashlib.sha256(raw).hexdigest() != row["invoice_sha256"]
        or hashlib.sha256(content).hexdigest() != row["contract_sha256"]
    ):
        raise HTTPException(409, "Tệp gốc đã thay đổi")
    return enqueue(
        raw, content, "application/pdf" if original.suffix == ".pdf" else "image"
    )


@app.get("/sessions/{sid}", response_model=Snapshot | Pending | Failed)
def get(sid: str, user=Depends(principal)):
    with database() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy phiên")
        if row["status"] == "COMPLETED":
            return snapshot(db, sid)
        return dict(
            **receipt(sid, row["status"]),
            error_code=row["error_code"],
            error=row["error"],
        )


def completed(db, sid, digest=None):
    row = db.execute("SELECT status FROM sessions WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404)
    if row["status"] != "COMPLETED":
        raise HTTPException(500 if row["status"] == "FAILED" else 409, row["status"])
    return snapshot(db, sid, digest)


@app.get("/sessions/{sid}/pages/{number}")
def page(sid: str, number: int, user=Depends(principal)):
    with database() as db:
        if not 1 <= number <= completed(db, sid)["extraction"]["page_count"]:
            raise HTTPException(404)
    return FileResponse(
        folder(sid) / "pages" / f"{number}.png",
        headers={"Cache-Control": "private, no-store"},
    )


@app.post("/sessions/{sid}/decision", response_model=Snapshot)
def decide(sid: str, review: Decision, user=Depends(principal)):
    if user.role != "reviewer" or user.actor_id != review.actor_id:
        raise HTTPException(403, "Không có quyền duyệt")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current = completed(db, sid)
        if review.snapshot_hash != current["snapshot_hash"]:
            raise HTTPException(409, "Phiên đã thay đổi. Tải lại trước khi duyệt.")
        version = current["version"] + 1
        audit_id = f"audit_v{version}_{uuid4().hex}"
        db.execute(
            "INSERT INTO decision_audit(audit_id,session_id,version,actor_id,snapshot_hash,decision,reason) "
            "VALUES(?,?,?,?,?,?,?)",
            (
                audit_id,
                sid,
                version,
                user.actor_id,
                review.snapshot_hash,
                review.decision,
                review.reason,
            ),
        )
        entry = dict(
            db.execute(
                "SELECT * FROM decision_audit WHERE audit_id=?", (audit_id,)
            ).fetchone()
        )
        current["reviews"].append(entry)
        current["audit_id"] = audit_id
        return save_snapshot(db, current)


@app.get("/sessions/{sid}/report")
def report(
    sid: str,
    snapshot_hash: str = Query(pattern="^[a-f0-9]{64}$"),
    format: str = "json",
    actor_id: str | None = None,
    user=Depends(principal),
):
    if actor_id is not None and actor_id != user.actor_id:
        raise HTTPException(403, "Người xuất không khớp token")
    if format not in ("md", "json"):
        raise HTTPException(422, "json / md")
    export_id = "export_" + uuid4().hex
    with database() as db:
        result = completed(db, sid, snapshot_hash)
        export = db.execute(
            "INSERT INTO report_audit(export_id,session_id,snapshot_hash,actor_id,format) "
            "VALUES(?,?,?,?,?) RETURNING *",
            (export_id, sid, snapshot_hash, user.actor_id, format),
        ).fetchone()
        result["actor_id"] = user.actor_id
        result["export"] = dict(export)
    result["recommendation"] = ACTIONS[result["decision"]]
    for issue in result["discrepancies"]:
        issue["recommendation"] = ACTIONS.get(issue["severity"]) or ACTIONS.get(
            issue["code"], ACTIONS["fallback"]
        )
    if format == "md":
        doc = result["extraction"]
        body = (
            f"# {result['contract_id']} • {result['decision']}\n\n"
            f"## Đề xuất xử lý\n\n{result['recommendation']}\n\n## Hóa đơn\n\n"
        )
        for key, field in doc["header"].items():
            body += f"- {key} · {field['value']}\n"
        body += "\n## Dòng hàng\n\n"
        basis = "sau thuế" if result.get("price_basis") == "gross" else "trước thuế"
        body += f"Đối chiếu đơn giá {basis}.\n\n"
        for i, row in enumerate(doc["line_items"], 1):
            label = "trước thuế" if row.get("vat_rate") is not None else "trên hóa đơn"
            body += (
                f"{i}. {row['sku'] or '—'} · {row['description']} · SL {row['qty']} "
                f"· Đơn giá {label} {row['unit_price']} · Tổng {label} {row['line_total']}"
            )
            if row.get("gross_total") is not None:
                body += (
                    f" · Đơn giá sau thuế {row.get('gross_unit_price') or '—'}"
                    f" · Tổng sau thuế {row['gross_total']}"
                )
            body += f" · Trang {row['evidence']['page_number']}\n"
        body += f"\n## Email dự thảo\n\n{result['draft_email']}\n\n## Lịch sử\n"
        body += "\n".join(
            f"- {r['created_at']} {r['actor_id']} {r['decision']} {r['reason']} · {r['audit_id']} · {r['snapshot_hash']}"
            for r in result["reviews"]
        )

        timing = result["latency_ms"]
        body += (
            f"\n\n## Phiên {sid}\n\n"
            f"Người xuất {user.actor_id} · {export['created_at']} UTC · {export_id}\n\n"
            f"Snapshot {snapshot_hash} · v{result['version']}\n\n"
            f"Schema {result['schema_version']} · Pipeline {result['pipeline_version']}\n\n"
            f"OCR {timing['ocr_ms']} ms · Khớp {timing['match_ms']} ms · "
            f"Tổng {timing['total_ms']} ms\n\n## Bằng chứng\n"
        )
        for issue in result["discrepancies"]:
            body += f"\n- {issue['severity']} · {issue['code']}"
            body += (
                f" · Dòng {issue['line'] or 'chung'} · {issue['actual']} → {issue['expected']}"
                f"\n  {issue['recommendation']}"
            )
            ev = issue["evidence"]
            if ev:
                body += f" · Trang {ev['page_number']} · {ev['source']} · bbox {ev['bbox']}\n"
                body += "  > " + ev["raw_text"].replace("\n", "\n  > ") + "\n"
            else:
                body += " · Thiếu bằng chứng\n"
    else:
        body = json.dumps(result, ensure_ascii=False, indent=2)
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
