import unittest

from ...selective import prepare
from ...nonlinear import sufficient, chosen, vector
from .fit import fold_masks, mine


class Tests(unittest.TestCase):
    def test_training_only_hard_negatives(self):
        import numpy as np
        y = np.array([0, 1, 0, 0])
        idx = mine(y, np.array([.03, .99, .85, .74]), fraction=.5)
        self.assertEqual(set(idx), {2, 3})

    def test_endpoint_disjoint_folds(self):
        pairs = [(a, b) for a in range(8) for b in range(a + 1, 8)]
        groups = {i: i // 2 for i in range(8)}
        seen = []
        for fit, score in fold_masks(pairs, groups):
            self.assertFalse({groups[i] for j in fit for i in pairs[j]} &
                             {groups[i] for j in score for i in pairs[j]})
            seen.extend(score)
        self.assertEqual(sorted(seen), list(range(len(pairs))))

    def test_missing_variant(self):
        for title, x, y in (("Drive AP100", "2TB", "1TB"),
                            ("Ink BK400", "Blue", "Red"),
                            ("Receipt roll", "58mm", "80mm"),
                            ("Laptop HX400", "Pro", "Max")):
            q = prepare(title)
            a, b = prepare(title + " " + x), prepare(title + " " + y)
            self.assertFalse(sufficient(q, a, [b]))
            self.assertTrue(sufficient(a, a, [b]))
            self.assertEqual(chosen([97, 91], q, [a, b], 0), (82., 0))

    def test_missing_identity_and_tie(self):
        q = prepare("500GB")
        self.assertFalse(sufficient(q, prepare("Drive 500GB"), []))
        self.assertFalse(sufficient(prepare(""), prepare("Kit"), []))
        a = prepare("AP400")
        self.assertEqual(chosen([99, 99], a, [a, a], 0), (82., 0))
        self.assertEqual(chosen([99, 95], a, [a, a], 5), (82., 0))
        self.assertEqual(chosen([55], a, [a], 0), (55, 0))

    def test_rephrasing_is_not_variant_evidence(self):
        q = prepare("Portable SSD T500")
        self.assertTrue(sufficient(q, prepare("Portable SSD T500"),
                                   [prepare("Portable SSD T500 retail package")]))
        self.assertFalse(sufficient(q, prepare("Portable SSD T500 2TB"),
                                    [prepare("Portable SSD T500 1TB")]))
        self.assertFalse(sufficient(prepare("Paper PL123"), prepare("Paper PL123 80ppm"),
                                    [prepare("Paper PL123 30ppm")]))

    def test_symmetric_features(self):
        a, b = prepare("Drive 2TB AP400"), prepare("AB-45 2 TB")
        self.assertEqual(vector(a, b), vector(b, a))
