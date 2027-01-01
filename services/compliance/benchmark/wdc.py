"""WDC pair benchmark. No product ID, cluster or label enters score()."""

import gzip
import json
from collections import Counter
from time import perf_counter_ns
from zipfile import ZipFile

from contracts.models import Item
from services.compliance.engine import attributes, score

from .metrics import binary, latency


def product_text(record, side):
    for field in ("title", "description"):
        value = record.get(f"{field}_{side}")
        if value and value.strip():
            return value.strip()
    raise ValueError(f"Empty product on {side}")


def register(seen, key, label):
    pair = tuple(sorted(key))
    if pair in seen:
        if seen[pair] != label:
            raise ValueError(f"Conflicting labels for {pair}")
        return False
    seen[pair] = label
    return True


def classify(value):
    if value < 62:
        return "reject"
    return "accept" if value > 82 else "review"


def predict(left, right):
    row = {"sku": None, "description": left}
    item = Item(sku=None, description=right, qty=1, unit_price=0)
    start = perf_counter_ns()
    value = score(row, item)
    elapsed = perf_counter_ns() - start
    return value, elapsed


def diagnosis(left, right, action):
    # Descriptive buckets after prediction, not extra decision rules.
    for name, a, b in zip(("brand", "model", "size", "color"),
                          attributes(left), attributes(right)):
        if a and b and a.isdisjoint(b):
            return name + "_conflict"
    if action == "accept":
        a, b = (set(t.lower().split()) for t in (left, right))
        return "token_subset" if a <= b or b <= a else "high_similarity"
    return "review_band" if action == "review" else "low_similarity"


class Results:
    def __init__(self):
        self.counts = Counter()
        self.errors = Counter()
        self.times = []

    def add(self, outcome, elapsed_ns, bucket):
        self.counts[outcome] += 1
        self.times.append(elapsed_ns)
        if bucket:
            self.errors[bucket] += 1

    def summary(self):
        c = self.counts
        return dict(**binary(c["tp"], c["fp"], c["fn"], c["tn"]),
                    latency=latency(self.times), errors=dict(self.errors))


def evaluate(root, errors):
    audit, settings, overlap = {}, {}, {}
    seen, gold, development = {}, {}, {}
    hard_flags = {}
    unique, pooled = Results(), Results()
    hard, other = Results(), Results()
    archives = sorted(root.glob("*pair.zip"))
    if len(archives) != 3:
        raise ValueError("Expected the three local WDC archives")
    for _ in range(100):
        predict("Product X1", "Product X1 Black")
    for archive in archives:
        split_pairs = {s: set() for s in ("train", "valid", "gs")}
        with ZipFile(archive) as src:
            members = sorted(n for n in src.namelist() if n.endswith(".json.gz"))
            if len(members) != 9 or sum(n.endswith("_gs.json.gz") for n in members) != 3:
                raise ValueError(f"Unexpected members in {archive}")
            for name in members:
                is_gold = name.endswith("_gs.json.gz")
                split = name.split("_")[1].split(".")[0]
                current, stats, counts = {}, Results(), Counter()
                with src.open(name) as raw, gzip.open(raw) as stream:
                    for number, line in enumerate(stream, 1):
                        r = json.loads(line)
                        key = (r["id_left"], r["id_right"])
                        label = r["label"]
                        if (key[0] == key[1] or type(label) is not int or label not in (0, 1)
                                or label != (r["cluster_id_left"] == r["cluster_id_right"])
                                or not register(current, key, label)):
                            raise ValueError(f"Invalid or duplicate pair {name}:{number}")
                        register(seen, key, label)
                        left, right = product_text(r, "left"), product_text(r, "right")
                        counts["positive"] += label
                        counts["fallback_sides"] += sum(
                            not (r[f"title_{s}"] or "").strip() for s in ("left", "right"))
                        if not is_gold:
                            register(development, key, label)
                            continue
                        fresh = register(gold, key, label)
                        if not label:
                            pair = tuple(sorted(key))
                            flag = r["is_hard_negative"]
                            if not isinstance(flag, bool):
                                raise ValueError(f"Invalid hard-negative flag {pair}")
                            hard_flags.setdefault(pair, set()).add(flag)
                        value, elapsed = predict(left, right)
                        action = classify(value)
                        if action == "accept":
                            outcome = "tp" if label else "fp"
                        else:
                            outcome = "fn" if label else "tn"
                        bucket = None
                        if outcome in ("fp", "fn"):
                            bucket = outcome + "_" + diagnosis(left, right, action)
                            errors.write(json.dumps(dict(setting=name, row=number, pair=key,
                                first=fresh, label=label, score=value, action=action,
                                bucket=bucket, hard=r["is_hard_negative"])) + "\n")
                        stats.add(outcome, elapsed, bucket)
                        pooled.add(outcome, elapsed, bucket)
                        if fresh:
                            unique.add(outcome, elapsed, bucket)
                        if not label:
                            group = hard if r["is_hard_negative"] else other
                            group.add(outcome, elapsed, bucket)
                        counts["review"] += action == "review"
                        counts["positive_review"] += action == "review" and label == 1
                split_pairs[split].update(current)
                audit[name] = dict(n=len(current), **counts)
                if is_gold:
                    settings[name] = stats.summary()
        overlap[archive.name] = {
            a + "_" + b: len(split_pairs[a] & split_pairs[b])
            for a, b in (("train", "valid"), ("train", "gs"), ("valid", "gs"))
        }
    return dict(audit=audit, settings=settings, pooled=pooled.summary(), unique=unique.summary(),
                within_archive_overlap=overlap,
                unique_all=len(seen), gold_development_overlap=len(gold.keys() & development.keys()),
                conflicting_hard_flags=sum(len(v) > 1 for v in hard_flags.values()),
                pooled_hard_negatives=hard.summary(), pooled_other_negatives=other.summary())
