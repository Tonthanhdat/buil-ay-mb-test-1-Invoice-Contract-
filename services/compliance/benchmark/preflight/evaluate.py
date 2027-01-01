"""Read and verify the locked inputs before measuring the original v1 engine."""

import json
import platform
from collections import Counter, defaultdict
from importlib.metadata import version
from time import perf_counter_ns

from contracts.models import Contract, Extraction, Issue
from services.compliance import engine

from .. import ranking
from ..metrics import latency, prf, ratio
from .freeze import LOCK_SHA256, LOCAL, ROOT, load_locked, write_once


def discrepancy_counts(expected, actual):
    gold, pred = Counter(expected), Counter(actual)
    return (gold & pred).total(), (pred - gold).total(), (gold - pred).total()


def selection(scores):
    best = max(scores)
    return scores.index(best) if best > 82 and scores.count(best) == 1 else None


def predict(case, matching):
    doc = Extraction.model_validate(case.doc).model_dump()
    contract = Contract.model_validate(case.contract)
    start = perf_counter_ns()
    output = engine.reconcile(doc, contract)
    elapsed = perf_counter_ns() - start
    actual = [Issue.model_validate(x) for x in output["discrepancies"]]
    predicted = [(x.code, x.severity, x.line) for x in actual]
    selected = None
    if matching:
        # Independent diagnostic only. The second score call is outside the timer.
        selected = selection([engine.score(doc["line_items"][0], item)
                              for item in contract.line_items])
        unresolved = any(x.code in ("OUT_OF_CONTRACT", "LINE_MATCH_REVIEW") for x in actual)
        if (selected is None) != unresolved:
            raise ValueError("Selection diagnostic disagrees with reconcile")
    return predicted, output["decision"], elapsed, selected


def summarize(rows, matching):
    decisions, counts = Counter(), Counter()
    timings = []
    for case, (predicted, decision, elapsed, selected) in rows:
        tp, fp, fn = discrepancy_counts(case.issues, predicted)
        decisions[f"{case.decision}->{decision}"] += 1
        timings.append(elapsed)
        counts.update(tp=tp, fp=fp, fn=fn, exact=fp == fn == 0, correct=decision == case.decision)
        if matching:
            accepted = selected is not None
            present = case.target is not None
            wrong = accepted and selected != case.target
            counts.update(present=present, absent=not present,
                          correct_accept=accepted and selected == case.target,
                          wrong_selection=wrong and present, spurious_accept=wrong and not present,
                          silent_wrong_pass=wrong and decision == "PASS",
                          review=decision == "REVIEW", reject=decision == "REJECT")
    n = len(rows)
    result = dict(n=n, **prf(counts["tp"], counts["fp"], counts["fn"]),
                  exact_issues=counts["exact"], decision_accuracy=ratio(counts["correct"], n),
                  decisions=dict(decisions), latency=latency(timings))
    if matching:
        correct, wrong = counts["correct_accept"], counts["wrong_selection"]
        spurious = counts["spurious_accept"]
        result["matching"] = dict(
            present=counts["present"], absent=counts["absent"], correct_accept=correct,
            wrong_selection=wrong, spurious_accept=spurious,
            silent_wrong_pass=counts["silent_wrong_pass"],
            precision=ratio(correct, correct + wrong + spurious),
            recall=ratio(correct, counts["present"]),
            no_match_false_accept_rate=ratio(spurious, counts["absent"]),
            review=counts["review"], reject=counts["reject"])
    return result


def synthetic(cases, matching=False):
    grouped = defaultdict(list)
    rows = []
    for case in cases:
        row = (case, predict(case, matching))
        grouped[case.scenario].append(row)
        rows.append(row)
    result = dict(by_scenario={k: summarize(v, matching) for k, v in grouped.items()})
    if not matching:
        result["overall"] = summarize(rows, False)
        per_code = {}
        for code in sorted({i[0] for c in cases for i in c.issues}):
            totals = Counter()
            for case, (actual, _, _, _) in rows:
                tp, fp, fn = discrepancy_counts([x for x in case.issues if x[0] == code],
                                                [x for x in actual if x[0] == code])
                totals.update(tp=tp, fp=fp, fn=fn)
            per_code[code] = prf(**totals)
        result["by_code"] = per_code
    return result


def main():
    valid, titles, labels, comp, robust = load_locked()
    # Warm up without using any score to choose parameters.
    for _ in range(100):
        predict(robust[0], True)
    result = dict(manifest_sha256=LOCK_SHA256, python=platform.python_version(),
                  rapidfuzz=version("rapidfuzz"), pydantic=version("pydantic"),
                  wdc_validation=ranking.evaluate(valid, titles, labels),
                  synthetic_compliance=synthetic(comp),
                  synthetic_robustness=synthetic(robust, True))
    first = ROOT / "baseline.json"
    if not first.exists():
        write_once(first, result)
    output = LOCAL / "baseline.json"
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf8")
    print("Snapshot", first, "latest", output)
    print("WDC", result["wdc_validation"])
    print("Compliance", result["synthetic_compliance"]["overall"])
    for mode, values in result["synthetic_robustness"]["by_scenario"].items():
        print(mode, values["decision_accuracy"], values["matching"])


if __name__ == "__main__":
    main()
