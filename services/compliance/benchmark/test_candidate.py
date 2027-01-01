import unittest
import json
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from contracts.models import Item, Contract
from services.compliance import engine
from services.compliance.matcher import Matcher, parse, features, NAMES, normalize, train


def item(text, sku=None):
    return Item(sku=sku, description=text, qty=1, unit_price=1)


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.matcher = Matcher([0.0] * len(NAMES), 10.0)

    def test_required_fields_precede_sku_and_fuzzy_scoring(self):
        from services.compliance.matcher import Catalog
        product = item("PUMA Runner XR42 Blue", "A")
        catalog = Catalog(self.matcher, [product])
        with patch("services.compliance.matcher.features", side_effect=AssertionError):
            for sku, text in [(None, product.description), ("A", "Unknown"), ("A", ""),
                              ("A", "PUMA Runner"), ("A", "Runner XR42 Blue"),
                              ("A", "PUMA Runner XR42"), ("A", "PUMA Runner Blue"),
                              ("A", "Nike Runner XR42 Blue"), ("A", "PUMA Runner XR99 Blue")]:
                row = dict(sku=sku, description=text)
                self.assertEqual(self.matcher.score(row, product), 0)
                self.assertEqual(catalog.best(row), (0, 0))
        self.assertEqual(self.matcher.score(dict(sku="A",description=product.description),product),100)
        self.assertEqual(self.matcher.score(dict(sku="a",description=product.description),product),0)
        self.assertEqual(catalog.best(dict(sku="A",description="PUMA Runner XR42 Yellow")),(82,0))

    def test_normalize_model_and_capacity(self):
        self.assertEqual(normalize("  ＡＢ‑123  16 GB "), "ab-123 16gb")
        self.assertIn("ab123", parse("AB-123").models)
        self.assertIn("ab123", parse("AB123").models)
        self.assertNotEqual(parse("16GB").capacity, parse("16TB").capacity)
        self.assertEqual(parse("SSD M.2").sizes, set())
        self.assertEqual(parse("shirt size 38").sizes, {"38"})

    def test_critical_guards(self):
        def match(a, b):
            return self.matcher.score(dict(sku=None, description=a), item(b))
        self.assertEqual(match("PUMA Runner XR42", "Lotto Runner XR42"), 0)
        self.assertEqual(match("Puma XR42", "Puma XR43"), 0)
        self.assertLessEqual(match("SSD 1TB", "SSD 2TB"), 82)
        self.assertLessEqual(match("Puma XR42 Red", "Puma XR42 Blue"), 82)
        self.assertLessEqual(match("Size 40 shoe", "Size 41 shoe"), 82)
        self.assertEqual(match(" ", "anything"), 0)
        self.assertEqual(match("!!!", "???"), 0)
        self.assertLessEqual(match("Phone 12", "Phone 12 Pro Max"), 82)

    def test_missing_sku_respects_v1(self):
        fixture = Path("contracts/v1/fixtures")
        doc = json.loads((fixture / "mock_ocr_output.json").read_bytes())
        spec = Contract.model_validate_json((fixture / "sow_37451664_contract.json").read_bytes())
        low = Matcher([0.] * len(NAMES), -10)
        for name in ("PUMA Runner XR42 Blue", "PUMA Runner XR42 Red", "Lotto Runner XR42 Blue"):
            doc["line_items"][0]["description"] = name
            expected = engine.reconcile(doc, spec)
            with patch.object(engine, "score", low.score):
                self.assertEqual(engine.reconcile(doc, spec), expected)

    def test_features_symmetric_and_bounded(self):
        a, b = parse("AB-123 500 GB"), parse("AB123 500GB portable")
        values = features(a, b)
        self.assertEqual(len(values), len(NAMES))
        self.assertEqual(values, features(b, a))
        self.assertTrue(all(0 <= x <= 1 for x in values))

    def test_artifact_roundtrip(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.json"
            self.matcher.save(path)
            loaded = Matcher.load(path)
            self.assertEqual(loaded, self.matcher)
            path.write_text('{"version":999}')
            with self.assertRaises(ValueError):
                Matcher.load(path)
        with self.assertRaises(ValueError):
            Matcher([float("nan")] * len(NAMES), 0)

    def test_fit_reproducible(self):
        data = [(features(parse("red apple"), parse("red apple")), 1),
                (features(parse("red apple"), parse("desk chair")), 0)] * 5
        trained = train(data)
        self.assertEqual(trained, train(data))
        self.assertGreater(trained.score({"sku":None, "description":"red apple"}, item("red apple")),
                           trained.score({"sku":None, "description":"red apple"}, item("desk chair")))

    def test_margin_and_catalog(self):
        from services.compliance.matcher import Catalog, guarded_score
        self.assertEqual(guarded_score(93, 91, 5), 82)
        self.assertEqual(guarded_score(93, 80, 5), 93)
        self.assertEqual(guarded_score(51, 50, 5), 51)
        items = [item("Puma XR42", "AX"), item("Lotto XR42", "BX")]
        catalog = Catalog(self.matcher, items)
        for sku in ("AX", None):
            row = {"sku": sku, "description": "Puma XR42"}
            self.assertEqual(catalog.rank(row), [(self.matcher.score(row, x), i)
                                                  for i, x in enumerate(items)])
        with self.assertRaises(ValueError):
            Catalog(self.matcher, [])

    def test_margin_does_not_promote_runner_up(self):
        from services.compliance.matcher import Catalog
        from .stress import run
        fixture = Path("contracts/v1/fixtures")
        doc = json.loads((fixture / "mock_ocr_output.json").read_bytes())
        doc["line_items"] = doc["line_items"][:1]
        spec = Contract.model_validate_json((fixture / "sow_37451664_contract.json").read_bytes())
        spec.line_items = [item("Runner"), item("PUMA Runner XR42 Blue")]
        catalog = Catalog(Matcher([0.] * len(NAMES), 4., gap=8), spec.line_items)
        self.assertEqual(catalog.best(doc["line_items"][0]), (82., 1))
        output = run(doc, spec, catalog)
        self.assertEqual(output["decision"], "REVIEW")
        self.assertEqual(output["discrepancies"][0]["expected"], "PUMA Runner XR42 Blue")
