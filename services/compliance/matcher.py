"""Opt-in text scorer for offline/shadow evaluation. Never caches invoice content globally."""

import json
import math
import random
import re
import unicodedata
from .product import attributes, core, missing_detail, missing_product
from dataclasses import dataclass

from rapidfuzz.fuzz import ratio, token_set_ratio

_DASH = str.maketrans({c: "-" for c in "‐‑‒–—−"})
_UNIT = re.compile(r"(?<=\d)\s+(?=(?:[kmgt]b|mhz|ghz|ml|mm|cm|kg|gbps)\b)")
_TOKEN = re.compile(r"[^\W_]+(?:[.-][^\W_]+)*")
_PART = re.compile(r"[^\W\d_]+|\d+")
_CAPACITY = re.compile(r"(?<!\d)\d+(?:\.\d+)?[kmgt]b\b")
_SIZE = re.compile(r"\bsize\s*([0-9]+|xs|s|m|l|xl|xxl)\b")
_BRANDS = frozenset("puma lotto nike adidas".split())
_COLORS = frozenset("red blue black white green".split())
_VARIANTS = frozenset("pro max plus ultra mini lite".split())
_UNIT_TOKEN = re.compile(r"\d+(?:\.\d+)?(?:[kmgt]b|mhz|ghz|ml|mm|cm|kg|gbps|rpm|w|v|hz|inch)")
_CODE = re.compile(r"([a-z]{1,10})-?(\d{2,})([a-z]*)")
_GROUPS = {
    "text": ("equal", "token_dice", "token_cover", "common_words", "part_dice", "part_cover"),
    "model": ("model_dice", "model_hit", "model_length", "model_conflict",
              "stem_hit", "series_conflict", "model_substring"),
    "specificity": ("long_word", "letters_overlap", "letters_cover", "shared_digits",
                    "shared_number_length", "numeric_missing", "number_disagreement"),
    "attributes": ("num_dice", "num_cover", "num_hit", "num_conflict", "capacity_hit",
                   "capacity_conflict", "color_hit", "color_conflict", "size_conflict"),
    "fuzzy": ("ratio", "sorted_ratio", "set_ratio", "compact_ratio"),
}
NAMES = tuple(n for names in _GROUPS.values() for n in names)
VERSION = 2


def normalize(text):
    value = unicodedata.normalize("NFKC", text).casefold().translate(_DASH)
    return _UNIT.sub("", " ".join(value.split()))


@dataclass(frozen=True, slots=True)
class Profile:
    original: str
    text: str
    compact: str
    sorted_text: str
    tokens: frozenset
    parts: frozenset
    models: frozenset
    series: frozenset
    stems: frozenset
    letters: frozenset
    numbers: frozenset
    capacity: frozenset
    brands: frozenset
    colors: frozenset
    sizes: frozenset
    variants: frozenset


def parse(text, normalized=True):
    value = normalize(text) if normalized else text.lower()
    words = _TOKEN.findall(value) if normalized else value.split()
    tokens = frozenset(words)
    parts = _PART.findall(value)
    models = set()
    for word in tokens:
        if _UNIT_TOKEN.fullmatch(word):
            continue
        key = word.replace("-", "").replace(".", "") if normalized else word
        if len(key) >= 3 and any(c.isdigit() for c in key) and any(c.isalpha() for c in key):
            models.add(key)
    sizes = frozenset(_SIZE.findall(value)) | (tokens & {"xs", "s", "m", "l", "xl", "xxl"})
    codes = _CODE.findall(value)
    return Profile(value, " ".join(words), "".join(parts), " ".join(sorted(tokens)), tokens,
                   frozenset(parts), frozenset(models), frozenset(p for p, _, _ in codes),
                   frozenset(p+n for p, n, _ in codes), frozenset(x for x in parts if x.isalpha()),
                   frozenset(x for x in parts if x.isdigit()),
                   frozenset(_CAPACITY.findall(value)), tokens & _BRANDS, tokens & _COLORS, sizes,
                   tokens & _VARIANTS)


def conflict(a, b):
    return bool(a and b and a.isdisjoint(b))


def overlap(a, b):
    if not a or not b:
        return 0., 0.
    n = len(a & b)
    return 2 * n / (len(a) + len(b)), n / min(len(a), len(b))


def features(a, b):
    shared_models = a.models & b.models
    shared = a.tokens & b.tokens
    shared_numbers = a.numbers & b.numbers
    stem_hit = bool(a.stems & b.stems)
    series_conflict = bool(a.series & b.series) and not stem_hit
    substring = any(len(v) >= 5 and v in b.compact for v in a.models) or any(
        len(v) >= 5 and v in a.compact for v in b.models)
    return (
        float(a.text == b.text), *overlap(a.tokens, b.tokens), min(len(shared) / 5, 1.),
        *overlap(a.parts, b.parts),
        overlap(a.models, b.models)[0], float(bool(shared_models)),
        min(max(map(len, shared_models), default=0) / 10, 1.), float(conflict(a.models, b.models)),
        float(stem_hit), float(series_conflict), float(substring),
        min(max(map(len, a.letters & b.letters), default=0) / 10, 1.),
        *overlap(a.letters, b.letters), min(len(shared_numbers) / 3, 1.),
        min(max(map(len, shared_numbers), default=0) / 5, 1.),
        float(bool(a.numbers) != bool(b.numbers)),
        float(bool(a.numbers - b.numbers) and bool(b.numbers - a.numbers)),
        *overlap(a.numbers, b.numbers), float(bool(a.numbers & b.numbers)),
        float(conflict(a.numbers, b.numbers)), float(bool(a.capacity & b.capacity)),
        float(conflict(a.capacity, b.capacity)), float(bool(a.colors & b.colors)),
        float(conflict(a.colors, b.colors)), float(conflict(a.sizes, b.sizes)),
        ratio(a.text, b.text) / 100, ratio(a.sorted_text, b.sorted_text) / 100,
        token_set_ratio(a.text, b.text) / 100, ratio(a.compact, b.compact) / 100,
    )


