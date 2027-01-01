"""CPU-only development. Uses no labels outside the frozen train/validation partition."""

import argparse
import json
import platform
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from time import perf_counter_ns

from contracts.models import Item

from ... import nonlinear as nl, selective
from .. import ranking
from ..confirmation import load_frozen
from ..metrics import binary, latency
from ..preflight.freeze import LOCK_SHA256, digest, encoded, file_hash, verify, write_once
from ..splits import pair_key
from .fit import dataset, encode, fit, mining
from .sources import ROOT, LOCAL


WORK = LOCAL / "trees"
MODEL = WORK / "booster.txt"
LOCK = ROOT / "lock.json"


def pair_metrics(values, labels):
    counts = Counter((y, score > 82) for y, score in zip(labels, values, strict=True))
    return binary(*(counts[k] for k in ((1, True), (0, True), (1, False), (0, False))))


def explain(pairs, labels, products, model):
    counts = Counter()
    for a, b in pairs:
        if labels[a, b] == 0:
            continue
        left, right = products[a], products[b]
        value, cap, strong = model.raw(left, right)
        score = model.scale(value, cap, strong)
        if score > 82:
            reason = "accepted"
        elif cap == 0:
            reason = "veto"
        elif score < 62:
            reason = "low_score"
        elif cap == 82:
            reason = "attribute_review"
        else:
            reason = "strong_review" if strong else "weak_review"
        counts[reason] += 1
    return dict(counts)


def rank_metrics(scores, graph, y, products, policy, guard=True):
    rows = []
    blocked = 0
    for q, js in graph.items():
        if len(js) < 2:
            continue
        values = [scores[pair_key(q, j)] for j in js]
        ranked = sorted(zip(values, js), key=lambda x: x[0], reverse=True)
        best, _ = nl.chosen(values, products[q], [products[j] for j in js], policy.gap, guard)
        action = ranking.classify(best)
        blocked += action == "review" and ranking.choose(ranked) == "accept"
        positives = {j for j in js if y[pair_key(q, j)]}
        row = ranking.query_result(ranked, positives, action=action)
        rows.append(dict(row, elapsed=0))
    result = ranking.summarize(rows)
    del result["latency"]
    result["extra_reviews"] = blocked
    result["false_reject"] = sum(r["action"] == "reject" and r["reciprocal_rank"] is not None
                                 for r in rows)
    return result


def assess(policy, pairs, labels, products, probs, graph, guard=True):
    values = {p: nl.score(policy, products[p[0]], products[p[1]], value)
              for p, value in zip(pairs, probs, strict=True)}
    pair = pair_metrics(values.values(), (labels[p] for p in pairs))
    ranking_result = rank_metrics(values, graph, labels, products, policy, guard)
    return dict(policy=asdict(policy), pairwise=pair, ranking=ranking_result)


def quality(trial):
    p, r = trial["pairwise"], trial["ranking"]
    eligible = (p["false_match_rate"] < .01 and r["review_rate"] < .3103
                and r["accepted_precision"] >= .99 and r["false_reject"] <= 50
                and r["spurious_accept"] == 0)
    return (eligible, p["false_match_rate"] <= .008, p["f1"],
            r["accepted_recall"], -r["review_rate"])


def measure(names, graph, booster, policy):
    items = {i: Item(description=t, qty=1, unit_price=0) for i, t in names.items()}
    actions = Counter()
    cold, warm = [], []
    for q, js in graph.items():
        if len(js) < 2:
            continue
        row = dict(sku=None, description=names[q])
        candidates = [items[i] for i in js]
        start = perf_counter_ns()
        catalog = nl.Catalog(booster, policy, candidates)
        mid = perf_counter_ns()
        value, idx = catalog.best(row)
        end = perf_counter_ns()
        actions[ranking.classify(value)] += 1
        cold.append(end - start)
        warm.append(end - mid)
    return dict(cold=latency(cold), prepared=latency(warm), actions=dict(actions))


def fingerprint(booster, policy, weight):
    files = [ROOT / n for n in ("develop.py", "fit.py", "sources.py", "external_lock.json",
                                 "confirm.py")] + [ROOT.parents[1] / "nonlinear.py"]
    return dict(scorer="lightgbm-v1", weight=weight, policy=asdict(policy),
                training_manifest=LOCK_SHA256, model_sha256=digest(booster.model_to_string().encode()),
                python=platform.python_version(), packages={n: version(n) for n in
                ("lightgbm", "numpy", "scipy", "rapidfuzz", "pydantic")},
                sources={p.name: file_hash(p) for p in files})


def main():
    import numpy as np
    from ..selection import time_queries
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    old, _ = load_frozen()
    train, valid = dataset()
    pairs, names, labels, buckets = train
    v, titles, y = valid
    _, x, target = encode(pairs, names, labels)
    products, xv, _ = encode(v, titles, y)
    graph = ranking.neighborhoods(v)
    hard, audit = mining(pairs, buckets, x, target)
    trials, models, predictions, by_weight = [], {}, {}, {}
    for weight in (1, 2, 4, 8):
        w = np.ones(len(pairs))
        w[hard] = weight
        models[weight] = fit(x, target, w)
        probs = models[weight].predict(xv, num_threads=1).tolist()
        predictions[weight] = probs
        group = []
        for threshold in range(50, 96, 2):
            policy = nl.Policy(threshold / 100, 0., .25)
            group.append(dict(weight=weight, **assess(policy, v, y, products, probs, graph)))
        by_weight[weight] = max(group, key=quality)
        trials.extend(group)
    best = max(trials, key=quality)
    print("Selected", best, "eligible", quality(best)[0], flush=True)
    weight = best["weight"]
    policy = nl.Policy(**best["policy"])
    booster = models[weight]
    previous = json.loads((ROOT.parent / "selection_results.json").read_bytes())["selected"]
    result = dict(train=len(pairs), validation=len(v), mining=audit, selected=best,
                  previous=previous, previous_positives=explain(v, y, products, old),
                  eligible=quality(best)[0], configuration_count=len(trials), by_weight=by_weight,
                  no_mining_same_policy=assess(policy, v, y, products, predictions[1], graph),
                  no_catalog_guard=assess(policy, v, y, products, predictions[weight], graph, False))
    result["latency"] = dict(previous=time_queries(graph, titles, old),
                             selected=measure(titles, graph, booster, policy))
    if result["latency"]["selected"]["actions"] != best["ranking"]["actions"]:
        raise ValueError("Batch vs catalog decisions differ")
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "trials.json").write_bytes(encoded(trials))
    (WORK / "development.json").write_bytes(encoded(result))
    print("Timing", result["latency"])
    if args.freeze:
        if not quality(best)[0]:
            raise ValueError("No eligible model. External data remain sealed.")
        lock = fingerprint(booster, policy, weight)
        if LOCK.exists():
            verify(LOCK, lock)
        else:
            write_once(LOCK, lock)
            write_once(ROOT / "development.json", result)
        MODEL.write_bytes(booster.model_to_string().encode())


if __name__ == "__main__":
    main()
