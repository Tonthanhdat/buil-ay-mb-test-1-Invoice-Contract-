"""Opt-in product matching. This module does not change the v1 rule engine."""

import math
import re
from dataclasses import dataclass

from rapidfuzz.fuzz import ratio, token_set_ratio

from .matcher import conflict, fit_coefficients, guarded_score, normalize, sigmoid


_TOKEN = re.compile(r"[^\W_]+(?:[-.][^\W_]+)*")
_PART = re.compile(r"[^\W\d_]+|\d+")
_CODE = re.compile(r"([a-z]{1,16})-?(\d{2,})([a-z]*)")
_FULL = re.compile(r"([a-z]{1,16})(\d{2,})([a-z][a-z0-9]*)?")
_BUS = re.compile(r"^(?:x|rj|ddr|gddr|usb|pcie|cat)\d+$")
_MEASURE = re.compile(r"\d+(?:\.\d+)?(?:[kmgt]b|mhz|ghz|mm|cm|kg|inch|gbps|mbps|va|rpm|ml|hz|w|v|p|u)")
_CAP = re.compile(r"\d+(?:\.\d+)?[kmgt]b\b")
_BRANDS = frozenset("puma lotto nike adidas".split())
_VARIANTS = frozenset("pro max plus ultra mini lite cart cover sleeve".split())
_COLORS = frozenset("red blue black white green".split())
_SIZE = re.compile(r"\bsize\s*(\d+|xxl|xl|xs|s|m|l)\b")
_SIZES = frozenset("xs s m l xl xxl".split())
_LENGTH = frozenset(("long", "short"))


@dataclass(frozen=True, slots=True)
class Product:
    name: str
    tokens: frozenset
    letters: frozenset
    numbers: frozenset
    models: frozenset
    stems: frozenset
    prefixes: frozenset
    units: frozenset
    capacity: frozenset
    variants: frozenset
    colors: frozenset
    sizes: frozenset
    brands: frozenset
    identifiers: frozenset
    suffixes: dict
    length: frozenset


def prepare(text):
    name = normalize(text)
    tokens = frozenset(_TOKEN.findall(name))
    parts = _PART.findall(name)
    codes = _CODE.findall(name)
    units = frozenset(x for x in tokens if _MEASURE.fullmatch(x))
    models = {p + n + tail for p, n, tail in codes if len(p+n+tail) >= 4}
    models.update(p for p in parts if p.isdigit() and len(p) >= 5 and p in tokens)
    identifiers, suffixes = set(), {}
    for word in tokens - units:
        if len(word) < 4:
            continue
        key = word.replace("-", "").replace(".", "")
        if _BUS.match(key):
            continue
        match = _FULL.fullmatch(key)
        if match:
            identifiers.add(key)
            prefix, number, suffix = match.groups()
            if suffix:
                suffixes.setdefault(prefix + number, set()).add(suffix)
        elif word.isdigit() and len(word) >= 5:
            identifiers.add(word)
    return Product(name, tokens, frozenset(x for x in parts if x.isalpha()),
                   frozenset(x for x in parts if x.isdigit()), frozenset(models),
                   frozenset(p + n for p, n, _ in codes), frozenset(p for p, _, _ in codes),
                   units, frozenset(_CAP.findall(name)), tokens & _VARIANTS, tokens & _COLORS,
                   (tokens & _SIZES) | frozenset(_SIZE.findall(name)), tokens & _BRANDS,
                   frozenset(identifiers), suffixes, tokens & _LENGTH)


def evidence(a, b):
    return not a.identifiers.isdisjoint(b.identifiers)


def variant_conflict(a, b):
    if conflict(a.length, b.length):
        return True
    return any(key in b.suffixes and values.isdisjoint(b.suffixes[key])
               for key, values in a.suffixes.items())


