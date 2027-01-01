"""Evaluate one frozen scorer and the v1 baseline. No fitting or selection."""

import csv
import json
from collections import Counter, defaultdict
from time import perf_counter_ns

from contracts.models import Contract, Extraction, Issue, Item
from services.compliance import engine, selective

from . import experiment, ranking, stress, three_way
from .metrics import binary, latency
from .preflight import evaluate
from .preflight.freeze import digest, encoded, locked_inputs, subset, write_once
from .selection import (LOCAL, LOCK, MODEL, ROOT, candidate_scores, fingerprint,
                        time_queries)


REPORT = ROOT / "confirmation_results.json"


def load_frozen():
    config = json.loads(LOCK.read_bytes())
    data = json.loads(MODEL.read_bytes())
    model = selective.Scorer(**{**data, "weights": tuple(data["weights"])})
    if fingerprint(model) != config:
        raise ValueError("Frozen weights, code or environment differ")
    return model, digest(encoded(config))


def wdc(model, pairs, titles, labels):
    graph = ranking.neighborhoods(pairs)
    profiles = {i: selective.prepare(t) for i, t in titles.items()}
    result = dict(pairs=len(pairs), queries=len(graph),
                  singletons=sum(len(v) == 1 for v in graph.values()))
    for name, scorer in (("baseline", None), ("selected", model)):
        scores = (candidate_scores(scorer, pairs, profiles) if scorer else
                  experiment.score_pairs(None, pairs, titles))
        summary = experiment.metrics(scores, graph, labels, scorer.gap if scorer else 0.)
        summary["latency"] = time_queries(graph, titles, scorer)
        if summary["latency"]["actions"] != summary["ranking"]["actions"]:
            raise ValueError("Holdout replay differs")
        result[name] = summary
    return result


def load_csv(name):
    with (LOCAL.parent / "abt_buy" / name).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f, delimiter="|"))


def full_catalog(model, queries, candidates, mapping):
    """All names on both sides, no blocking. IDs are used only for evaluation."""
    rows, counts = [], Counter()
    start = perf_counter_ns()
    prepared = selective.Catalog(model, candidates) if model else None
    build = perf_counter_ns() - start if model else 0
    for i, query in enumerate(queries):
        row = dict(sku=None, description=query)
        start = perf_counter_ns()
        if model:
            ranked = prepared.rank(row)
            decision = experiment.action(ranked, model.gap)
        else:
            ranked = ranking.rank(query, enumerate(candidates))
            decision = ranking.choose(ranked)
        elapsed = perf_counter_ns() - start
        positives = mapping[i]
        rows.append(dict(ranking.query_result(ranked, positives, action=decision), elapsed=elapsed))
        counts.update((idx in positives, score > 82) for score, idx in ranked)
    pair = binary(*(counts[k] for k in ((True, True), (False, True),
                                        (True, False), (False, False))))
    return dict(pairwise=pair, ranking=ranking.summarize(rows), build_us=build / 1000)


def external(model):
    left = load_csv("abt.csv")
    right = load_csv("buy.csv")
    index_a = {x["id"]: i for i, x in enumerate(left)}
    index_b = {x["id"]: i for i, x in enumerate(right)}
    truth = defaultdict(set)
    for row in load_csv("gt.csv"):
        truth[index_a[row["D1"]]].add(index_b[row["D2"]])
    queries = [x["name"] for x in left]
    candidates = [Item(description=x["name"], qty=1, unit_price=0) for x in right]
    return {name: full_catalog(scorer, queries, candidates, truth)
            for name, scorer in (("baseline", None), ("selected", model))}


def diagnostics(model, comp, robust):
    # v1 rules remain unchanged. Score injection and repeated ranking in the test
    # adapter are diagnostic overhead, so these results do not include latency.
    output = {}
    for group, cases, matching in (("compliance", comp, False), ("robustness", robust, True)):
        rows = defaultdict(list)
        for case in cases:
            doc = Extraction.model_validate(case.doc).model_dump()
            contract = Contract.model_validate(case.contract)
            catalog = selective.Catalog(model, contract.line_items)
            result = stress.run(doc, contract, catalog)
            items = [Issue.model_validate(x) for x in result["discrepancies"]]
            issues = [(x.code, x.severity, x.line) for x in items]
            selected = None
            if matching:
                score, index = catalog.best(doc["line_items"][0])
                if score > 82:
                    selected = index
            rows[case.scenario if matching else "overall"].append(
                (case, (issues, result["decision"], 0, selected)))
        output[group] = {}
        for scenario, values in rows.items():
            summary = evaluate.summarize(values, matching)
            del summary["latency"]
            output[group][scenario] = summary
    return output


def invoice_regression(model):
    # Historical simulation only; labels are consulted after the output is computed.
    counts = Counter()
    grouped = defaultdict(list)
    from pathlib import Path
    for row, po, invoice, kind, line in three_way.records(Path("datasets/three_way_matching")):
        doc, spec = three_way.inputs(po, invoice)
        catalog = selective.Catalog(model, spec.line_items)
        counts["cases"] += 1
        counts["changed_with_sku"] += engine.reconcile(doc, spec) != stress.run(doc, spec, catalog)
        for item in doc["line_items"]:
            item["sku"] = None
        outputs = [engine.reconcile(doc, spec), stress.run(doc, spec, catalog)]
        target = three_way.target(kind, line, row["strict_verdict"])
        if target is None:
            continue
        for name, result in zip(("baseline", "selected"), outputs):
            predicted = {(x["code"], x["line"]) for x in result["discrepancies"]}
            grouped[row["split"], name].append((*target, predicted, result["decision"]))
    report = dict(with_sku=dict(counts), masked={})
    for (split, name), values in grouped.items():
        stats = three_way.summarize([(a, c, b, d, 0) for a, b, c, d in values])
        del stats["latency"]
        report["masked"].setdefault(split, {})[name] = stats
    return report


def main():
    if REPORT.exists():
        raise FileExistsError("Confirmation already recorded. Do not retune against it.")
    model, lock_hash = load_frozen()
    parts, titles, labels, comp, robust = locked_inputs()
    output = dict(selection_sha256=lock_hash, synthetic=diagnostics(model, comp, robust),
                  invoice_simulation=invoice_regression(model))
    # Snapshot partial results for recovery before the longer full-catalog pass.
    output["wdc_holdout"] = wdc(model, *subset(parts["holdout"], titles, labels))
    (LOCAL / "partial.json").write_bytes(encoded(output))
    output["abt_buy"] = external(model)
    write_once(REPORT, output)
    print(REPORT)


if __name__ == "__main__":
    main()
