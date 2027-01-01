import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from contracts.models import Contract, Extraction

from .cases import compliance, robustness
from .freeze import entity_split, linked_clusters, verify, write_once
from .evaluate import discrepancy_counts, selection


class FreezeTests(unittest.TestCase):
    def test_duplicate_and_wrong_line(self):
        expected = [("PRICE_VARIANCE", "Critical", 2)]
        self.assertEqual(discrepancy_counts(expected, expected * 2), (1, 1, 0))
        self.assertEqual(discrepancy_counts(expected, [("PRICE_VARIANCE", "Info", 2)]), (0, 1, 1))
        self.assertEqual(discrepancy_counts(expected, [("PRICE_VARIANCE", "Critical", 1)]), (0, 1, 1))

    def test_select_only_unique_accepted_match(self):
        self.assertEqual(selection([80, 99]), 1)
        for scores in ([82], [100, 100], [61]):
            self.assertIsNone(selection(scores))

    def test_title_links_are_transitive(self):
        titles = {1: "AX", 2: "  ax", 3: "BX", 4: "ＢＸ", 5: "C"}
        clusters = {1: 10, 2: 20, 3: 20, 4: 30, 5: 40}
        linked = linked_clusters(titles, titles, clusters)
        self.assertEqual(linked, {10: 10, 20: 10, 30: 10, 40: 40})

    def test_assignment_by_both_endpoints(self):
        pairs = {(1, 2), (2, 3), (3, 4), (5, 6)}
        clusters = {1: 99, 2: 99, 3: 50, 4: 50, 5: 99, 6: 99}
        result = entity_split(pairs, clusters, lambda c: c == 50)
        self.assertEqual(result, dict(train={(1, 2), (5, 6)}, valid={(3, 4)},
                                      boundary={(2, 3)}))

    def test_lock_cannot_be_replaced_silently(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "manifest.json"
            write_once(path, {"hash": "x"})
            verify(path, {"hash": "x"})
            with self.assertRaises(FileExistsError):
                write_once(path, {"hash": "y"})
            with self.assertRaises(ValueError):
                verify(path, {"hash": "y"})

    def test_v1_and_disjoint_sets(self):
        pools = []
        for cases in (compliance(), robustness()):
            seen = set()
            for case in cases:
                contract = Contract.model_validate(case.contract)
                doc = Extraction.model_validate(case.doc)
                self.assertFalse({"label", "decision", "scenario", "expected"} & case.doc.keys())
                self.assertEqual(doc.schema_version, "1.0")
                seen.update(item.sku for item in contract.line_items)
            pools.append(seen)
        self.assertTrue(pools[0].isdisjoint(pools[1]))

    def test_paired_robustness(self):
        first = {}
        for case in robustness():
            if first and case.key != next(iter(first.values())).key:
                break
            first[case.scenario] = case
        clean = first["clean"]
        sku = clean.doc["line_items"][0]["sku"]
        known = {i["sku"] for i in clean.contract["line_items"]}
        self.assertIsNone(first["missing_sku"].doc["line_items"][0]["sku"])
        self.assertNotIn(first["wrong_unknown"].doc["line_items"][0]["sku"], known)
        self.assertIn(first["wrong_collision"].doc["line_items"][0]["sku"], known - {sku})
        for mode in ("ocr", "abbreviation", "missing_attributes"):
            row = first[mode].doc
            self.assertNotEqual(row["line_items"][0]["description"],
                                clean.doc["line_items"][0]["description"])
            self.assertEqual(first[mode].target, clean.target)
            self.assertEqual(first[mode].contract, clean.contract)
            self.assertIsNone(row["line_items"][0]["sku"])
        self.assertEqual(list(compliance()), list(compliance()))
