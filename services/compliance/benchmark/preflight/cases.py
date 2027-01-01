"""Synthetic v1 documents. Expected outcomes come from scenario specifications only."""

from dataclasses import dataclass
from decimal import Decimal as D
from hashlib import sha256
from random import Random


@dataclass(frozen=True)
class Case:
    key: str
    scenario: str
    contract: dict
    doc: dict
    decision: str
    issues: tuple
    target: int | None = None  # latent product index in robustness; never sent to reconcile


def opaque(namespace, i):
    return sha256(f"preflight-1/{namespace}/{i}".encode()).hexdigest()[:16]


def contract(key, items):
    return dict(schema_version="1.0", contract_id="SYN-" + key, currency="USD",
                net_terms="Net 30", allowed_variance_pct="2", default_tax_rate="0.08",
                line_items=items)


def evidence(text):
    return dict(page_number=1, bbox=[0., 0., 1., 1.], source="ocr", raw_text=text)


def document(lines, header=None, uncertain=False):
    values = dict(currency="USD", net_terms="Net 30", tax_rate="0.08") if header is None else header
    fields = {k: dict(value=v, evidence=evidence(v)) for k, v in values.items()}
    rows = []
    for line in lines:
        row = dict(line)
        row.setdefault("line_total", str(D(row["qty"]) * D(row["unit_price"])))
        row["evidence"] = evidence(" ".join(str(v) for v in row.values() if v is not None))
        rows.append(row)
    return dict(schema_version="1.0", page_count=1, header=fields, line_items=rows,
                uncertain=[evidence("???")] if uncertain else [])


# Explicit v1 oracle, independent of the engine's score, decisions and error precedence.
# A line of -1 denotes the invoice line targeted by this scenario.
SCENARIOS = {
    "clean": ("PASS", ()),
    "missing_sku_clean": ("PASS", ()),
    "price_at_upper_limit": ("PASS", (("PRICE_VARIANCE", "Info", -1),)),
    "price_at_lower_limit": ("PASS", (("PRICE_VARIANCE", "Info", -1),)),
    "price_above": ("REJECT", (("PRICE_VARIANCE", "Critical", -1),)),
    "price_below": ("REJECT", (("PRICE_VARIANCE", "Critical", -1),)),
    "over_quantity": ("REJECT", (("QUANTITY_MISMATCH", "Critical", -1),)),
    "under_quantity": ("REJECT", (("QUANTITY_MISMATCH", "Critical", -1),)),
    "unlisted": ("REJECT", (("OUT_OF_CONTRACT", "Critical", -1),)),
    "line_arithmetic": ("REJECT", (("ARITHMETIC_ERROR", "Critical", -1),)),
    "currency": ("REJECT", (("CURRENCY_MISMATCH", "Critical", None),)),
    "terms": ("REVIEW", (("PAYMENT_TERMS_MISMATCH", "Warning", None),)),
    "tax": ("REVIEW", (("TAX_RATE_MISMATCH", "Warning", None),)),
    "missing_currency": ("REVIEW", (("MISSING_CURRENCY", "Warning", None),)),
    "missing_net_terms": ("REVIEW", (("MISSING_NET_TERMS", "Warning", None),)),
    "missing_tax_rate": ("REVIEW", (("MISSING_TAX_RATE", "Warning", None),)),
    "empty": ("REVIEW", (("NO_ITEMS", "Warning", None),)),
    "uncertain": ("REVIEW", (("UNPARSED_ROW", "Warning", None),)),
    "ambiguous": ("REVIEW", (("LINE_MATCH_REVIEW", "Warning", -1),)),
    "mixed": ("REJECT", (("TAX_RATE_MISMATCH", "Warning", None),
                         ("QUANTITY_MISMATCH", "Critical", -1),
                         ("PRICE_VARIANCE", "Critical", -1))),
}


