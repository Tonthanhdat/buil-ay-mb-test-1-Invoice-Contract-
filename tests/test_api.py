import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from apps.api.main import app


class Sessions(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in ("apps.api.main", "db.db"):
            self.enterContext(patch(module + ".ROOT", root))
        self.token = "r" * 40
        self.tokens = {
            self.token: {"actor_id": "alice", "role": "reviewer"},
            "v" * 40: {"actor_id": "bob", "role": "viewer"},
            "o" * 40: {"actor_id": "carol", "role": "operator"},
        }
        self.enterContext(
            patch.dict(os.environ, INVOICE_TOKENS=json.dumps(self.tokens))
        )
        self.client = self.enterContext(TestClient(app))
        self.client.headers["Authorization"] = "Bearer " + self.token
        self.files = {
            name: Path(filename).read_bytes()
            for name, filename in [
                ("invoice", "samples/invoice.pdf"),
                ("contract", "contracts/v1/fixtures/sow_37451664_contract.json"),
            ]
        }

    def upload(self):
        raw = self.files["invoice"]
        mime = "image/png" if raw.startswith(b"\x89PNG") else "application/pdf"
        if raw.startswith(b"\xff\xd8"):
            mime = "image/jpeg"
        return self.client.post(
            "/sessions",
            files={
                "invoice": ("invoice", raw, mime),
                "contract": (
                    "contract.json",
                    self.files["contract"],
                    "application/json",
                ),
            },
        )

    def submit(self):
        response = self.upload()
        self.assertIn(response.status_code, [200, 202], response.text[:200])
        self.url = "/sessions/" + response.json()["session_id"]
        for _ in range(200):
            result = self.client.get(self.url).json()
            if result["status"] in ("FAILED", "COMPLETED"):
                return result
            time.sleep(0.05)
        self.fail("timeout")

    def test_demo(self):
        result = self.submit()
        self.assertEqual(self.client.get(self.url).status_code, 200)
        for key in ("ocr_ms", "match_ms", "total_ms"):
            self.assertGreaterEqual(result["latency_ms"][key], 0)
        self.files["contract"] = json.dumps(
            json.loads(self.files["contract"]), sort_keys=True, indent=4
        ).encode()
        self.assertEqual(self.submit()["session_id"], result["session_id"])
        self.assertEqual(result["decision"], "REJECT")
        self.assertEqual(
            result["extraction"]["line_items"][0]["evidence"]["source"], "text_layer"
        )
        rounding, issue = result["discrepancies"]
        self.assertEqual((rounding["severity"], rounding["actual"]), ("Info", "19.99"))
        self.assertEqual(issue["code"], "PRICE_VARIANCE")
        self.assertEqual(issue["evidence"]["page_number"], 2)
        self.assertTrue(all(0 <= v <= 1 for v in issue["evidence"]["bbox"]))
        self.assertEqual(self.client.get(self.url + "/pages/2").status_code, 200)
        with patch("apps.api.main.subprocess.run") as inspect:
            hit = self.upload()
            inspect.assert_not_called()
        self.assertEqual(hit.status_code, 200)
        self.assertEqual(hit.json()["snapshot_hash"], result["snapshot_hash"])
        review = {
            "schema_version": "1.0",
            "decision": "REVIEW",
            "actor_id": "alice",
            "reason": "Verify price",
            "snapshot_hash": result["snapshot_hash"],
        }
        endpoint = self.url + "/decision"
        self.assertEqual(
            self.client.post(endpoint, json={**review, "actor_id": "bob"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                endpoint, json=review, headers={"Authorization": "Bearer " + "o" * 40}
            ).status_code,
            403,
        )
        updated = self.client.post(endpoint, json=review).raise_for_status().json()
        self.assertEqual(self.client.post(endpoint, json=review).status_code, 409)
        self.assertEqual(updated["version"], 2)
        self.assertNotEqual(updated["snapshot_hash"], result["snapshot_hash"])
        before = self.client.get(
            self.url + "/report?snapshot_hash=" + result["snapshot_hash"]
        )
        self.assertEqual(before.json()["reviews"], [])
        report_url = self.url + "/report?snapshot_hash=" + updated["snapshot_hash"]
        markdown = self.client.get(report_url + "&format=md").text
        self.assertIn(updated["audit_id"], markdown)
        for value in ("REVIEW", result["session_id"], issue["evidence"]["raw_text"]):
            self.assertIn(value, markdown)
        fixture = json.loads(
            Path("contracts/v1/fixtures/mock_session_completed.json").read_bytes()
        )
        for key in (
            "schema_version",
            "contract_id",
            "contract_sha256",
            "invoice_sha256",
            "pipeline_version",
        ):
            self.assertEqual(result[key], fixture[key])
        report = self.client.get(report_url).json()
        self.assertEqual(report["decision"], "REJECT")
        self.assertIn(report["recommendation"], markdown)
        self.assertIn(report["discrepancies"][0]["recommendation"], markdown)
        for row in result["extraction"]["line_items"]:
            self.assertIn(row["description"], markdown)

    def test_export_audit(self):
        from db.db import database

        result = self.submit()
        digest = result["snapshot_hash"]
        url = self.url + "/report?snapshot_hash=" + digest
        self.client.headers["Authorization"] = "Bearer " + "v" * 40
        self.assertEqual(self.client.get(url + "&actor_id=alice").status_code, 403)
        response = self.client.get(url + "&actor_id=bob").raise_for_status().json()
        self.assertEqual(response["actor_id"], "bob")
        self.assertEqual(response["export"]["snapshot_hash"], digest)
        markdown = self.client.get(url + "&format=md").raise_for_status().text
        self.assertIn("bob", markdown)
        self.assertIn(digest, markdown)
        with database() as db:
            exports = db.execute("SELECT * FROM report_audit ORDER BY rowid").fetchall()
        self.assertEqual([e["format"] for e in exports], ["json", "md"])
        self.assertEqual(dict(exports[0]), response["export"])
        self.assertIn(exports[1]["export_id"], markdown)
        self.assertEqual(self.client.get(self.url).json()["snapshot_hash"], digest)

    def test_before_decision_parsing(self):
        url = "/sessions/unknown/decision"
        for token, code in [("", 401), ("o" * 40, 403), (self.token, 415)]:
            res = self.client.post(
                url, content=b"bad", headers={"Authorization": "Bearer " + token}
            )
            self.assertEqual(res.status_code, code)
        self.assertEqual(
            self.client.post(url, json={"reason": "x" * 17000}).status_code, 413
        )
        self.assertEqual(self.client.post(url, json={}).status_code, 422)

    def test_legacy_snapshot_and_consumed_grant(self):
        from db.db import database

        result = self.submit()
        sid = result["session_id"]
        with database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM ocr_grants").fetchone()[0], 0
            )
            db.execute("DELETE FROM snapshots WHERE session_id=?", (sid,))
            db.execute(
                "INSERT INTO reviews(session_id,decision,note) VALUES(?,?,?)",
                (sid, "REVIEW", "Existing note"),
            )
        from apps.api.main import migrate_snapshots

        migrate_snapshots()
        migrate_snapshots()
        restored = self.client.get(self.url).raise_for_status().json()
        self.assertEqual(restored["version"], 1)
        self.assertEqual(restored["reviews"][0]["reason"], "Existing note")
        self.assertEqual(restored["reviews"][0]["actor_id"], "legacy")

    def test_sample_and_actor(self):
        self.assertEqual(self.client.get("/me").json(), self.tokens[self.token])
        for filename in ["contract.json", "invoice.pdf"]:
            self.client.get("/samples/" + filename).raise_for_status()
        with patch.dict(os.environ, INVOICE_TOKENS="{}"):
            self.assertEqual(self.client.get("/me").status_code, 401)

    def test_password_session(self):
        from apps.api.access import COOKIE, create_account
        from db.db import database

        del self.client.headers["Authorization"]
        login = {"username": "test.person", "password": "local-test-password"}
        self.assertEqual(self.client.post("/auth/login", json=login).status_code, 503)
        create_account(login["username"], "operator", login["password"])
        wrong = self.client.post("/auth/login", json={**login, "password": "wrong"})
        self.assertEqual(wrong.status_code, 401)
        response = self.client.post("/auth/login", json=login).raise_for_status()
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        self.assertEqual(
            response.json(), {"actor_id": "test.person", "role": "operator"}
        )
        self.assertEqual(self.client.get("/me").json(), response.json())
        self.assertEqual(self.submit()["status"], "COMPLETED")
        self.assertEqual(
            self.client.post(self.url + "/decision", json={}).status_code, 403
        )
        cookie = self.client.cookies[COOKIE]
        self.client.post("/auth/logout").raise_for_status()
        self.assertEqual(
            self.client.get(
                "/me", headers={"Cookie": COOKIE + "=" + cookie}
            ).status_code,
            401,
        )
        self.client.post("/auth/login", json=login).raise_for_status()
        with database() as db:
            db.execute("UPDATE logins SET expires=0")
        self.assertEqual(self.client.get("/me").status_code, 401)

    def test_vat_table_with_wrapped_description(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=700, height=640)
            for y, cells in [
                (
                    70,
                    [
                        "No.",
                        "Description",
                        "Qty",
                        "UM",
                        "Net price",
                        "Net worth",
                        "VAT [%]",
                        "Gross",
                    ],
                ),
                (
                    100,
                    [
                        "1.",
                        "PUMA Runner",
                        "2,00",
                        "each",
                        "19,99",
                        "39,98",
                        "10%",
                        "43,98",
                    ],
                ),
                (115, ["", "XR42 Blue"]),
                (
                    140,
                    [
                        "2.",
                        "Lotto Classic Red",
                        "1,00",
                        "each",
                        "30,00",
                        "30,00",
                        "10%",
                        "33,00",
                    ],
                ),
                (170, ["SUMMARY"]),
                (190, ["Total", "69,98", "7,00", "76,98"]),
            ]:
                for x, value in zip((20, 80, 260, 310, 375, 450, 525, 600), cells):
                    if value:
                        page.insert_text((x, y), value, fontsize=10)
            self.files["invoice"] = doc.tobytes()
        result = self.submit()
        doc = result["extraction"]
        first, second = doc["line_items"]
        self.assertEqual(first["description"], "PUMA Runner XR42 Blue")
        self.assertEqual(
            (first["qty"], first["unit_price"], first["line_total"]),
            ("2.00", "19.99", "39.98"),
        )
        self.assertEqual(second["line_total"], "30.00")
        self.assertEqual(doc["header"]["tax_rate"]["value"], "0.1")
        self.assertIn("XR42 Blue", first["evidence"]["raw_text"])
        self.assertGreater(first["evidence"]["bbox"][3], 115 / 640)
        self.assertEqual(doc["uncertain"], [])

        self.assertEqual(result["price_basis"], "gross")
        self.assertEqual(
            [
                x["actual"]
                for x in result["discrepancies"]
                if x["code"] == "PRICE_VARIANCE"
            ],
            ["21.99", "33"],
        )
        self.assertEqual(first["gross_total"], "43.98")
        self.assertEqual(first["gross_unit_price"], "21.99")
        self.assertEqual(first["vat_rate"], "0.1")
        contract = json.loads(self.files["contract"])
        for item, amount in zip(contract["line_items"], ("21.99", "33.00")):
            del item["qty"]
            item.update(max_quantity=None, unit_price=amount)
        self.files["contract"] = json.dumps(contract).encode()
        gross = self.submit()
        self.assertEqual(gross["price_basis"], "gross")
        self.assertFalse(
            any(d["code"] == "PRICE_VARIANCE" for d in gross["discrepancies"])
        )
        contract["price_basis"] = "net"
        self.files["contract"] = json.dumps(contract).encode()
        legacy = self.submit()
        self.assertEqual(legacy["session_id"], gross["session_id"])
        self.assertEqual(legacy["price_basis"], "gross")

    def test_sow_import(self):
        from apps.api.main import parse_contract
        from services.compliance.engine import reconcile

        data = json.loads(self.files["contract"])
        del data["schema_version"]
        for row in data["line_items"]:
            del row["qty"]
            row["max_quantity"] = None
        self.files["contract"] = json.dumps(data).encode()
        session = self.submit()
        self.assertEqual(session["status"], "COMPLETED")
        self.assertEqual(
            [i["severity"] for i in session["discrepancies"]], ["Info", "Critical"]
        )
        doc = session["extraction"]
        doc["line_items"] = [doc["line_items"][0]] * 2
        for cap, decision in [(None, "PASS"), (5, "PASS"), (4, "PASS"), (3, "REJECT")]:
            data["line_items"][0]["max_quantity"] = cap
            contract = parse_contract(json.dumps(data))
            self.assertEqual(reconcile(doc, contract)["decision"], decision)
        for field in ("qty", "max_quantity"):
            data["line_items"][0] = {
                "description": "private",
                "unit_price": 1,
                field: -1,
            }
            self.files["contract"] = json.dumps(data).encode()
            error = self.upload()
            self.assertEqual(error.status_code, 422)
            self.assertIn(field, error.json()["message"])
            self.assertNotIn("private", error.text)

    def test_guards(self):
        self.assertEqual(
            self.client.get("/me", headers={"Authorization": ""}).status_code, 401
        )
        self.client.headers["Authorization"] = "Bearer " + "v" * 40
        self.assertEqual(self.upload().status_code, 403)
        self.client.headers["Authorization"] = "Bearer " + self.token
        self.assertEqual(
            self.client.post("/sessions", files=self.files).status_code, 415
        )
        with pymupdf.open() as pdf:
            for _ in range(31):
                pdf.new_page()
            self.files["invoice"] = pdf.tobytes()
        self.assertEqual(self.upload().status_code, 422)
        self.files["invoice"] = b"%PDF-bad"
        self.assertEqual(self.upload().status_code, 422)
        self.files["contract"] = b"{}"
        self.assertEqual(self.upload().json()["error_code"], "ERR_CONTRACT_INVALID")

    def test_ocr_timeout(self):
        with patch("apps.api.worker.extract", side_effect=TimeoutError) as worker:
            with self.assertLogs(level="ERROR"):
                failed = self.submit()
        self.assertEqual(failed["error_code"], "ERR_OCR_TIMEOUT")
        self.assertEqual(worker.call_count, 3)
        self.assertEqual(
            self.client.get(self.url + "/report?snapshot_hash=" + "0" * 64).status_code,
            500,
        )
        retried = self.client.post(self.url + "/retry")
        self.assertEqual(retried.status_code, 202)
        self.assertNotEqual(retried.json()["session_id"], failed["session_id"])
        self.assertEqual(self.submit()["status"], "COMPLETED")

    def test_saved_before_matching(self):
        from apps.api.main import folder
        from db.db import database

        with patch(
            "apps.api.worker.reconcile", side_effect=RuntimeError("match failed")
        ):
            with self.assertLogs(level="ERROR"):
                result = self.submit()
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["error_code"], "ERR_MATCHING")
        sid = result["session_id"]
        with database() as db:
            dead = db.execute(
                "SELECT * FROM stage_attempts WHERE dead_letter=1"
            ).fetchone()
            self.assertEqual(dead["attempt"], 3)
        doc = json.loads((folder(sid) / "extraction.json").read_bytes())
        with database() as db:
            row = db.execute(
                "SELECT body FROM extractions WHERE session_id=?", (sid,)
            ).fetchone()
        self.assertEqual(json.loads(row["body"]), doc)
        self.assertTrue(doc["line_items"])

    def test_poll_and_resubmit_during_ocr(self):
        from apps.api.worker import extract

        started, resume = Event(), Event()

        def paused(*args):
            started.set()
            if not resume.wait(5):
                raise TimeoutError()
            return extract(*args)

        with patch("apps.api.worker.extract", side_effect=paused) as worker:
            try:
                first = self.upload().json()
                self.assertTrue(started.wait(3))
                url = "/sessions/" + first["session_id"]
                self.assertEqual(self.client.get(url).json()["status"], "OCR_RUNNING")
                second = self.upload().json()
                self.assertEqual(second["session_id"], first["session_id"])
                self.assertEqual(second["status"], "OCR_RUNNING")
                self.assertEqual(
                    self.client.get(
                        url + "/report?snapshot_hash=" + "0" * 64
                    ).status_code,
                    409,
                )
            finally:
                resume.set()
            self.assertEqual(self.submit()["status"], "COMPLETED")
            worker.assert_called_once()

    @unittest.skipUnless(
        Path("data/tessdata/eng.traineddata").exists(), "install OCR model"
    )
    def test_image(self):
        with pymupdf.open(stream=self.files["invoice"]) as pdf:
            self.files["invoice"] = pdf[0].get_pixmap(dpi=180).tobytes()
        result = self.submit()
        self.assertEqual(result["extraction"]["line_items"][0]["unit_price"], "19.9880")
