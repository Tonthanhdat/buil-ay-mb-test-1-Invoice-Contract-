"""Three-Way strict PO vs invoice simulation, with annotation-only scoring."""

import json
from collections import Counter, defaultdict
from decimal import Decimal
from time import perf_counter_ns

from contracts.models import Contract, Extraction
from services.compliance.engine import reconcile

from .metrics import latency, prf, ratio


RULES = {
    "unit_price_hike": "PRICE_VARIANCE",
    "unapproved_over_shipment": "QUANTITY_MISMATCH",
    "unordered_line_item_on_invoice": "OUT_OF_CONTRACT",
}
DECISIONS = {"APPROVED": "PASS", "HOLD_PRICE_VARIANCE": "REVIEW",
             "HOLD_QUANTITY_VARIANCE": "REVIEW", "HOLD_UNORDERED_ITEM": "REVIEW"}
EXCLUDED = {
    "short_shipment_overbilled": "GRN quantity",
    "damaged_goods_billed": "GRN acceptance",
    "partial_delivery_properly_billed": "GRN and partial delivery policy",
    "duplicate_invoice_submission": "duplicate history",
    "missing_warehouse_receipt": "GRN presence",
    "wrong_po_reference": "invoice PO reference rule",
    "vendor_entity_mismatch": "vendor identity",
    "unapproved_freight_charge": "freight",
    "minor_freight_within_tolerance": "freight and total tolerance",
    "invoice_arithmetic_error": "invoice total, not line arithmetic",
}


def inputs(po, invoice):
    """Only document fields. No GRN, alternate names, notes, summaries or labels."""
    contract = Contract(
        schema_version="1.0", contract_id=po["po_number"], currency="USD",
        net_terms=po["payment_terms"], default_tax_rate=po["tax_rate"],
        allowed_variance_pct=0,
        line_items=[{k: line[k] for k in ("sku", "description", "qty", "unit_price")}
                    for line in po["lines"]],
    )
    evidence = dict(page_number=1, bbox=[0, 0, 1, 1], source="text_layer", raw_text="")
    header = {k: dict(value=str(value), evidence=evidence) for k, value in (
        ("currency", "USD"), ("net_terms", invoice["payment_terms"]),
        ("tax_rate", invoice["tax_rate"]))}
    rows = [
        dict(sku=line["sku"], description=line["description"], qty=str(line["qty"]),
             unit_price=str(line["unit_price"]), line_total=str(line["line_total"]),
             evidence=evidence)
        for line in invoice["lines"]
    ]
    doc = Extraction(schema_version="1.0", header=header, line_items=rows,
                     page_count=1, uncertain=[])
    return doc.model_dump(), contract


def target(kind, line, verdict):
    if kind in EXCLUDED:
        return None
    expected = set() if kind == "none" else {(RULES[kind], line)}
    return expected, DECISIONS[verdict]


def compare(expected, predicted):
    return len(expected & predicted), len(predicted - expected), len(expected - predicted)


def read(text):
    return json.loads(text, parse_float=Decimal)


def records(root):
    manifest = read((root / "ground_truth.json").read_bytes())
    cases = {c["case_id"]: c for c in manifest["cases"]}
    if len(cases) != len(manifest["cases"]) or len(cases) != manifest["generated_cases"]:
        raise ValueError("Invalid manifest case IDs or count")
    seen = set()
    for split in ("train", "test"):
        count = 0
        with (root / f"{split}.jsonl").open(encoding="utf-8") as stream:
            for row in stream:
                r = read(row)
                cid = r["case_id"]
                ref = cases[cid]
                docs = read(r["ground_truth_json"])
                issues = read(r["discrepancies_json"])
                kind = issues[0]["type"] if issues else "none"
                if (cid in seen or r["split"] != split or len(issues) > 1
                        or r["primary_discrepancy_type"] != kind
                        or any(r[k] != ref[k] for k in ("split", "scenario", "strict_verdict",
                                                       "tolerance_verdict", "discrepancy_category"))
                        or issues != ref["discrepancies"] or docs != ref["expected_extracted_data"]
                        or r["file_paths"] != [f["file_path"] for f in ref["files"]]):
                    raise ValueError(f"{cid}: inconsistent annotations")
                seen.add(cid)
                count += 1
                lines = docs["invoice"]["lines"]
                line = issues[0].get("line_no") if issues else None
                if (any(v["line_no"] != i for i, v in enumerate(lines, 1))
                        or (kind in RULES and line is None)
                        or (line is not None and (not 1 <= line <= len(lines)
                            or lines[line - 1]["sku"] != issues[0]["sku"]))):
                    raise ValueError(f"{cid}: invalid annotated line")
                yield r, docs["purchase_order"], docs["invoice"], kind, line
        if count != manifest[split + "_cases"]:
            raise ValueError(f"Unexpected {split} size")
    if seen != cases.keys():
        raise ValueError("Missing Three-Way cases")