def compliance():
    """Fresh, independent catalog and contract per case, no WDC or Three-Way templates."""
    rng = Random(73517)
    names = ("Máy đóng gáy", "Bộ lưu điện", "Bàn phím", "Document scanner",
             "Label printer", "Receipt roll", "Két bảo mật", "Office chair")
    for n in range(24):
        for idx, (scenario, (decision, issues)) in enumerate(SCENARIOS.items()):
            key = opaque("compliance", n * len(SCENARIOS) + idx)
            items = [dict(sku=f"CP-{key}-{j}",
                          description=f"{rng.choice(names)} CX{rng.randrange(10000, 99999)}-{j}",
                          qty=str(rng.randrange(2, 50)), unit_price=str(rng.randrange(5, 501)))
                     for j in range(rng.randint(3, 8))]
            rng.shuffle(items)
            rows = [dict(item) for item in items]
            rng.shuffle(rows)
            pos = rng.randrange(len(rows))
            row = rows[pos]
            fields = dict(currency="USD", net_terms="Net 30", tax_rate="0.08")
            if scenario.startswith("price_") or scenario == "mixed":
                price = D(row["unit_price"])
                delta = price * D(".02")
                if scenario in ("price_above", "price_below", "mixed"):
                    delta += D(".01")
                if scenario in ("price_below", "price_at_lower_limit"):
                    delta = -delta
                row["unit_price"] = str(price + delta)
            if scenario in ("over_quantity", "under_quantity", "mixed"):
                row["qty"] = str(int(row["qty"]) + (-1 if scenario == "under_quantity" else 1))
            if scenario == "line_arithmetic":
                row["line_total"] = str(D(row["qty"]) * D(row["unit_price"]) + D(".01"))
            if scenario == "unlisted":
                row.update(sku="NEW-" + key, description="Shipping crate ZQ" + key)
            if scenario == "ambiguous":
                items.append(dict(row, sku="ALT-" + key))
                row["sku"] = None
            if scenario == "missing_sku_clean":
                row["sku"] = None
            elif scenario.startswith("missing_"):
                del fields[scenario.removeprefix("missing_")]
            if scenario in ("tax", "mixed"):
                fields["tax_rate"] = "0.10"
            if scenario == "terms":
                fields["net_terms"] = "Net 60"
            if scenario == "currency":
                fields["currency"] = "EUR"
            if scenario == "empty":
                rows = []
            expected = tuple((code, severity, pos + 1 if line == -1 else line)
                             for code, severity, line in issues)
            yield Case(key, scenario, contract(key, items),
                       document(rows, fields, scenario == "uncertain"), decision, expected)


# Full name, abbreviated form, distinguishing attribute. Each pair shares a model.
FAMILIES = (
    ("Portable Solid State Drive", "Ext SSD", ("512GB", "1TB")),
    ("Uninterruptible Power Supply", "UPS", ("750VA", "1500VA")),
    ("Wireless Network Adapter", "WLAN Adpt", ("2.4GHz", "5GHz")),
    ("Thermal Receipt Printer", "Thrm Rcpt Prn", ("58mm", "80mm")),
    ("Máy quét tài liệu", "MQ TL", ("30ppm", "60ppm")),
    ("Bộ nhớ máy tính", "RAM", ("8GB", "16GB")),
    ("Màn hình máy tính", "MH MT", ("24inch", "27inch")),
    ("Cáp mạng chống nhiễu", "Cáp STP", ("2m", "10m")),
)


def robustness():
    """Paired perturbations with a known latent line, including out-of-catalog queries."""
    rng = Random(63191)
    for n in range(240):
        key = opaque("robustness", n)
        full, short, variants = FAMILIES[n % len(FAMILIES)]
        prefix = rng.choice(("VK", "FD", "QT", "LM"))
        code = f"{prefix}{n+100}0"
        items = []
        for j in range(2 * (2 + n % 4)):
            model = code if j < 2 else f"{prefix}{n+100}{j // 2}"
            # Same-price variants expose silent mis-assignment despite PASS.
            price = 50 + n + (0 if n % 3 == 0 else j)
            items.append(dict(sku=f"RB-{key}-{j}", description=f"{full} {model} {variants[j%2]}",
                              qty="2", unit_price=str(price)))
        absent = n % 5 == 4
        source = dict(items[rng.randrange(2)])
        if absent:
            source.update(sku="NEW-" + key,
                          description=f"{full} {prefix}{n+100}9 {variants[0]}")
        rng.shuffle(items)
        target = None if absent else items.index(source)
        wrong = next(x["sku"] for x in items if x["sku"] != source["sku"])
        name = source["description"]
        base, attribute = name.rsplit(" ", 1)
        ocr = base[:-4] + {"1": "I", "2": "Z", "3": "B"}[base[-4]] + base[-3:] + " " + attribute
        changes = {
            "clean": {},
            "missing_sku": dict(sku=None),
            "wrong_unknown": dict(sku="ERR-" + key),
            "wrong_collision": dict(sku=wrong),
        }
        for mode, text in (("ocr", ocr), ("abbreviation", name.replace(full, short)),
                           ("missing_attributes", base)):
            if text == name:
                raise ValueError("Empty perturbation")
            changes[mode] = dict(sku=None, description=text)
            changes[mode + "_with_sku"] = dict(description=text)
        spec = contract(key, items)
        for mode, fields in changes.items():
            yield Case(key, mode, spec, document([dict(source, **fields)]),
                       "REJECT" if absent else "PASS",
                       (("OUT_OF_CONTRACT", "Critical", 1),) if absent else (), target)
