import sqlite3
import os
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(os.getenv("INVOICE_DATA", "data"))


@contextmanager
def database():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "app-v1.sqlite", timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def init():
    with database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, status TEXT, error TEXT, error_code TEXT, invoice_sha256 TEXT, contract_sha256 TEXT, pipeline_version TEXT,
          created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS extractions(session_id TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS discrepancies(session_id TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS reviews(session_id TEXT, decision TEXT, note TEXT,
          created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        UPDATE sessions SET status='FAILED', error='Worker interrupted',error_code='ERR_PIPELINE'
          WHERE status IN ('QUEUED','OCR_RUNNING','MATCHING_RUNNING');
        """)
