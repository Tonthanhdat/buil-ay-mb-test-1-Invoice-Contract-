import unittest

from contracts.models import Contract, Item
from services.compliance.engine import reconcile

from .ranking import choose, neighborhoods, query_result, summarize
from .splits import manifest, partition, reserved, title_key


class SplitTests(unittest.TestCase):
    def test_no_test_or_validation_leakage(self):
        dev = next(i for i in range(100) if not reserved(i))
        held = next(i for i in range(100) if reserved(i))
        clusters = {i: dev for i in range(1, 14)}
        clusters.update({i: held for i in (7, 8, 9, 10)})
        titles = {i: str(i) for i in clusters}
        titles.update({5: " １ ", 6: "2", 9: "1", 11: "8"})
        pairs = {"gs": {(1, 2)}, "valid": {(2, 1), (3, 4), (10, 9)},
                 "train": {(4, 3), (5, 6), (7, 8), (8, 12), (11, 12), (12, 13)}}
        splits, removed = partition(pairs, titles, clusters)
        self.assertEqual(splits["gs"], {(1, 2)})
        self.assertEqual(splits["holdout"], {(7, 8)})
        self.assertEqual(splits["valid"], {(3, 4)})
        self.assertEqual(splits["train"], {(12, 13)})
        self.assertEqual(sum(removed.values()), 4)
        self.assertEqual(title_key("  Ｔest   Ä "), "test ä")
        checks, files = manifest(splits)
        self.assertEqual(set(files), {"train", "valid"})
        self.assertEqual(files["train"], b"12,13\n")
        self.assertEqual(checks["holdout"]["n"], 1)


class RankingTests(unittest.TestCase):
    def test_bidirectional_candidates(self):
        self.assertEqual(neighborhoods({(1, 2), (2, 3), (2, 1)}),
                         {1: [2], 2: [1, 3], 3: [2]})

    def test_multiple_answers_and_ties(self):
        result = query_result([(90, 1), (90, 2), (85, 3)], {2, 3})
        self.assertEqual(result["action"], "review")
        self.assertFalse(result["top1"])
        self.assertEqual(result["reciprocal_rank"], 0.5)
        self.assertTrue(query_result([(96, 3), (91, 2)], {2, 3})["correct_accept"])

    def test_no_answer_and_incorrect_selection(self):
        result = query_result([(90, 1), (51, 2)], set())
        self.assertTrue(result["false_accept"])
        self.assertIsNone(result["reciprocal_rank"])
        wrong = query_result([(90, 1), (80, 2)], {2})
        self.assertTrue(wrong["false_accept"])
        self.assertFalse(wrong["correct_accept"])
        stats = summarize([dict(x, elapsed=1000) for x in (result, wrong)])
        self.assertEqual(stats["no_match_false_accept_rate"], 1)
        self.assertEqual(stats["wrong_selection"], 1)
        self.assertEqual(stats["accepted_precision"], 0)
        self.assertEqual(stats["mrr"], 0.5)

    def test_boundaries(self):
        for scores, expected in [([61, 61], "reject"), ([62, 60], "review"),
                                 ([82, 70], "review"), ([83, 83], "review"),
                                 ([83, 82], "accept")]:
            self.assertEqual(choose([(v, i) for i, v in enumerate(scores)]), expected)

    def test_reconcile_parity(self):
        from .ranking import rank
        for query, names in [("AX1", ["AX1", "AX1"]), ("AX1", ["AX2", "AX3"]),
                             ("AX1", ["AX1", "AX2"]), ("Puma red", ["Puma blue", "Nike"])]:
            items = [Item(description=x, qty=1, unit_price=1) for x in names]
            contract = Contract(schema_version="1.0", contract_id="test", currency="USD",
                                net_terms="30", default_tax_rate=0,
                                allowed_variance_pct=0, line_items=items)
            row = dict(description=query, sku=None, qty="1", unit_price="1",
                       line_total="1", gross_total="1", evidence=None)
            doc = dict(header={k: dict(value=v, evidence=None) for k, v in
                               (("currency", "USD"), ("net_terms", "30"), ("tax_rate", "0"))},
                       line_items=[row])
            action = choose(rank(query, list(enumerate(items))))
            self.assertEqual(reconcile(doc, contract)["decision"],
                             {"accept": "PASS", "reject": "REJECT", "review": "REVIEW"}[action])
