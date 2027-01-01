import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from .metrics import binary, latency
from .three_way import compare, inputs, records, summarize, target
from .wdc import classify, predict, product_text, register


class BenchmarkTests(unittest.TestCase):
    def test_confusion_denominators(self):
        m = binary(2, 1, 3, 4)
        self.assertEqual(m["precision"], 2 / 3)
        self.assertEqual(m["recall"], 2 / 5)
        self.assertEqual(m["f1"], 0.5)
        self.assertEqual(m["accuracy"], 0.6)
        self.assertEqual(m["false_match_rate"], 0.2)
        self.assertIsNone(binary(0, 0, 0, 1)["precision"])
        self.assertEqual(latency(list(range(1000, 21000, 1000))),
                         {"p50_us": 10, "p95_us": 19})

    def test_score_boundaries(self):
        self.assertEqual([classify(x) for x in [61, 62, 82, 82.01]],
                         ["reject", "review", "review", "accept"])

    def test_wdc_projection(self):
        row = dict(title_left="AX2", description_left="old", label=1, cluster_id_left=2)
        self.assertEqual(product_text(row, "left"), "AX2")
        row.update(title_left=" ", label=0, cluster_id_left=55)
        self.assertEqual(product_text(row, "left"), "old")
        with self.assertRaises(ValueError):
            product_text({}, "left")

    def test_unique_pair(self):
        seen = {}
        self.assertTrue(register(seen, (1, 2), 0))
        self.assertFalse(register(seen, (2, 1), 0))
        with self.assertRaises(ValueError):
            register(seen, (1, 2), 1)

    def test_predict_only_passes_text_and_placeholders(self):
        with patch("services.compliance.benchmark.wdc.score", return_value=82) as score:
            value, _ = predict("first", "second")
        self.assertEqual(value, 82)
        row, item = score.call_args.args
        self.assertEqual(row, {"description": "first", "sku": None})
        self.assertEqual((item.description, item.sku, item.qty, item.unit_price),
                         ("second", None, 1, 0))

    def test_incomplete_manifest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {"generated_cases": 1, "cases": []}
            (root / "ground_truth.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "manifest"):
                list(records(root))

    def test_hold_is_not_reject(self):
        issue = {("PRICE_VARIANCE", 1)}
        stats = summarize([(issue, issue, "REVIEW", "REJECT", 1000),
                           (set(), set(), "PASS", "PASS", 1000)])
        self.assertEqual(stats["decision_accuracy"], 0.5)
        self.assertEqual(stats["pass_vs_block_accuracy"], 1)
        self.assertEqual(stats["f1"], 1)

    def test_line_specific_discrepancy(self):
        self.assertEqual(compare({("PRICE_VARIANCE", 1)}, {("PRICE_VARIANCE", 2)}),
                         (0, 1, 1))

    def test_scope_and_decisions(self):
        self.assertEqual(target("unit_price_hike", 2, "HOLD_PRICE_VARIANCE"),
                         ({("PRICE_VARIANCE", 2)}, "REVIEW"))
        self.assertEqual(target("none", None, "APPROVED"), (set(), "PASS"))
        for kind in ("short_shipment_overbilled", "invoice_arithmetic_error",
                     "partial_delivery_properly_billed", "minor_freight_within_tolerance"):
            self.assertIsNone(target(kind, 1, "HOLD_VARIANCE"))

    def test_input_whitelist(self):
        line = dict(sku="A1", description="Item", qty=2, unit_price="2.00",
                    line_total="4.99", alt_description="secret")
        fields = dict(payment_terms="Net 30", tax_rate="0.08", lines=[line])
        doc, contract = inputs(dict(fields, po_number="PO"), fields)
        self.assertEqual(doc["line_items"][0]["line_total"], "4.99")
        self.assertEqual(contract.allowed_variance_pct, 0)
        self.assertNotIn("secret", str(doc) + str(contract))
        self.assertEqual(inputs(dict(fields, po_number="PO", scenario="x"),
                                dict(fields, strict_verdict="y")), (doc, contract))
