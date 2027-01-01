"""CPU candidate comparison on frozen WDC development partitions only."""

import hashlib
import json
import math
import platform
from collections import Counter
from dataclasses import replace
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

from contracts.models import Item
from services.compliance import engine
from services.compliance.matcher import Catalog, Matcher, features, guarded_score, parse, train

from . import ranking, three_way
from .metrics import binary, latency
from .splits import HERE, audit, ids, load_wdc, manifest, pair_key, partition


LOCAL = HERE / "local"


def development():
    frozen = json.loads((HERE / "phase3_results.json").read_bytes())
    for file in (HERE.parent / "engine.py", Path("contracts/models.py"),
                 Path("contracts/v1/error_codes.json")):
        if hashlib.sha256(file.read_bytes()).hexdigest() != frozen["sha256"][file.name]:
            raise ValueError(f"Reference changed: {file}")
    raw, titles, clusters, labels = load_wdc(Path("datasets/wdc_products"))
    splits, removed = partition(raw, titles, clusters)
    checks = audit(raw, splits, removed, titles, clusters)
    checks["manifest"], _ = manifest(splits)
    if checks != frozen["splits"]:
        raise ValueError("WDC split drift")
    training, valid = sorted(splits["train"]), sorted(splits["valid"])
    return (training, valid, {i: titles[i] for i in ids(training) | ids(valid)},
            {p: labels[p] for p in training + valid})


def fit(pairs, titles, labels, omit=""):
    profiles = {i: parse(titles[i], omit != "normalization") for i in ids(pairs)}
    examples = [(features(profiles[a], profiles[b]), labels[a, b]) for a, b in pairs]
    return train(examples, omit)


def rescale(model, cutoff):
    # Anchor the review boundary at raw 0.35. Maintain the existing 62/82 interface.
    def logit(p):
        return math.log(p / (1 - p))

    slope = (logit(.82) - logit(.62)) / (logit(cutoff) - logit(.35))
    bias = logit(.62) + slope * (model.bias - logit(.35))
    return Matcher(tuple(w * slope for w in model.weights), bias, model.omitted)


def action(ranked, gap):
    if len(ranked) > 1:
        adjusted = guarded_score(ranked[0][0], ranked[1][0], gap)
        if adjusted < ranked[0][0]:
            return "review"
    return ranking.choose(ranked)


def metrics(scores, graph, labels, gap, errors=None):
    counts = Counter((labels[p], v > 82) for p, v in scores.items())
    pairs = binary(*(counts[k] for k in ((1, True), (0, True), (1, False), (0, False))))
    rows = []
    for q, candidates in graph.items():
        if len(candidates) < 2:
            continue
        ranked = sorted(((scores[pair_key(q, i)], i) for i in candidates),
                        key=lambda x: x[0], reverse=True)
        decision = action(ranked, gap)
        positives = {i for i in candidates if labels[pair_key(q, i)]}
        row = ranking.query_result(ranked, positives, action=decision)
        row["elapsed"] = 0
        rows.append(row)
        if errors is not None and (row["false_accept"] or (positives and not row["correct_accept"])):
            errors.append(dict(query=q, predicted=ranked[0][1], score=ranked[0][0],
                               second=ranked[1][0], action=decision, positives=sorted(positives)))
    summary = ranking.summarize(rows)
    del summary["latency"]
    summary["false_reject"] = sum(r["action"] == "reject" and r["reciprocal_rank"] is not None
                                  for r in rows)
    return dict(pairwise=pairs, ranking=summary)


def score_pairs(model, valid, titles):
    if model is None:
        return {p: ranking.predict(titles[p[0]], titles[p[1]])[0] for p in valid}
    profiles = {i: model.prepare(titles[i]) for i in ids(valid)}
    return {(a, b): model.compare(profiles[a], profiles[b]) for a, b in valid}


def eligible(trial, baseline):
    r, b = trial["ranking"], baseline["ranking"]
    p, base = trial["pairwise"], baseline["pairwise"]
    return (p["f1"] > base["f1"] and p["fp"] <= base["fp"]
            and r["unique_top1"] > b["unique_top1"]
            and r["accepted_recall"] > b["accepted_recall"]
            and (r["accepted_precision"] or 0) >= .90
            and r["wrong_selection"] <= b["wrong_selection"]
            and r["spurious_accept"] < b["spurious_accept"]
            and r["false_reject"] <= b["false_reject"])


def tune(model, baseline, valid, titles, graph, labels):
    trials = []
    for cutoff in (.80, .82, .84, .86, .88, .90, .92, .94):
        scores = score_pairs(rescale(model, cutoff), valid, titles)
        for gap in (0, 2, 4, 6, 8, 10, 12):
            result = metrics(scores, graph, labels, gap)
            trials.append(dict(cutoff=cutoff, gap=gap, eligible=eligible(result, baseline), **result))
    # Favor correctly auto-matched queries, then precision. Retain failed runs for analysis.
    best = max(trials, key=lambda x: (x["eligible"], x["ranking"]["accepted_recall"]
                                     if x["eligible"] else x["pairwise"]["f1"],
                                     x["ranking"]["accepted_precision"] or 0))
    return best, trials


