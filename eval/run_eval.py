"""Generate 30 labelled, single-row text PDFs and measure extraction + reconciliation."""

from collections import Counter
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from contracts.models import Contract
from samples.generate import invoice
from services.compliance.engine import reconcile
from services.ocr.extract import extract

CASES = [
    ("2", "19.99", "39.98", None),
    ("2", "21.00", "42.00", "PRICE_VARIANCE"),
    ("3", "19.99", "59.97", "QUANTITY_MISMATCH"),
    ("2", "19.99", "39.97", "ARITHMETIC_ERROR"),
    ("2", "50.00", "100.00", "OUT_OF_CONTRACT"),
    ("2", "19.9880", "39.98", "PAYMENT_TERMS_MISMATCH"),
    ("2", "19.9880", "39.98", "CURRENCY_MISMATCH"),
    ("2", "19.9880", "39.98", "TAX_RATE_MISMATCH"),
    ("2", "19.9880", "39.98", None),
    ("2", "19.9880", "39.98", "MISSING_NET_TERMS"),
]


def main(root):
    contract = Contract.model_validate_json(
        Path("contracts/v1/fixtures/sow_37451664_contract.json").read_bytes()
    )
    times = []
    errors = Counter()
    fields, labels = [set(), set()], [set(), set()]
    correct = 0
    for i in range(30):
        q, p, total, code = CASES[i % 10]
        desc = (
            "Lotto Runner XR42 Blue"
            if code == "OUT_OF_CONTRACT"
            else "PUMA Runner XR42 Blue"
        )
        currency = "EUR" if code == "CURRENCY_MISMATCH" else "USD"
        terms = {"PAYMENT_TERMS_MISMATCH": "Net 60", "MISSING_NET_TERMS": ""}.get(
            code, "Net 30"
        )
        tax = "0.10" if code == "TAX_RATE_MISMATCH" else "0.0909"
        gap = " " * (1 + i // 10 * 3)
        pdf = root / "input.pdf"
        pdf.write_bytes(invoice([gap.join([desc, q, p, total])], currency, terms, tax))
        start = perf_counter()
        doc = extract(pdf, root / "pages")
        result = reconcile(doc, contract)
        times.append(1000 * (perf_counter() - start))
        expected = {"invoice_number": "INV-1042", "currency": currency, "tax_rate": tax}
        if terms:
            expected["net_terms"] = terms
        expected.update(
            {
                "1.description": desc,
                "1.qty": q,
                "1.unit_price": p,
                "1.line_total": total,
            }
        )
        got = {k: v["value"] for k, v in doc["header"].items()}
        for n, row in enumerate(doc["line_items"], 1):
            got.update(
                {
                    f"{n}.{k}": row[k]
                    for k in ("description", "qty", "unit_price", "line_total")
                }
            )
        for bag, d in zip(fields, (expected, got)):
            bag.update((i, k, v) for k, v in d.items())
        for key in expected.keys() | got.keys():
            if got.get(key) != expected.get(key):
                errors["field." + key] += 1
        want = {code} if code else set()
        if p in ("19.99", "19.9880"):
            want.add("PRICE_VARIANCE")
        actual = {x["code"] for x in result["discrepancies"]}
        for bag, values in zip(labels, (want, actual)):
            bag.update((i, k) for k in values)
        errors.update(want ^ actual)
        decision = (
            "PASS"
            if not code
            else "REVIEW"
            if code
            in ("MISSING_NET_TERMS", "PAYMENT_TERMS_MISMATCH", "TAX_RATE_MISMATCH")
            else "REJECT"
        )
        correct += decision == result["decision"]
        if decision != result["decision"]:
            errors["decision." + decision] += 1
    for title, (a, b) in zip(("Field-level F1", "Discrepancy F1"), (fields, labels)):
        print(title, 2 * len(a & b) / (len(a) + len(b)))
    print("Reconciliation Accuracy", correct / len(times))
    print(
        "Latency (ms)",
        {
            f"p{p}": round(sorted(times)[ceil(len(times) * p / 100) - 1], 2)
            for p in (50, 95)
        },
    )
    print("Errors", dict(errors))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        main(Path(directory))
