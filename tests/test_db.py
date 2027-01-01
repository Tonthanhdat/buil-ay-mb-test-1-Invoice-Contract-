import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from database import db
from db import db as api_db


class Storage(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = patch.object(db, "ROOT", Path(directory.name))
        root.start()
        self.addCleanup(root.stop)
        db.init()
        self.result = json.loads(
            Path("contracts/v1/fixtures/mock_session_completed.json").read_bytes()
        )
        self.keys = tuple(
            self.result[k]
            for k in ("invoice_sha256", "contract_sha256", "pipeline_version")
        )
        self.sid = db.create_session(*self.keys)
        self.result["session_id"] = self.sid
    # Chống tạo session trùng
    def test_idempotency_and_retry(self):
        self.assertEqual(db.get_status(self.sid), "QUEUED")
        with self.assertRaises(sqlite3.IntegrityError):
            with db.database() as conn:
                conn.execute("UPDATE sessions SET status='COMPLETED'")
        db.update_status(
            self.sid, "FAILED", error="bad input", error_code="ERR_PIPELINE"
        )
        self.assertEqual(db.get_status(self.sid), "FAILED")
        with ThreadPoolExecutor(6) as pool:
            ids = set(pool.map(lambda _: db.create_session(*self.keys), range(18)))
        self.assertEqual(len(ids), 1)
        self.assertNotIn(self.sid, ids)
        self.assertNotIn(db.create_session(*self.keys[:2], "2"), ids)
        self.assertNotIn(db.create_session(self.keys[0], "a" * 64, self.keys[2]), ids)
        with self.assertRaises(ValueError):
            db.create_session("invalid", *self.keys[1:])

    def test_evidence_and_validation(self):
        db.update_status(self.sid, "PROCESSING")
        doc = self.result["extraction"]
        db.save_extraction(self.sid, doc)
        self.assertEqual(db.get_extraction(self.sid), doc)
        doc["line_items"][0]["evidence"]["bbox"] = [2]
        with self.assertRaises(ValueError):
            db.save_extraction(self.sid, doc)
        self.assertNotEqual(db.get_extraction(self.sid), doc)

    def test_report_and_reviews(self):
        review = dict(schema_version="1.0", decision="REVIEW", note="check")
        with self.assertRaises(sqlite3.IntegrityError):
            db.add_review(self.sid, review)
        db.update_status(self.sid, "PROCESSING")
        db.save_result(self.result)

        # print results
        print("INPUT:", json.dumps(self.result, indent=2))
        print("OUTPUT:", json.dumps(db.get_report_data(self.sid), indent=2))

        self.assertEqual(db.get_status(self.sid), "COMPLETED")
        self.assertEqual(db.get_discrepancies(self.sid), self.result["discrepancies"])
        self.assertEqual(db.get_report_data(self.sid), self.result)
        with db.database() as conn:
            metrics = conn.execute(
                "SELECT ocr_ms,match_ms,total_ms FROM sessions"
            ).fetchone()
            self.assertEqual(dict(metrics), self.result["latency_ms"])
        db.add_review(self.sid, review)
        db.add_review(self.sid, dict(review, decision="APPROVE", note="ok"))
        history = db.get_review_history(self.sid)
        self.assertEqual([r["note"] for r in history], ["check", "ok"])
        self.assertEqual(db.get_report_data(self.sid)["reviews"], history)
        self.assertEqual(db.create_session(*self.keys), self.sid)

    def test_rollback_and_foreign_keys(self):
        db.update_status(self.sid, "PROCESSING")
        self.result["latency_ms"]["total_ms"] = -1
        with self.assertRaises(sqlite3.IntegrityError):
            db.save_result(self.result)
        self.assertIsNone(db.get_extraction(self.sid))
        self.assertEqual(db.get_discrepancies(self.sid), [])
        self.assertEqual(db.get_status(self.sid), "PROCESSING")
        with self.assertRaises(sqlite3.IntegrityError):
            with db.database() as conn:
                conn.execute("INSERT INTO discrepancies VALUES ('missing','{}')")

    def test_api_completion_and_restart(self):
        self.assertIs(api_db, db)
        path = db.ROOT / "sessions" / self.sid / "result.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(self.result))
        with api_db.database() as conn:
            conn.execute("UPDATE sessions SET status='OCR_RUNNING'")
            conn.execute("UPDATE sessions SET status='MATCHING_RUNNING'")
            conn.execute(
                "INSERT INTO extractions VALUES (?,?)",
                (self.sid, json.dumps(self.result["extraction"])),
            )
            conn.executemany(
                "INSERT INTO discrepancies VALUES (?,?)",
                [(self.sid, json.dumps(x)) for x in self.result["discrepancies"]],
            )
            conn.execute("UPDATE sessions SET status='COMPLETED'")
        path.unlink()
        db.init()
        self.assertEqual(db.get_report_data(self.sid), self.result)

    def test_upgrade_keeps_data_and_recovers_interrupted_work(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(db, "ROOT", Path(folder)),
        ):
            with db.database() as conn:
                conn.executescript("""
                    CREATE TABLE sessions(id TEXT PRIMARY KEY,status TEXT,error TEXT,error_code TEXT,
                        invoice_sha256 TEXT,contract_sha256 TEXT,pipeline_version TEXT,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE extractions(session_id TEXT PRIMARY KEY,body TEXT);
                    CREATE TABLE discrepancies(session_id TEXT,body TEXT);
                    CREATE TABLE reviews(session_id TEXT,decision TEXT,note TEXT,created_at TEXT);
                """)
                conn.execute(
                    "INSERT INTO sessions(id,status,invoice_sha256,contract_sha256,pipeline_version) VALUES (?,'OCR_RUNNING',?,?,?)",
                    (self.sid, *self.keys),
                )
                conn.execute(
                    "INSERT INTO extractions VALUES (?,?)",
                    (self.sid, json.dumps(self.result["extraction"])),
                )
            db.init()
            self.assertEqual(db.get_status(self.sid), "FAILED")
            self.assertEqual(db.get_extraction(self.sid), self.result["extraction"])
            self.assertNotEqual(db.create_session(*self.keys), self.sid)