def timings(graph, titles, model):
    items = {i: Item(description=titles[i], qty=1, unit_price=0) for i in graph}
    cold, hot, prep = [], [], []
    for q, neighbors in graph.items():
        if len(neighbors) < 2:
            continue
        row = dict(sku=None, description=titles[q])
        candidates = [items[i] for i in neighbors]
        if model is None:
            start = perf_counter_ns()
            decision = ranking.choose(ranking.rank(titles[q], enumerate(candidates)))
            elapsed = perf_counter_ns() - start
            cold.append(elapsed)
            hot.append(elapsed)
        else:
            start = perf_counter_ns()
            catalog = Catalog(model, candidates)
            mid = perf_counter_ns()
            value, _ = catalog.best(row)
            decision = ranking.classify(value)
            end = perf_counter_ns()
            cold.append(end - start)
            prep.append(mid - start)
            hot.append(end - mid)
        if decision not in ("accept", "review", "reject"):
            raise ValueError("Invalid decision")
    return dict(cold=latency(cold), prepared=latency(hot), build=latency(prep))


def regression(model):
    """Offline injection only. Exercise the original v1 rules including the exact SKU path."""
    counts = Counter()
    for r, po, invoice, kind, line in three_way.records(Path("datasets/three_way_matching")):
        doc, contract = three_way.inputs(po, invoice)
        expected = engine.reconcile(doc, contract)
        with patch.object(engine, "score", model.score):
            actual = engine.reconcile(doc, contract)
        catalog = Catalog(model, contract.line_items)
        for row in doc["line_items"]:
            both = [(engine.score(row, x), i) for i, x in enumerate(contract.line_items)]
            reference = max(both, key=lambda v: v[0])
            counts["selection_changes"] += catalog.best(row) != reference
        counts["cases"] += 1
        counts["changed"] += actual != expected
        counts["compatible"] += three_way.target(kind, line, r["strict_verdict"]) is not None
    return dict(counts)


def readiness(result, regression_result):
    p, r = result["pairwise"], result["ranking"]
    return {
        "pair_precision_80": p["precision"] >= .8,
        "pair_recall_50": p["recall"] >= .5,
        "pair_f1_60": p["f1"] >= .6,
        "fmr_at_most_1": p["false_match_rate"] <= .01,
        "top1_75": r["unique_top1"] >= .75,
        "auto_precision_90": r["accepted_precision"] >= .9,
        "cold_p95_under_2ms": result["latency_us"]["cold"]["p95_us"] < 2000,
        "sku_parity": not (regression_result["changed"] or regression_result["selection_changes"]),
        "independent_confirmation": False,
        "real_invoice_evaluation": False,
    }


def main():
    LOCAL.mkdir(exist_ok=True)
    training, valid, titles, labels = development()
    graph = ranking.neighborhoods(valid)
    baseline = metrics(score_pairs(None, valid, titles), graph, labels, 0)
    model = fit(training, titles, labels)
    best, trials = tune(model, baseline, valid, titles, graph, labels)
    print("Selected", best, flush=True)
    cutoff, gap = best["cutoff"], best["gap"]
    candidate = replace(rescale(model, cutoff), gap=gap)
    artifact = LOCAL / "candidate.json"
    candidate.save(artifact)
    candidate = Matcher.load(artifact)
    errors = []
    scores = score_pairs(candidate, valid, titles)
    selected = metrics(scores, graph, labels, gap, errors)
    ablations = {"no_margin": metrics(scores, graph, labels, 0),
                 "raw": metrics(score_pairs(model, valid, titles), graph, labels, 0)}
    for omit in ("normalization", "model", "attributes", "specificity", "fuzzy"):
        reduced = replace(rescale(fit(training, titles, labels, omit), cutoff), gap=gap)
        result = metrics(score_pairs(reduced, valid, titles), graph, labels, gap)
        result["latency"] = timings(graph, titles, reduced)
        ablations["no_" + omit] = result
    times = {"baseline": [], "candidate": []}
    for run in range(3):
        for name in (list(times) if run % 2 == 0 else list(reversed(times))):
            times[name].append(timings(graph, titles, candidate if name == "candidate" else None))
    for key, result in (("baseline", baseline), ("candidate", selected)):
        result["latency_us"] = {k: {p: median(t[k][p] for t in times[key])
                                    for p in ("p50_us", "p95_us")} for k in ("cold", "prepared")}
    report = dict(python=platform.python_version(), train=len(training), validation=len(valid),
                  baseline=baseline, candidate=selected, ablations=ablations,
                  cutoff=cutoff, gap=gap, eligible=best["eligible"], latency_runs=times,
                  regression=regression(candidate), holdouts_scored=False,
                  artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())
    report["checks"] = readiness(selected, report["regression"])
    report["production_ready"] = best["eligible"] and all(report["checks"].values())
    for name, data in (("experiment", report), ("grid", trials), ("validation_errors", errors)):
        (LOCAL / f"{name}.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n",
                                           encoding="utf8")
    print("Results", LOCAL / "experiment.json")


if __name__ == "__main__":
    main()
