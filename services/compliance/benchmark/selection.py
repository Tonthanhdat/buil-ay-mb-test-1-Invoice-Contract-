"""Development-only selection on frozen cluster partitions. No holdout predictions."""

import json
import platform
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from contracts.models import Item
from services.compliance import selective
from services.compliance.matcher import Catalog as OriginalCatalog

from . import experiment, ranking
from .metrics import latency
from .preflight.freeze import (LOCK_SHA256, digest, encoded, file_hash, locked_inputs,
                               subset, write_once)


ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / "local" / "selection"
MODEL = LOCAL / "model.json"
LOCK = ROOT / "selection_lock.json"


def candidate_scores(model, pairs, profiles):
    return {p: model.compare(profiles[p[0]], profiles[p[1]]) for p in pairs}


def select(model, pairs, titles, labels, graph, baseline):
    profiles = {i: selective.prepare(t) for i, t in titles.items()}
    raw = {p: model.raw(profiles[p[0]], profiles[p[1]]) for p in pairs}
    trials = []
    # Optimize only on validation. A stricter 0.8% target leaves headroom below 1%.
    for strong in (.55, .60, .65, .70, .75, .80):
        for weak in (.84, .85, .86, .87, .88, .89, .90, .91, .92, .93, .94):
            trial = replace(model, strong=strong, weak=weak)
            scores = {p: trial.scale(*values) for p, values in raw.items()}
            for gap in (0., .5, 1., 2.):
                stats = experiment.metrics(scores, graph, labels, gap)
                p, r = stats["pairwise"], stats["ranking"]
                b = baseline["ranking"]
                ok = (p["false_match_rate"] < .01 and p["recall"] > baseline["pairwise"]["recall"]
                      and r["accepted_precision"] >= b["accepted_precision"]
                      and r["accepted_recall"] > b["accepted_recall"]
                      and r["review_rate"] < b["review_rate"]
                      and r["false_reject"] <= b["false_reject"]
                      and r["spurious_accept"] <= b["spurious_accept"])
                trials.append(dict(strong=strong, weak=weak, gap=gap, eligible=ok, **stats))
    feasible = [x for x in trials if x["eligible"]]
    if not feasible:
        raise ValueError("No eligible configuration. Holdouts remain closed.")
    best = max(feasible, key=lambda x: (x["pairwise"]["false_match_rate"] <= .008,
                                       x["pairwise"]["recall"], x["ranking"]["accepted_recall"],
                                       -x["ranking"]["review_rate"], x["ranking"]["accepted_precision"]))
    return replace(model, **{k: best[k] for k in ("strong", "weak", "gap")}), best, trials


def time_queries(graph, titles, model, catalog_class=selective.Catalog):
    items = {i: Item(description=titles[i], qty=1, unit_price=0) for i in graph}
    cold, hot, prep = [], [], []
    actions = {"accept": 0, "review": 0, "reject": 0}
    for q, js in graph.items():
        if len(js) < 2:
            continue
        row = dict(sku=None, description=titles[q])
        items_q = [items[i] for i in js]
        if model is None:
            start = perf_counter_ns()
            decision = ranking.choose(ranking.rank(titles[q], enumerate(items_q)))
            end = perf_counter_ns()
            mid = start
        else:
            start = perf_counter_ns()
            catalog = catalog_class(model, items_q)
            mid = perf_counter_ns()
            decision = ranking.classify(catalog.best(row)[0])
            end = perf_counter_ns()
            prep.append(mid - start)
        cold.append(end - start)
        hot.append(end - mid)
        actions[decision] += 1
    return dict(cold=latency(cold), prepared=latency(hot), build=latency(prep),
                actions={k: v for k, v in actions.items() if v})


def benchmark(graph, titles, models):
    runs = {k: [] for k in models}
    for i in range(3):
        order = list(models)
        for name in order[i:] + order[:i]:
            runs[name].append(time_queries(graph, titles, *models[name]))
    return {name: {key: {field: median(run[key][field] for run in values)
                         for field in ("p50_us", "p95_us")}
                   for key in ("cold", "prepared")} for name, values in runs.items()}, runs


def environment():
    return dict(python=platform.python_version(), rapidfuzz=version("rapidfuzz"),
                pydantic=version("pydantic"))


def fingerprint(model):
    files = [ROOT.parent / "matcher.py", ROOT.parent / "selective.py", ROOT.parent / "engine.py",
             ROOT / "selection.py", ROOT / "confirmation.py", ROOT / "ranking.py", ROOT / "stress.py",
             ROOT / "metrics.py", ROOT / "experiment.py", ROOT / "preflight" / "evaluate.py",
             ROOT / "preflight" / "freeze.py", ROOT / "preflight" / "cases.py"]
    return dict(source={str(p.relative_to(ROOT.parent).as_posix()): file_hash(p) for p in files},
                environment=environment(), manifest_sha256=LOCK_SHA256,
                model_sha256=digest(encoded(asdict(model))), strong=model.strong,
                weak=model.weak, gap=model.gap, seed=42, epochs=10,
                score_thresholds=[.62, .82], method="selective-v1", tune_on="cluster_validation")


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    LOCAL.mkdir(exist_ok=True, parents=True)
    parts, titles, labels, _, _ = locked_inputs()
    train_args = subset(parts["train"], titles, labels)
    pairs, names, y = subset(parts["valid"], titles, labels)
    g = ranking.neighborhoods(pairs)
    base = experiment.metrics(experiment.score_pairs(None, pairs, names), g, y, 0.)
    old = replace(experiment.rescale(experiment.fit(*train_args), .80), gap=8.)
    previous = experiment.metrics(experiment.score_pairs(old, pairs, names), g, y, old.gap)
    fresh = selective.train(*train_args)
    model, best, trials = select(fresh, pairs, names, y, g, base)
    print("Selected", best, flush=True)
    profiles = {i: selective.prepare(t) for i, t in names.items()}
    single = replace(model, strong=model.weak)
    single_stats = experiment.metrics(candidate_scores(single, pairs, profiles), g, y, single.gap)
    times, runs = benchmark(g, names, {"baseline": (None,), "previous": (old, OriginalCatalog),
                                       "selected": (model,)})
    for name, report in (("baseline", base), ("previous", previous), ("selected", best)):
        if any(run["actions"] != report["ranking"]["actions"] for run in runs[name]):
            raise ValueError(f"Catalog replay failed: {name}")
    summary = dict(environment=environment(), train=len(train_args[0]), valid=len(pairs),
                   baseline=base, previous=previous, selected=best, single_cutoff=single_stats,
                   latency=times, runs=runs, configurations=len(trials),
                   eligible=sum(t["eligible"] for t in trials))
    print("Timings", times)
    if args.freeze or LOCK.exists():
        lock = fingerprint(model)
        if LOCK.exists():
            if json.loads(LOCK.read_bytes()) != lock:
                raise ValueError("Existing configuration lock differs; do not replace")
        else:
            write_once(LOCK, lock)
            write_once(ROOT / "selection_results.json", summary)
        MODEL.write_bytes(encoded(asdict(model)))
    (LOCAL / "trials.json").write_bytes(encoded(trials))
    (LOCAL / "validation.json").write_bytes(encoded(summary))


if __name__ == "__main__":
    main()
