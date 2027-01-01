import re
from decimal import ROUND_HALF_UP
from decimal import Decimal as D

from rapidfuzz.fuzz import token_set_ratio


def attributes(text):
    text = text.lower()
    return [
        set(re.findall(pattern, text))
        for pattern in (
            r"\b(?:puma|lotto|nike|adidas)\b",
            r"\b[a-z]+-?\d+\w*\b",
            r"\b(?:size \d+|xs|s|m|l|xl)\b",
            r"\b(?:blue|red|white|black|green)\b",
        )
    ]


def score(row, item):
    if row["sku"] and item.sku:
        return int(row["sku"] == item.sku) * 100
    a, b = row["description"].lower(), item.description.lower()
    conflicts = [
        bool(x and y and x.isdisjoint(y)) for x, y in zip(attributes(a), attributes(b))
    ]
    if any(conflicts[:2]):
        return 0
    similarity = token_set_ratio(a, b)
    return (
        min(
            82,
            token_set_ratio(
                re.sub(
                    r"\b(blue|red|white|black|green|size \d+|xs|s|m|l|xl)\b", "", a
                ).strip(),
                re.sub(
                    r"\b(blue|red|white|black|green|size \d+|xs|s|m|l|xl)\b", "", b
                ).strip(),
            ),
        )
        if any(conflicts[2:])
        else similarity
    )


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
    for i, row in enumerate(doc["line_items"], 1):
        ev = row["evidence"]
        qty, price, total = (D(row[k]) for k in ("qty", "unit_price", "line_total"))
        calculated = (qty * price).quantize(D(".01"), rounding=ROUND_HALF_UP)
        if calculated != total:
            add("ARITHMETIC_ERROR", calculated, total, ev, i)
        ranked = sorted(
            ((score(row, x), x) for x in contract.line_items),
            key=lambda pair: pair[0],
            reverse=True,
        )
        best, item = ranked[0]
        if best < review_min * 100:
            add("OUT_OF_CONTRACT", "UNMATCHED", row["description"], ev, i)
            continue
        if best <= accept_min * 100 or (len(ranked) > 1 and best == ranked[1][0]):
            add(
                "LINE_MATCH_REVIEW",
                item.description,
                row["description"],
                ev,
                i,
                "Warning",
            )
            continue
        if qty != item.qty:
            add("QUANTITY_MISMATCH", item.qty, qty, ev, i)
        if (
            abs(price - item.unit_price) * 100
            > item.unit_price * contract.allowed_variance_pct
        ):
            add("PRICE_VARIANCE", item.unit_price, price, ev, i)
        elif price != item.unit_price:
            add("PRICE_VARIANCE", item.unit_price, price, ev, i, "Info")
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
        "discrepancies": issues,
        "draft_email": "Kính gửi Quý đối tác,\n" + message + "\nTrân trọng.",
    }
