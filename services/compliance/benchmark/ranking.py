"""Validation-only pair and candidate-set metrics for the unchanged scorer."""

from collections import Counter, defaultdict
from time import perf_counter_ns

from contracts.models import Item
from services.compliance.engine import score

from .metrics import binary, latency, ratio
from .wdc import classify, predict


def neighborhoods(pairs):
    graph = defaultdict(set)
    for a, b in pairs:
        graph[a].add(b)
        graph[b].add(a)
    return {q: sorted(graph[q]) for q in sorted(graph)}


def rank(query, candidates):
    # IDs stay outside score, serving only to join the prediction to its label.
    row = {"sku": None, "description": query}
    return sorted(((score(row, item), i) for i, item in candidates),
                  key=lambda x: x[0], reverse=True)


def choose(ranked):
    action = classify(ranked[0][0])
    if action == "accept" and len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
        return "review"
    return action


def query_result(ranked, positives, *, action=None):
    if action is None:
        action = choose(ranked)
    best, selected = ranked[0]
    unique = len(ranked) == 1 or best > ranked[1][0]
    correct = selected in positives
    rr = None
    if positives:
        best_true = max(s for s, i in ranked if i in positives)
        # Break ties conservatively: every tied negative precedes the first positive.
        rr = 1 / (1 + sum(i not in positives and s >= best_true for s, i in ranked))
    return dict(action=action, top1=unique and correct, reciprocal_rank=rr,
                correct_accept=action == "accept" and correct,
                false_accept=action == "accept" and not correct)


def summarize(results):
    n = len(results)
    present = [x for x in results if x["reciprocal_rank"] is not None]
    absent = [x for x in results if x["reciprocal_rank"] is None]
    correct = sum(x["correct_accept"] for x in present)
    wrong = sum(x["false_accept"] for x in present)
    spurious = sum(x["false_accept"] for x in absent)
    actions = Counter(x["action"] for x in results)
    return dict(
        n=n, with_match=len(present), without_match=len(absent),
        unique_top1=ratio(sum(x["top1"] for x in present), len(present)),
        mrr=ratio(sum(x["reciprocal_rank"] for x in present), len(present)),
        correct_accept=correct, wrong_selection=wrong, spurious_accept=spurious,
        accepted_precision=ratio(correct, actions["accept"]),
        accepted_recall=ratio(correct, len(present)),
        no_match_false_accept_rate=ratio(spurious, len(absent)),
        actions=dict(actions), review_rate=ratio(actions["review"], n),
        latency=latency([x["elapsed"] for x in results]),
    )


def evaluate(pairs, titles, labels):
    graph = neighborhoods(pairs)
    items = {i: Item(description=titles[i], qty=1, unit_price=0) for i in graph}
    pair_counts = Counter()
    times = []
    for _ in range(100):
        predict("Product X1", "Product X1 Black")
    for a, b in sorted(pairs):
        value, elapsed = predict(titles[a], titles[b])
        times.append(elapsed)
        pair_counts[labels[a, b], classify(value) == "accept"] += 1
    pairwise = binary(*(pair_counts[k] for k in ((1, True), (0, True), (1, False), (0, False))))
    pairwise["latency"] = latency(times)

    groups = defaultdict(list)
    counts = Counter()
    for q, neighbors in graph.items():
        size = len(neighbors)
        counts[size] += 1
        if size < 2:
            continue
        candidates = [(i, items[i]) for i in neighbors]
        start = perf_counter_ns()
        ranked = rank(titles[q], candidates)
        elapsed = perf_counter_ns() - start
        positives = {i for i in neighbors if labels[min(i, q), max(i, q)]}
        entry = query_result(ranked, positives)
        entry["elapsed"] = elapsed
        groups["2-5" if size <= 5 else "6-10" if size <= 10 else "11+"].append(entry)
    return dict(pairwise=pairwise, queries=len(graph), singleton_queries=counts[1],
                max_candidates=max(counts), directed_edges=sum(map(len, graph.values())),
                ranking=summarize([r for rows in groups.values() for r in rows]),
                by_size={k: summarize(v) for k, v in groups.items()})