def sigmoid(x):
    return 1 / (1 + math.exp(-max(-40., min(40., x))))


@dataclass(frozen=True)
class Matcher:
    weights: tuple
    bias: float
    omitted: str = ""
    gap: float = 0.

    def __post_init__(self):
        object.__setattr__(self, "weights", tuple(self.weights))
        if (len(self.weights) != len(NAMES) or not 0 <= self.gap <= 100
                or self.omitted not in ("", *_GROUPS, "normalization")
                or not all(math.isfinite(x) and abs(x) < 1000 for x in (*self.weights, self.bias))):
            raise ValueError("Invalid scorer parameters")

    def prepare(self, text):
        return parse(text, self.omitted != "normalization")

    def compare(self, a, b):
        if missing_detail(a.original, b.original):
            return 0.
        actual, expected = attributes(a.original), attributes(b.original)
        if any(conflict(x, y) for x, y in zip(actual[:2], expected[:2])):
            return 0.
        variant_conflict = any(conflict(x, y) for x, y in zip(actual[2:], expected[2:]))
        if not a.compact or not b.compact or conflict(a.brands, b.brands):
            return 0.
        if a.original == b.original:
            return 100.
        if (self.omitted != "model" and a.series & b.series and a.stems.isdisjoint(b.stems)
                and a.models.isdisjoint(b.models)):
            return 0.
        value = 100 * sigmoid(self.bias + math.sumprod(self.weights, features(a, b)))
        if variant_conflict or conflict(a.sizes, b.sizes) or conflict(a.colors, b.colors):
            # Preserve v1 review when the only difference is a color or size.
            left = a.tokens - a.colors - a.sizes
            right = b.tokens - b.colors - b.sizes
            return 82. if (left and left == right) or (core(a.original) and core(a.original) == core(b.original)) else min(82., value)
        if self.omitted != "attributes" and (conflict(a.capacity, b.capacity)
                                             or a.variants != b.variants):
            return min(82., value)
        return value

    def score(self, row, item):
        if missing_product(row, item) or (item.sku and row.get("sku") != item.sku):
            return 0.
        return self.compare(self.prepare(row["description"]), self.prepare(item.description))

    def save(self, path):
        path.write_text(json.dumps(dict(version=VERSION, names=NAMES, weights=self.weights,
                                        bias=self.bias, omitted=self.omitted, gap=self.gap)), encoding="utf8")

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_bytes())
        if data.get("version") != VERSION or data.get("names") != list(NAMES):
            raise ValueError("Incompatible scorer artifact")
        return cls(data["weights"], data["bias"], data["omitted"], data["gap"])


def guarded_score(best, second, gap):
    """Ambiguous text can be sent to review, never promoted to an acceptance."""
    if best > 82 and best - second < gap:
        return 82.
    return best


class Catalog:
    """Snapshot for one contract. Order matches the input line_items."""

    def __init__(self, matcher, items):
        self.matcher = matcher
        self.entries = tuple((item, matcher.prepare(item.description)) for item in items)
        if not self.entries:
            raise ValueError("At least one candidate is required")

    def rank(self, row):
        sku = row.get("sku")
        exact = sku and any(item.sku == sku for item, _ in self.entries)
        query = None
        results = []
        for i, (item, profile) in enumerate(self.entries):
            if ((exact or item.sku) and sku != item.sku) or missing_product(row, item):
                value = 0.
            else:
                if query is None:
                    query = self.matcher.prepare(row["description"])
                value = self.matcher.compare(query, profile)
            results.append((value, i))
        return sorted(results, key=lambda x: x[0], reverse=True)

    def best(self, row):
        """Return a shadow score and zero-based contract index, with ambiguity capped."""
        ranked = self.rank(row)
        value, index = ranked[0]
        if len(ranked) > 1:
            second = ranked[1][0]
            if value == second:
                value = min(value, 82.)
            elif not (row.get("sku") and self.entries[index][0].sku):
                value = guarded_score(value, second, self.matcher.gap)
        return value, index


def train(examples, omitted=""):
    """Seeded CPU logistic regression over scalar comparisons, never product identities."""
    active = [i for i, n in enumerate(NAMES) if n not in _GROUPS.get(omitted, ())]
    rows = [(tuple(x[i] for i in active), y) for x, y in examples]
    weights, bias = fit_coefficients(rows)
    result = [0.] * len(NAMES)
    for i, value in zip(active, weights):
        result[i] = value
    return Matcher(result, bias, omitted)


def fit_coefficients(rows):
    """Fit a binary linear scorer on a private list of feature vectors and labels."""
    if {y for _, y in rows} != {0, 1}:
        raise ValueError("Training needs both classes")
    rng = random.Random(42)
    weights = [0.] * len(rows[0][0])
    bias = 0.
    for epoch in range(10):
        rng.shuffle(rows)
        rate = 0.08 / (1 + epoch)
        for x, y in rows:
            delta = rate * (y - sigmoid(math.sumprod(weights, x) + bias))
            bias += delta
            for i, value in enumerate(x):
                weights[i] += delta * value
    return tuple(weights), bias
