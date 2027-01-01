"""Paired diagnostic on simulated invoice rows with the invoice SKU deliberately blank."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from services.compliance import engine
from services.compliance.matcher import Catalog, Matcher

from . import three_way
from .experiment import LOCAL
from .metrics import ratio


def run(doc, contract, catalog):
    # Preserve the original engine, inject capped scores by object identity in this
    # single-process offline check only. PO and invoice annotations never enter scoring.
    if catalog is None:
        return engine.reconcile(doc, contract)
    scores = {}
    for row in doc["line_items"]:
        ranked = catalog.rank(row)
        best, _ = catalog.best(row)
        top = ranked[0][0]
        for value, i in ranked:
            # Apply the same discount to all candidates to preserve rank and ties.
            adjusted = best if value == top else max(0., value - (top - best))
            scores[id(row), id(contract.line_items[i])] = adjusted
    with patch.object(engine, "score", lambda row, item: scores[id(row), id(item)]):
        return engine.reconcile(doc, contract)


def stress():
    artifact = LOCAL / "candidate.json"
    reference = json.loads((LOCAL / "experiment.json").read_bytes())
    if hashlib.sha256(artifact.read_bytes()).hexdigest() != reference["artifact_sha256"]:
        raise ValueError("Rerun the development experiment to restore the selected candidate")
    model = Matcher.load(artifact)
    results = {}
    for r, po, invoice, kind, line in three_way.records(Path("datasets/three_way_matching")):
        doc, contract = three_way.inputs(po, invoice)
        for row in doc["line_items"]:
            row["sku"] = None
        outputs = {"baseline": run(doc, contract, None),
                   "candidate": run(doc, contract, Catalog(model, contract.line_items))}
        truth = three_way.target(kind, line, r["strict_verdict"])
        if truth is None:
            continue
        expected, decision = truth
        for name, output in outputs.items():
            counts = results.setdefault(r["split"], {}).setdefault(name, Counter())
            predicted = {(x["code"], x["line"]) for x in output["discrepancies"]}
            tp, fp, fn = three_way.compare(expected, predicted)
            counts.update(dict(cases=1, tp=tp, fp=fp, fn=fn,
                               correct_decision=decision == output["decision"],
                               clean=not expected,
                               clean_blocked=not expected and output["decision"] != "PASS",
                               missed_block=bool(expected) and output["decision"] == "PASS",
                               exact_issues=expected == predicted))
    for split in results.values():
        for name, c in split.items():
            split[name] = dict(**c, precision=ratio(c["tp"], c["tp"] + c["fp"]),
                               recall=ratio(c["tp"], c["tp"] + c["fn"]),
                               f1=ratio(2*c["tp"], 2*c["tp"] + c["fp"] + c["fn"]),
                               decision_accuracy=ratio(c["correct_decision"], c["cases"]))
    return results


if __name__ == "__main__":
    result = json.dumps(stress(), indent=2, sort_keys=True)
    (LOCAL / "stress.json").write_text(result + "\n", encoding="utf8")
    print(result)
