"""SQLite storage. Each operation owns its connection and transaction."""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from uuid import uuid4

from contracts.models import Completed, Extraction, Review

ROOT = Path(os.getenv("INVOICE_DATA", "data"))
_KEY = ("invoice_sha256", "contract_sha256", "pipeline_version")
_TIMINGS = ("ocr_ms", "match_ms", "total_ms")


def _save_metadata(db, result):
    sid = result.session_id
    row = _session(db, sid)
    if any(row[k] != getattr(result, k) for k in _KEY):
        raise ValueError("Result does not match session inputs")
    db.execute(
        """
        UPDATE sessions SET decision=?, contract_id=?, draft_email=?,
            pdf_pages_url=?, poll_after_ms=?, ocr_ms=?, match_ms=?, total_ms=?
        WHERE id=?
    """,
        (
            result.decision,
            result.contract_id,
            result.draft_email,
            result.artifacts.pdf_pages_url,
            result.poll_after_ms,
            *(getattr(result.latency_ms, k) for k in _TIMINGS),
            sid,
        ),
    )


def _import_metadata(db, sid):
    # The v1 API writes result.json before its final SQL update.
    if not re.fullmatch(r"ses_[0-9]{8}_[0-9a-f]{12}", sid):
        raise ValueError("Invalid session ID")
    result = Completed.model_validate_json(
        (ROOT / "sessions" / sid / "result.json").read_bytes()
    )
    if result.session_id != sid:
        raise ValueError("Wrong session in result file")
    _save_metadata(db, result)


@contextmanager
def database():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "app-v1.sqlite", timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        pending = []
        db.create_function("capture_completion", 1, pending.append)
        with db:
            yield db
            for sid in pending:
                _import_metadata(db, sid)
    finally:
        db.close()


_SCHEMA = """
CREATE TABLE sessions(
    id TEXT PRIMARY KEY NOT NULL,
    status TEXT NOT NULL CHECK(status IN
        ('QUEUED','PROCESSING','OCR_RUNNING','MATCHING_RUNNING','COMPLETED','FAILED')),
    error TEXT, error_code TEXT,
    invoice_sha256 TEXT NOT NULL, contract_sha256 TEXT NOT NULL,
    pipeline_version TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decision TEXT CHECK(decision IN ('PASS','REVIEW','REJECT')),
    contract_id TEXT, draft_email TEXT, pdf_pages_url TEXT, poll_after_ms INTEGER,
    ocr_ms REAL CHECK(ocr_ms>=0), match_ms REAL CHECK(match_ms>=0),
    total_ms REAL CHECK(total_ms>=0)
);
CREATE UNIQUE INDEX active_inputs ON sessions(invoice_sha256,contract_sha256,pipeline_version)
    WHERE status!='FAILED';
CREATE TABLE extractions(
    session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    body TEXT NOT NULL CHECK(json_valid(body))
);
-- Preserve two-value positional inserts from the API. SQLite's rowid is
-- the integer primary key, allowing repeated identical issues in input order.
CREATE TABLE discrepancies(
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    body TEXT NOT NULL CHECK(json_valid(body))
);
CREATE INDEX issues_by_session ON discrepancies(session_id);
CREATE TABLE reviews(
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    decision TEXT NOT NULL CHECK(decision IN ('APPROVE','REVIEW','REJECT')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX reviews_by_session ON reviews(session_id);
CREATE TRIGGER transition BEFORE UPDATE OF status ON sessions
WHEN NEW.status != OLD.status AND NOT (
    (OLD.status='QUEUED' AND NEW.status IN ('PROCESSING','OCR_RUNNING','FAILED'))
    OR (OLD.status='OCR_RUNNING' AND NEW.status IN ('MATCHING_RUNNING','FAILED'))
    OR (OLD.status IN ('PROCESSING','MATCHING_RUNNING') AND NEW.status IN ('COMPLETED','FAILED'))
)
BEGIN SELECT RAISE(ABORT,'Invalid session transition'); END;
CREATE TRIGGER api_completion AFTER UPDATE OF status ON sessions
WHEN NEW.status='COMPLETED' AND NEW.decision IS NULL
BEGIN SELECT capture_completion(NEW.id); END;
CREATE TRIGGER review_completed BEFORE INSERT ON reviews
WHEN (SELECT status FROM sessions WHERE id=NEW.session_id)!='COMPLETED'
BEGIN SELECT RAISE(ABORT,'Review requires a completed session'); END;
"""


