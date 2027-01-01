import unittest
from contracts.models import Item
from services.compliance.selective import prepare, evidence, signals, Scorer, Catalog


class SelectiveTests(unittest.TestCase):
    def test_full_catalog_reordered_and_tied(self):
        from .confirmation import full_catalog
        items = [Item(description=x, qty=1, unit_price=0) for x in
                 ("AB123", "XY567", "XY567")]
        for model in (None, Scorer((0.,) * 24, 0.)):
            result = full_catalog(model, ["XY567", "AB123"], items, {0: {1, 2}, 1: {0}})
            self.assertEqual(result["pairwise"]["n"], 6)
            self.assertEqual(result["pairwise"]["tp"], 3)
            self.assertEqual(result["ranking"]["actions"], {"accept": 1, "review": 1})
            self.assertEqual(result["ranking"]["unique_top1"], .5)

    def test_units_and_identifiers(self):
        a = prepare("ACME DS-750A 1000VA 1080p 512 GB")
        b = prepare("Acme DS750A 512GB")
        self.assertTrue(evidence(a, b))
        self.assertFalse(evidence(a, prepare("LCD 1000VA 1080p 512GB")))
        self.assertEqual(signals(a, b), signals(b, a))
        self.assertFalse(evidence(prepare("X570-E"), prepare("X570-F")))
        self.assertFalse(evidence(prepare("RJ45 LAN"), prepare("RJ45 cable")))

    def test_suffix_and_cutoff(self):
        model = Scorer((0.,) * 24, 10., strong=.60, weak=.88)
        self.assertLessEqual(model.compare(prepare("USB AB23-E"), prepare("USB AB23-F")), 82)
        self.assertAlmostEqual(model.scale(.88, 100, False), 82)
        self.assertGreater(model.scale(.88, 100, True), 82)
        self.assertEqual(model.scale(.35, 100, True), 62)
        self.assertEqual(model.scale(.95, 82, True), 82)
        with self.assertRaises(ValueError):
            Scorer((0.,) * 24, 0., strong=.95, weak=.80)

    def test_selection_and_ambiguity(self):
        model = Scorer((0.,) * 24, 10.)
        doc = dict(sku=None, description="Puma XR42 Blue")
        items = [Item(description=doc["description"], qty=1, unit_price=1) for _ in range(2)]
        self.assertEqual(Catalog(model, items).best(doc), (82., 0))
        self.assertEqual(Catalog(model, items[:1]).best(doc), (100., 0))
        self.assertEqual(model.compare(prepare(""), prepare("???")), 0.)
        self.assertLessEqual(model.compare(prepare("SSD 1TB"), prepare("SSD 2TB")), 82.)
        self.assertLessEqual(model.compare(prepare("Puma XR42 Red"), prepare("Puma XR42 Blue")), 82.)
        self.assertEqual(model.compare(prepare("Puma XR42"), prepare("Lotto XR42")), 0.)

    def test_conflicting_sku_never_silently_passes(self):
        model = Scorer((0.,) * 24, 10.)
        items = [Item(description="Printer AB340", sku="A", qty=1, unit_price=1),
                 Item(description="Monitor FG750", sku="B", qty=1, unit_price=1)]
        catalogue = Catalog(model, items)
        self.assertEqual(catalogue.best(dict(sku="A", description="Printer AB340")), (100., 0))
        self.assertLessEqual(catalogue.best(dict(sku="A", description="Monitor FG750"))[0], 82.)
        self.assertLessEqual(catalogue.best(dict(sku="C", description="Monitor FG750"))[0], 82.)
        self.assertEqual(catalogue.best(dict(sku="A", description="Printer AB355"))[0], 82.)
