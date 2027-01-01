import json
import unittest
from decimal import Decimal
from pathlib import Path

from contracts.models import Contract
from services.compliance.engine import reconcile

FIX = Path("contracts/v1/fixtures")


class Rules(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((FIX / "mock_ocr_output.json").read_text())
        self.spec = Contract.model_validate_json(
            (FIX / "sow_37451664_contract.json").read_bytes()
        )
        self.doc["line_items"] = self.doc["line_items"][:1]
        self.row = self.doc["line_items"][0]

    def test_brand_block(self):
        self.row.update(
            description="Lotto Runner XR42 Blue", unit_price="99", line_total="198"
        )
        result = reconcile(self.doc, self.spec)
        self.assertEqual(
            [i["code"] for i in result["discrepancies"]], ["OUT_OF_CONTRACT"]
        )

    def test_color(self):
        self.row["description"] = "PUMA Runner XR42 Red"
        result = reconcile(self.doc, self.spec)
        self.assertEqual(result["decision"], "REVIEW")
        self.assertEqual(result["discrepancies"][0]["code"], "LINE_MATCH_REVIEW")

    def test_inclusive_variance(self):
        self.spec.line_items[0].unit_price = Decimal(20)
        for price, total in (("20.40", "40.80"), ("19.60", "39.20")):
            self.row.update(unit_price=price, line_total=total)
            result = reconcile(self.doc, self.spec)
            self.assertEqual(result["decision"], "PASS")
            self.assertEqual(result["discrepancies"][0]["severity"], "Info")