_API_SCHEMA = """
CREATE TABLE IF NOT EXISTS session_cache(cache_key TEXT PRIMARY KEY, session_id TEXT);
CREATE TABLE IF NOT EXISTS ocr_grants(
  token_hash TEXT PRIMARY KEY, session_id TEXT, filename TEXT, expires INTEGER);
DELETE FROM ocr_grants WHERE expires < unixepoch();
CREATE TABLE IF NOT EXISTS snapshots(
  session_id TEXT, version INTEGER, hash TEXT UNIQUE, body TEXT,
  PRIMARY KEY(session_id,version));
CREATE TABLE IF NOT EXISTS decision_audit(
  audit_id TEXT PRIMARY KEY, session_id TEXT, version INTEGER, actor_id TEXT,
  snapshot_hash TEXT, decision TEXT, reason TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(session_id,version));
CREATE TABLE IF NOT EXISTS report_audit(
  export_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, snapshot_hash TEXT NOT NULL,
  actor_id TEXT NOT NULL, format TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS stage_attempts(
  session_id TEXT, stage TEXT, attempt INTEGER, error_code TEXT,
  dead_letter INTEGER, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def _apply_schema(db, schema):
    # Keep schema changes inside the migration transaction, including triggers.
    statement = ""
    for line in schema.splitlines(True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""


def init():
    """Initialize or upgrade the original unversioned database at worker startup."""
    with database() as db:
        # executescript commits any preceding transaction, so begin inside it.
        db.executescript("BEGIN IMMEDIATE;")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("Unsupported database version")
        if not version:
            legacy = db.execute("PRAGMA table_info(sessions)").fetchone()
            tables = ("sessions", "extractions", "discrepancies", "reviews")
            if legacy:
                for table in tables:
                    db.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
            _apply_schema(db, _SCHEMA)
            if legacy:
                db.execute("""INSERT INTO sessions(id,status,error,error_code,invoice_sha256,
                    contract_sha256,pipeline_version,created_at) SELECT * FROM old_sessions""")
                for table in ("extractions", "discrepancies"):
                    db.execute(
                        f"INSERT INTO {table} SELECT * FROM old_{table} ORDER BY rowid"
                    )
                db.execute("""INSERT INTO reviews(session_id,decision,note,created_at)
                    SELECT * FROM old_reviews ORDER BY rowid""")
                for row in db.execute(
                    "SELECT id FROM sessions WHERE status='COMPLETED'"
                ):
                    try:
                        _import_metadata(db, row["id"])
                    except FileNotFoundError:
                        pass  # Keep recoverable extraction and issue data.
                for table in tables:
                    db.execute(f"DROP TABLE old_{table}")
            db.execute("PRAGMA user_version=1")
        _apply_schema(db, _API_SCHEMA)
        db.execute("""UPDATE sessions SET status='FAILED', error='Worker interrupted',
            error_code='ERR_PIPELINE' WHERE status NOT IN ('COMPLETED','FAILED')""")


def _session(db, sid):
    row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    if row is None:
        raise KeyError(sid)
    return row


def create_session(invoice_sha256, contract_sha256, pipeline_version):
    """Return a new or existing session ID using the API's canonical hashes."""
    hashes = (invoice_sha256.lower(), contract_sha256.lower())
    if not all(re.fullmatch("[a-f0-9]{64}", value) for value in hashes):
        raise ValueError("Expected hexadecimal SHA-256 digests")
    keys = (*hashes, pipeline_version)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT id FROM sessions WHERE invoice_sha256=?
            AND contract_sha256=? AND pipeline_version=? AND status!='FAILED'""",
            keys,
        ).fetchone()
        if row:
            return row["id"]
        sid = f"ses_{date.today():%Y%m%d}_{uuid4().hex[:12]}"
        db.execute(
            """INSERT INTO sessions(id,status,invoice_sha256,contract_sha256,
            pipeline_version) VALUES (?,'QUEUED',?,?,?)""",
            (sid, *keys),
        )
        return sid


def update_status(sid, status, *, error=None, error_code=None):
    """Complete sessions through save_result so all output commits together."""
    if status not in ("PROCESSING", "FAILED"):
        raise ValueError("Use create_session or save_result for creation or completion")
    if status == "FAILED" and (error is None or not error_code):
        raise ValueError("Failure requires error and error_code")
    with database() as db:
        if not db.execute(
            "UPDATE sessions SET status=?,error=?,error_code=? WHERE id=?",
            (status, error, error_code, sid),
        ).rowcount:
            raise KeyError(sid)


def get_status(sid):
    with database() as db:
        return _session(db, sid)["status"]


def save_extraction(sid, extraction):
    body = Extraction.model_validate(extraction).model_dump_json()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if _session(db, sid)["status"] != "PROCESSING":
            raise ValueError("Extraction requires a processing session")
        db.execute("INSERT OR REPLACE INTO extractions VALUES (?,?)", (sid, body))


def save_result(result):
    """Store a Completed payload atomically. Reviews are appended independently."""
    result = Completed.model_validate(result)
    sid = result.session_id
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if _session(db, sid)["status"] not in ("PROCESSING", "MATCHING_RUNNING"):
            raise ValueError("Session is not processing")
        db.execute(
            "INSERT OR REPLACE INTO extractions VALUES (?,?)",
            (sid, result.extraction.model_dump_json()),
        )
        db.executemany(
            "INSERT INTO discrepancies VALUES (?,?)",
            [(sid, issue.model_dump_json()) for issue in result.discrepancies],
        )
        _save_metadata(db, result)
        db.execute("UPDATE sessions SET status='COMPLETED' WHERE id=?", (sid,))


def add_review(sid, review):
    review = Review.model_validate(review)
    with database() as db:
        db.execute(
            "INSERT INTO reviews(session_id,decision,note) VALUES (?,?,?)",
            (sid, review.decision, review.note),
        )


def _extraction(db, sid):
    row = db.execute(
        "SELECT body FROM extractions WHERE session_id=?", (sid,)
    ).fetchone()
    return json.loads(row["body"]) if row else None


def _issues(db, sid):
    return [
        json.loads(row["body"])
        for row in db.execute(
            "SELECT body FROM discrepancies WHERE session_id=? ORDER BY rowid", (sid,)
        )
    ]


def _reviews(db, sid):
    return list(
        map(
            dict,
            db.execute(
                """SELECT session_id,decision,note,created_at
        FROM reviews WHERE session_id=? ORDER BY id""",
                (sid,),
            ),
        )
    )


def get_extraction(sid):
    with database() as db:
        return _extraction(db, sid)


def get_discrepancies(sid):
    with database() as db:
        return _issues(db, sid)


def get_review_history(sid):
    with database() as db:
        return _reviews(db, sid)


def get_report_data(sid):
    with database() as db:
        db.execute("BEGIN")
        row = _session(db, sid)
        if row["status"] != "COMPLETED" or row["decision"] is None:
            raise ValueError("Completed report unavailable")
        return Completed(
            schema_version="1.0",
            session_id=sid,
            status="COMPLETED",
            **{
                k: row[k]
                for k in (
                    *_KEY,
                    "contract_id",
                    "decision",
                    "draft_email",
                    "poll_after_ms",
                )
            },
            artifacts={"pdf_pages_url": row["pdf_pages_url"]},
            latency_ms={k: row[k] for k in _TIMINGS},
            extraction=_extraction(db, sid),
            discrepancies=_issues(db, sid),
            reviews=_reviews(db, sid),
        ).model_dump()