def signals(a, b):
    common = len(a.tokens & b.tokens)
    letters = a.letters & b.letters
    nums = a.numbers & b.numbers
    models = a.models & b.models
    n, m = len(a.tokens), len(b.tokens)
    shared_units = a.units & b.units
    return (
        common / max(1, min(n, m)), 2 * common / max(1, n + m),
        min(common / 5, 1.), min(len(letters) / 4, 1.),
        2 * len(letters) / max(1, len(a.letters) + len(b.letters)),
        min(max(map(len, letters), default=0) / 10, 1.),
        2 * len(nums) / max(1, len(a.numbers) + len(b.numbers)),
        min(max(map(len, nums), default=0) / 5, 1.),
        float(conflict(a.numbers, b.numbers)), float(bool(a.numbers) != bool(b.numbers)),
        float(bool(models)), min(max(map(len, models), default=0) / 9, 1.),
        float(conflict(a.models, b.models)), float(bool(a.models) != bool(b.models)),
        float(bool(a.stems & b.stems)), float(bool(shared_units)),
        float(bool(shared_units) and common == len(shared_units)),
        float(conflict(a.units, b.units)), float(a.variants != b.variants),
        float(bool(a.capacity & b.capacity)), float(conflict(a.capacity, b.capacity)),
        float(conflict(a.colors, b.colors)), ratio(a.name, b.name) / 100,
        token_set_ratio(a.name, b.name) / 100,
    )


def train(pairs, titles, labels):
    products = {i: prepare(t) for i, t in titles.items()}
    rows = [(signals(products[a], products[b]), labels[a, b]) for a, b in sorted(pairs)]
    return Scorer(*fit_coefficients(rows))


@dataclass(frozen=True)
class Scorer:
    weights: tuple
    bias: float
    strong: float = .8
    weak: float = .95
    gap: float = 0.

    def __post_init__(self):
        if (len(self.weights) != 24 or not all(math.isfinite(w) for w in (*self.weights, self.bias))
                or not .35 < self.strong <= self.weak < 1 or not 0 <= self.gap <= 100):
            raise ValueError("Invalid matching configuration")

    def raw(self, a, b):
        if not a.tokens or not b.tokens or conflict(a.brands, b.brands):
            return 0., 0., False
        if a.name == b.name:
            return 1., 100., True
        if a.prefixes & b.prefixes and a.stems.isdisjoint(b.stems):
            return 0., 0., False
        cap = 100.
        if conflict(a.colors, b.colors) or conflict(a.sizes, b.sizes):
            base = a.tokens - a.colors - a.sizes
            if base and base == b.tokens - b.colors - b.sizes:
                return 1., 82., False
            cap = 82.
        if conflict(a.capacity, b.capacity) or a.variants != b.variants or variant_conflict(a, b):
            cap = 82.
        value = sigmoid(self.bias + math.sumprod(self.weights, signals(a, b)))
        return value, cap, evidence(a, b)

    def scale(self, value, cap, strong):
        # Monotone segments anchor the v1 boundaries without changing rule thresholds.
        cutoff = self.strong if strong else self.weak
        if value < .35:
            return value * (62 / .35)
        if value <= cutoff:
            return 62 + 20 * (value - .35) / (cutoff - .35)
        return min(cap, 82 + 18 * (value - cutoff) / (1 - cutoff))

    def compare(self, a, b):
        return self.scale(*self.raw(a, b))


class Catalog:
    """Per-contract snapshot; no cross-session cache or lookup by training identities."""

    def __init__(self, model, items):
        self.model = model
        self.entries = [(x.sku, prepare(x.description)) for x in items]
        if not self.entries:
            raise ValueError("Empty contract")

    def scores(self, row):
        query = prepare(row["description"])
        sku = row["sku"]
        if not sku:
            return [self.model.compare(query, item) for _, item in self.entries]
        result = []
        other_exact = any(code != sku and item.name == query.name for code, item in self.entries)
        for code, item in self.entries:
            if not code:
                value = self.model.compare(query, item)
            elif sku != code:
                value = 0.
            elif query.name == item.name:
                value = 100.
            elif (other_exact or conflict(query.brands, item.brands)
                  or conflict(query.capacity, item.capacity) or variant_conflict(query, item)
                  or (query.prefixes & item.prefixes and query.stems.isdisjoint(item.stems))):
                value = 82.
            else:
                value = 100.
            result.append(value)
        return result

    def rank(self, row):
        return sorted(((s, i) for i, s in enumerate(self.scores(row))),
                      key=lambda x: x[0], reverse=True)

    def best(self, row):
        value, second, index = -1., -1., 0
        for i, score in enumerate(self.scores(row)):
            if score > value:
                value, second, index = score, value, i
            elif score > second:
                second = score
        if len(self.entries) > 1:
            if value == second:
                value = min(82., value)
            elif not (row["sku"] and self.entries[index][0]):
                value = guarded_score(value, second, self.model.gap)
        return value, index
