from collections import defaultdict
from decimal import ROUND_HALF_UP
from decimal import Decimal as D

from rapidfuzz.fuzz import token_set_ratio

from contracts.models import CappedItem

from .product import attributes, core, missing_product, normalize


# Scores at the upper review boundary must never auto-approve a variant.
_REVIEW_SCORE = 82


def score(row, item):
    if missing_product(row, item):
        return 0
    if row.get("sku") and item.sku and row["sku"] != item.sku:
        return 0
    same_sku = bool(row.get("sku") and item.sku)
    a, b = normalize(row["description"]), normalize(item.description)
    if a == b and a:
        return 100
    actual, expected = attributes(a), attributes(b)
    # A matching identifier cannot override conflicting brand or model evidence.
    if any(x and y and x.isdisjoint(y) for x, y in zip(actual[:2], expected[:2])):
        return 0
    left, right = core(a), core(b)
    similarity = token_set_ratio(left, right) if left and right else 0
    if actual != expected:
        return _REVIEW_SCORE if same_sku else min(_REVIEW_SCORE, similarity)
    if same_sku and similarity <= _REVIEW_SCORE:
        return _REVIEW_SCORE
    return 100 if same_sku else similarity


def reconcile(doc, contract, review_min=0.62, accept_min=0.82):
    issues = []

    def add(code, expected, actual, ev, line=None, severity="Critical"):
        issues.append(
            {
                "code": code,
                "severity": severity,
                "expected": str(expected),
                "actual": str(actual),
                "evidence": ev,
                "line": line,
            }
        )

    for key, target in (
        ("currency", contract.currency),
        ("net_terms", contract.net_terms),
        ("tax_rate", contract.default_tax_rate),
    ):
        field = doc["header"].get(key)
        if not field:
            add("MISSING_" + key.upper(), target, "?", None, severity="Warning")
            continue
        value = field["value"]
        if key == "tax_rate":
            value = D(value).quantize(D(".0001"), rounding=ROUND_HALF_UP)
        if value != target:
            code = {
                "currency": "CURRENCY_MISMATCH",
                "tax_rate": "TAX_RATE_MISMATCH",
                "net_terms": "PAYMENT_TERMS_MISMATCH",
            }[key]
            add(
                code,
                target,
                value,
                field["evidence"],
                severity="Critical" if key == "currency" else "Warning",
            )
    if not doc["line_items"]:
        add("NO_ITEMS", ">=1", 0, None, severity="Warning")
    for ev in doc.get("uncertain", []):
        add(
            "UNPARSED_ROW",
            "description qty price total",
            ev["raw_text"],
            ev,
            severity="Warning",
        )
    quantities = defaultdict(lambda: D(0))
    last_line = {}
    by_sku = defaultdict(list)
    for index, item in enumerate(contract.line_items):
        if item.sku:
            by_sku[item.sku].append(index)

    for i, row in enumerate(doc["line_items"], 1):
        ev = row["evidence"]
        missing = next(
            (
                key
                for key in (
                    "description",
                    "qty",
                    "unit_price",
                    "line_total",
                    "gross_total",
                )
                if row.get(key) is None or not str(row[key]).strip()
            ),
            None,
        )
        if missing:
            add("MISSING_ITEM_INFO", missing, "?", ev, i)
            continue
        candidates = by_sku.get(row.get("sku"), range(len(contract.line_items)))
        eligible = []
        missing_fields = set()
        for j in candidates:
            field = missing_product(row, contract.line_items[j])
            if field:
                missing_fields.add(field)
            else:
                eligible.append(j)
        if not eligible:
            add(
                "MISSING_ITEM_INFO",
                " / ".join(sorted(missing_fields)),
                row["description"],
                ev,
                i,
            )
            continue
        qty, printed_price, total = (
            D(row[k]) for k in ("qty", "unit_price", "line_total")
        )
        calculated = (qty * printed_price).quantize(D(".01"), rounding=ROUND_HALF_UP)
        if calculated != total:
            add("ARITHMETIC_ERROR", calculated, total, ev, i)
        ranked = sorted(
            ((score(row, contract.line_items[j]), j) for j in eligible),
            key=lambda pair: pair[0],
            reverse=True,
        )
        best, index = ranked[0]
        item = contract.line_items[index]
        if best == 0 or best < review_min * 100:
            add("OUT_OF_CONTRACT", "UNMATCHED", row["description"], ev, i)
            continue
        if (
            best <= accept_min * 100
            or best == _REVIEW_SCORE
            or (len(ranked) > 1 and best == ranked[1][0])
        ):
            add(
                "LINE_MATCH_REVIEW",
                item.description,
                row["description"],
                ev,
                i,
                "Warning",
            )
            continue
        if qty <= 0:
            add("QUANTITY_MISMATCH", "> 0", qty, ev, i)
            continue
        quantities[index] += qty
        last_line[index] = (i, ev)
        gross = D(row["gross_total"])
        price = gross / qty
        # Compare totals directly so a repeating quotient never shifts the boundary.
        expected_total = item.unit_price * qty
        if (
            abs(gross - expected_total) * 100
            > expected_total * contract.allowed_variance_pct
        ):
            add("PRICE_VARIANCE", item.unit_price, price, ev, i)
        elif gross != expected_total:
            add("PRICE_VARIANCE", item.unit_price, price, ev, i, "Info")
    # Split deliveries are valid when their combined quantity matches the contract.
    for index, quantity in quantities.items():
        item = contract.line_items[index]
        if isinstance(item, CappedItem):
            if item.max_quantity is None or quantity <= item.max_quantity:
                continue
            expected = f"≤ {item.max_quantity}"
        else:
            if quantity == item.qty:
                continue
            expected = item.qty
        number, evidence = last_line[index]
        add("QUANTITY_MISMATCH", expected, quantity, evidence, number)

    decision = (
        "REJECT"
        if any(x["severity"] == "Critical" for x in issues)
        else "REVIEW"
        if any(x["severity"] == "Warning" for x in issues)
        else "PASS"
    )
    details = "\n".join(
        f"- Dòng {x['line'] or 'chung'} • {x['code']} ({x['actual']} → {x['expected']})"
        for x in issues
    )
    message = (
        "Vui lòng kiểm tra các mục sau theo hợp đồng "
        + contract.contract_id
        + "\n"
        + details
        if issues
        else "Chúng tôi đã đối chiếu hóa đơn và chưa phát hiện sai lệch."
    )
    return {
        "schema_version": "1.0",
        "decision": decision,
        "price_basis": "gross",
        "discrepancies": issues,
        "draft_email": "Kính gửi Quý đối tác,\n" + message + "\nTrân trọng.",
    }
