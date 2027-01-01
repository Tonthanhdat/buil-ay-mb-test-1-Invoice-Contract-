"""Offline nonlinear candidate. Load tree dependencies only for batched inference."""

import math
import re
from dataclasses import dataclass

from rapidfuzz.fuzz import ratio

from . import selective
from .matcher import conflict


def vector(a, b):
    """Only symmetric comparisons. No IDs, labels, prices or source-specific columns."""
    left, right = a.identifiers, b.identifiers
    shared = left & right
    return (*selective.signals(a, b),
            float(bool(shared)), min(max(map(len, shared), default=0) / 10, 1.),
            float(conflict(left, right)), float(bool(left) != bool(right)),
            float(selective.variant_conflict(a, b)),
            float(bool(a.numbers - b.numbers) and bool(b.numbers - a.numbers)),
            float(a.tokens <= b.tokens or b.tokens <= a.tokens),
            ratio(sorted(a.tokens), sorted(b.tokens)) / 100,
            ratio(a.name.replace("-", ""), b.name.replace("-", "")) / 100,
            min(len(a.name), len(b.name)) / max(1, len(a.name), len(b.name)))


_MEASUREMENT = re.compile(r"\d+(?:\.\d+)?([a-z]{0,6})$")


def identity(product):
    words = product.tokens - product.units - product.colors - product.sizes - product.variants
    return frozenset(x for x in words if len(x) >= 2 and not _MEASUREMENT.fullmatch(x))


def supported(q, p):
    """A quantity or a color by itself cannot establish product identity."""
    a, b = identity(q), identity(p)
    if not a or not b:
        return False
    return (selective.evidence(q, p) or bool(q.stems & p.stems)
            or q.name == p.name or bool(a & b))


def dimensions(p):
    axes = {}
    for token in p.tokens:
        match = _MEASUREMENT.fullmatch(token)
        if match and match[1]:
            axes.setdefault(match[1], set()).add(token)
    return axes


def sufficient(q, p, alternatives):
    if not supported(q, p):
        return False
    base = identity(p)
    units = dimensions(p)
    for other in alternatives:
        if p.name == other.name:
            continue  # equal scores are handled by the tie rule
        family = (selective.evidence(p, other) or base == identity(other)
                  or not p.stems.isdisjoint(other.stems))
        if not family:
            continue
        # Require positive evidence for the winner, not just lack of evidence for a rival.
        for field in ("capacity", "colors", "sizes", "variants", "length"):
            a, b = getattr(p, field), getattr(other, field)
            if a and b and a.isdisjoint(b) and getattr(q, field).isdisjoint(a):
                return False
        if p.variants != other.variants and p.variants != q.variants:
            return False
        for axis, values in dimensions(other).items():
            if axis in units and units[axis].isdisjoint(values) and q.tokens.isdisjoint(units[axis]):
                return False
        for stem, suffixes in p.suffixes.items():
            if (stem in other.suffixes and other.suffixes[stem].isdisjoint(suffixes)
                    and suffixes.isdisjoint(q.suffixes.get(stem, ()))):
                return False
    return True


def chosen(scores, q, products, gap, guard=True):
    idx = max(range(len(scores)), key=scores.__getitem__)
    best = scores[idx]
    if best > 82:
        second = max((s for i, s in enumerate(scores) if i != idx), default=-1.)
        if (second == best or best - second < gap
                or (guard and not sufficient(q, products[idx],
                                            (x for i, x in enumerate(products) if i != idx)))):
            best = 82.
    return best, idx


def ceiling(a, b):
    if not a.tokens or not b.tokens or conflict(a.brands, b.brands):
        return 0.
    if a.prefixes & b.prefixes and a.stems.isdisjoint(b.stems):
        return 0.
    if (conflict(a.colors, b.colors) or conflict(a.sizes, b.sizes)
            or conflict(a.capacity, b.capacity) or a.variants != b.variants
            or selective.variant_conflict(a, b)):
        return 82.
    return 100.


@dataclass(frozen=True)
class Policy:
    cutoff: float
    gap: float
    review: float = .35

    def __post_init__(self):
        if not 0 < self.review < self.cutoff < 1 or not 0 <= self.gap <= 100:
            raise ValueError("Invalid thresholds")

    def scale(self, value, cap):
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("Invalid probability")
        if value < self.review:
            score = 62 * value / self.review
        elif value <= self.cutoff:
            score = 62 + 20 * (value - self.review) / (self.cutoff - self.review)
        else:
            score = 82 + 18 * (value - self.cutoff) / (1 - self.cutoff)
        return min(cap, score)


def predict(booster, pairs):
    import numpy as np
    matrix = np.asarray([vector(a, b) for a, b in pairs], dtype=np.float64)
    return booster.predict(matrix, num_threads=1).tolist()


def score(model, q, item, prob):
    if not supported(q, item):
        return min(82., model.scale(prob, ceiling(q, item)))
    if q.name == item.name:
        return 100.
    if conflict(q.colors, item.colors) or conflict(q.sizes, item.sizes):
        if q.tokens - q.colors - q.sizes == item.tokens - item.colors - item.sizes:
            return 82.
    return model.scale(prob, ceiling(q, item))


class Catalog:
    def __init__(self, booster, policy, items):
        self.booster, self.policy = booster, policy
        self.codes = [x.sku for x in items]
        self.products = [selective.prepare(x.description) for x in items]
        if not self.products:
            raise ValueError("Empty contract")

    def evaluate(self, row):
        q = selective.prepare(row["description"])
        sku = row["sku"]
        values = [0.] * len(self.products)
        compare = [i for i, code in enumerate(self.codes) if not (sku and code)]
        if compare:
            probs = predict(self.booster, [(q, self.products[i]) for i in compare])
            for i, prob in zip(compare, probs):
                values[i] = score(self.policy, q, self.products[i], prob)
        if sku:
            other = any(code != sku and p.name == q.name for code, p in zip(self.codes, self.products))
            for i, code in enumerate(self.codes):
                if code == sku:
                    p = self.products[i]
                    inconsistent = (other or conflict(q.brands, p.brands)
                                    or conflict(q.capacity, p.capacity)
                                    or selective.variant_conflict(q, p)
                                    or (q.prefixes & p.prefixes and q.stems.isdisjoint(p.stems)))
                    values[i] = 82. if inconsistent and q.name != p.name else 100.
        best = max(range(len(values)), key=values.__getitem__)
        exact_sku = bool(sku and self.codes[best] == sku)
        result = chosen(values, q, self.products, 0. if exact_sku else self.policy.gap,
                        guard=not exact_sku)
        return values, result

    def rank(self, row):
        scores, _ = self.evaluate(row)
        return sorted(((s, i) for i, s in enumerate(scores)), key=lambda x: x[0], reverse=True)

    def best(self, row):
        return self.evaluate(row)[1]
