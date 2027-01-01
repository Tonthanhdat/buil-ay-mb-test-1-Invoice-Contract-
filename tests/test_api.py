import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from apps.api.main import app


class Sessions(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in ("apps.api.main", "db.db"):
            self.enterContext(patch(module + ".ROOT", root))
        self.client = self.enterContext(TestClient(app))
        self.files = {
            name: Path(filename).read_bytes()
            for name, filename in [
                ("invoice", "samples/invoice.pdf"),
                ("contract", "contracts/v1/fixtures/sow_37451664_contract.json"),
            ]
        }

    def submit(self):
        response = self.client.post("/sessions", files=self.files)
        self.assertEqual(response.status_code, 202)
        self.url = "/sessions/" + response.json()["session_id"]
        for _ in range(200):
            result = self.client.get(self.url).json()
            if result["status"] in ("FAILED", "COMPLETED"):
                return result
            time.sleep(0.05)
        self.fail("timeout")

    def test_demo(self):
        result = self.submit()
        self.assertEqual(result["decision"], "REJECT")
        self.assertEqual(
            result["extraction"]["line_items"][0]["evidence"]["source"], "text_layer"
        )
        (issue,) = result["discrepancies"]
        self.assertEqual(issue["code"], "PRICE_VARIANCE")
        self.assertEqual(issue["evidence"]["page_number"], 2)
        self.assertTrue(all(0 <= v <= 1 for v in issue["evidence"]["bbox"]))
        self.assertEqual(self.client.get(self.url + "/pages/2").status_code, 200)
        self.client.post(
            self.url + "/decision", json={"schema_version": "1.0", "decision": "REVIEW"}
        ).raise_for_status()
        self.assertEqual(self.submit()["reviews"][0]["decision"], "REVIEW")
        self.assertIn("REVIEW", self.client.get(self.url + "/report?format=md").text)
        self.assertEqual(
            self.client.get(self.url + "/report").json()["decision"], "REJECT"
        )

    def test_failed(self):
        self.files["invoice"] = b"%PDF-bad"
        with self.assertLogs(level="ERROR"):
            self.assertEqual(self.submit()["status"], "FAILED")
        self.assertEqual(
            self.client.get(self.url).json()["error_code"], "ERR_PDF_CORRUPT"
        )
        self.assertEqual(self.client.get(self.url + "/report").status_code, 500)
        self.files["contract"] = b"{}"
        self.assertEqual(
            self.client.post("/sessions", files=self.files).status_code, 422
        )

    @unittest.skipUnless(
        Path("data/tessdata/eng.traineddata").exists(), "install OCR model"
    )
    def test_image(self):
        with pymupdf.open(stream=self.files["invoice"]) as pdf:
            self.files["invoice"] = pdf[0].get_pixmap(dpi=180).tobytes()
        result = self.submit()
        self.assertEqual(result["extraction"]["line_items"][0]["unit_price"], "19.9880")
