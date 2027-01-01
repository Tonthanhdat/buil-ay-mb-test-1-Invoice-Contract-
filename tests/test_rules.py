import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from decimal import Decimal
from pathlib import Path

from contracts.models import Contract
from services.compliance.engine import reconcile

FIX = Path("contracts/v1/fixtures")


class Rules(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads((FIX / "mock_ocr_output.json").read_bytes())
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

    def test_sku_cannot_override_brand_or_model(self):
        self.row["sku"] = self.spec.line_items[0].sku = "A-01"
        for name in ("Nike Runner XR42 Blue", "PUMA Runner XR99 Blue"):
            with self.subTest(name=name):
                self.row["description"] = name
                # Even an identical description elsewhere cannot override the SKU.
                self.spec.line_items[1].description = name
                result = reconcile(self.doc, self.spec)
                self.assertEqual(result["decision"], "REJECT")
                (issue,) = result["discrepancies"]
                self.assertEqual(issue["code"], "OUT_OF_CONTRACT")
                self.assertEqual(issue["evidence"], self.row["evidence"])

    def test_color_changes_require_review(self):
        for sku in (None, "A-01"):
            self.row["sku"] = self.spec.line_items[0].sku = sku
            for description in (
                "PUMA Runner XR42 Yellow",
                "PUMA Runner XR42 Orange",
            ):
                with self.subTest(sku=sku, desc=description):
                    self.row["description"] = description
                    result = reconcile(self.doc, self.spec)
                    self.assertEqual(result["decision"], "REVIEW")
                    (issue,) = result["discrepancies"]
                    self.assertEqual(
                        (issue["code"], issue["severity"]),
                        ("LINE_MATCH_REVIEW", "Warning"),
                    )

    def test_missing_information_stops_before_scoring_and_arithmetic(self):
        self.spec.line_items = self.spec.line_items[:1]
        self.spec.line_items[0].sku = "A"
        self.row.update(sku="A", line_total="999")
        with patch("services.compliance.engine.score", side_effect=AssertionError):
            for key, value, field in [
                ("description", "PUMA Runner XR42", "color"),
                ("description", "PUMA Runner Blue", "model"),
                ("description", "Runner XR42 Blue", "brand"),
                ("description", "PUMA XR42 Blue", "description"),
                ("description", "", "description"),
                ("sku", None, "sku"),
                ("qty", "", "qty"),
                ("unit_price", "", "unit_price"),
                ("line_total", "", "line_total"),
            ]:
                with self.subTest(field=field), patch.dict(self.row, {key: value}):
                    result = reconcile(self.doc, self.spec)
                    self.assertEqual(result["decision"], "REJECT")
                    (issue,) = result["discrepancies"]
                    self.assertEqual(
                        (issue["code"], issue["severity"], issue["expected"]),
                        ("MISSING_ITEM_INFO", "Critical", field),
                    )
                    self.assertEqual(issue["evidence"], self.row["evidence"])

    def test_optional_sku_does_not_override_missing_detail(self):
        self.row.update(description="PUMA Runner")
        self.assertEqual(reconcile(self.doc, self.spec)["decision"], "REJECT")

    def test_normalized_model_and_size(self):
        self.spec.line_items[0].description = "PUMA Runner XR42 Blue Size 40"
        for size, expected in [
            ("size40", "PASS"),
            ("Size 41", "REVIEW"),
            ("XXL", "REVIEW"),
            ("", "REJECT"),
        ]:
            with self.subTest(size=size):
                self.row["description"] = "PUMA Runner XR-42 Blue " + size
                self.assertEqual(reconcile(self.doc, self.spec)["decision"], expected)

    def test_duplicate_quantity_across_pages(self):
        second = deepcopy(self.row)
        second["evidence"]["page_number"] = 2
        self.doc["line_items"].append(second)
        result = reconcile(self.doc, self.spec)
        self.assertEqual(result["decision"], "REJECT")
        (issue,) = result["discrepancies"]
        self.assertEqual(issue["code"], "QUANTITY_MISMATCH")
        self.assertEqual((issue["expected"], issue["actual"]), ("2", "4"))
        self.assertEqual((issue["line"], issue["evidence"]["page_number"]), (2, 2))

    def test_split_quantities_keep_individual_price_checks(self):
        self.row.update(qty="1", line_total="19.99")
        second = deepcopy(self.row)
        self.doc["line_items"].append(second)
        self.assertEqual(reconcile(self.doc, self.spec)["decision"], "PASS")
        second.update(unit_price="24.00", line_total="24.00")
        (issue,) = reconcile(self.doc, self.spec)["discrepancies"]
        self.assertEqual((issue["code"], issue["line"]), ("PRICE_VARIANCE", 2))

    def test_same_description_different_skus(self):
        self.row["sku"] = self.spec.line_items[0].sku = "A"
        self.spec.line_items[1] = self.spec.line_items[0].model_copy(
            update={"sku": "B"}
        )
        self.doc["line_items"].append(dict(self.row, sku="B"))
        self.assertEqual(reconcile(self.doc, self.spec)["decision"], "PASS")

    def test_non_positive_quantity_cannot_cancel_excess(self):
        self.row.update(qty="3", line_total="59.96")
        self.doc["line_items"].append(dict(self.row, qty="-1", line_total="-19.99"))
        self.assertEqual(reconcile(self.doc, self.spec)["decision"], "REJECT")