def summarize(rows):
    tp = fp = fn = correct = binary_correct = 0
    times = []
    matrix = Counter()
    for expected, predicted, decision, actual, elapsed in rows:
        a, b, c = compare(expected, predicted)
        tp += a
        fp += b
        fn += c
        correct += decision == actual
        binary_correct += (decision == "PASS") == (actual == "PASS")
        matrix[f"{decision}->{actual}"] += 1
        times.append(elapsed)
    return dict(n=len(rows), **prf(tp, fp, fn), decision_accuracy=ratio(correct, len(rows)),
                pass_vs_block_accuracy=ratio(binary_correct, len(rows)),
                confusion=dict(matrix), latency=latency(times))


def evaluate(root, errors):
    report, groups = {}, defaultdict(lambda: defaultdict(list))
    counts, audit = defaultdict(Counter), Counter()
    for r, po, invoice, kind, line in records(root):
        split = r["split"]
        counts[split][kind] += 1
        audit["documents"] += len(r["file_paths"])
        audit["present"] += sum((root / p).is_file() for p in r["file_paths"])
        for role, data in (("invoice", invoice), ("po", po)):
            skus = [x["sku"] for x in data["lines"]]
            audit[role + "_lines"] += len(skus)
            audit[role + "_missing_skus"] += sum(not sku for sku in skus)
            audit[role + "_duplicate_skus"] += len(skus) - len(set(skus))
        # Run every case before eligibility/label lookup. Only compatible cases are scored.
        doc, contract = inputs(po, invoice)
        if not groups:
            for _ in range(100):
                reconcile(doc, contract)
        start = perf_counter_ns()
        result = reconcile(doc, contract)
        elapsed = perf_counter_ns() - start
        truth = target(kind, line, r["strict_verdict"])
        if truth is None:
            continue
        expected, decision = truth
        actual = result["decision"]
        predicted = {(v["code"], v["line"]) for v in result["discrepancies"]}
        entry = (expected, predicted, decision, actual, elapsed)
        groups[split][kind].append(entry)
        if expected != predicted or decision != actual:
            errors.write(json.dumps(dict(case_id=r["case_id"], split=split, kind=kind,
                expected=sorted(expected), predicted=sorted(predicted), decision=decision,
                actual=actual, severities=[x["severity"] for x in result["discrepancies"]])) + "\n")
    for split, group in groups.items():
        rows = [v for entries in group.values() for v in entries]
        total = sum(counts[split].values())
        by_rule = {}
        for code in RULES.values():
            # Include false alarms on other scenarios and on clean invoices.
            filtered = [({x for x in a if x[0] == code}, {x for x in b if x[0] == code}, d, p, t)
                        for a, b, d, p, t in rows]
            m = summarize(filtered)
            by_rule[code] = prf(m["tp"], m["fp"], m["fn"])
        report[split] = dict(total=total, coverage=ratio(len(rows), total),
                             counts=dict(counts[split]), overall=summarize(rows),
                             by_type={k: summarize(v) for k, v in group.items()},
                             by_rule=by_rule)
    return dict(mode="simulated_perfect_extraction_strict", audit=dict(audit),
                incompatible=EXCLUDED, splits=report)
