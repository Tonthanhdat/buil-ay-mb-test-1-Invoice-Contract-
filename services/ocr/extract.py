import os
import re
from decimal import Decimal

import pymupdf as fitz
from .adapter import paddle_pages

FIELDS = {
    "invoice_number": r"Invoice(?: No)?[: #]+([\w-]+)",
    "currency": r"Currency[: ]+([A-Z]{3})",
    "net_terms": r"(Net\s*\d+)",
    "tax_rate": r"Tax(?: Rate)?[: ]+(\d+(?:\.\d+)?%?)",
}
NUMBER = r"-?\d+(?:,\d{3})*(?:\.\d+)?"
ROW = re.compile(rf"(.+?)\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})$")


def grouped_lines(page, dpi, scanned=None):
    words = page.get_text("words")
    source = "text_layer" if words else "ocr"
    if scanned is not None:
        words = scanned
    elif not words:
        layer = page.get_textpage_ocr(
            full=True,
            dpi=dpi,
            language="eng",
            tessdata=os.getenv("TESSDATA_PREFIX", "data/tessdata"),
        )
        words = page.get_text("words", textpage=layer)
    groups = []
    for w in sorted(words, key=lambda w: w[1] + w[3]):
        y = (w[1] + w[3]) / 2
        if not groups or abs(y - groups[-1][0]) > (w[3] - w[1]) * 0.55:
            groups.append((y, []))
        groups[-1][1].append(w)
    for _, group in groups:
        group.sort(key=lambda w: w[0])
        raw = " ".join(w[4] for w in group)
        rect = fitz.Rect()
        for word in group:
            rect |= fitz.Rect(word[:4])
        rect = rect * page.rotation_matrix
        dims = [page.rect.width, page.rect.height] * 2
        yield (
            raw,
            {
                "page_number": page.number + 1,
                "source": source,
                "raw_text": raw,
                "bbox": [max(0, min(1, v / d)) for v, d in zip(rect, dims)],
            },
            group,
        )


def lines(page, dpi, scanned=None):
    for raw, evidence, _ in grouped_lines(page, dpi, scanned):
        yield raw, evidence


# In a net/VAT table the gross amount includes tax. Use net worth for qty × price.
_AMOUNT = r"-?(?:\d{1,3}(?:[., ]\d{3})+|\d+)(?:[.,]\d+)?"
_VAT_ROW = re.compile(
    rf"(?P<description>.+?)\s+(?P<qty>{_AMOUNT})\s+(?:[^\d\s]+\s+)?"
    rf"(?P<unit_price>{_AMOUNT})\s+(?P<line_total>{_AMOUNT})\s+"
    rf"(?P<vat>\d+(?:[.,]\d+)?)\s*%\s+(?P<gross_total>{_AMOUNT})$"
)


def decimal_text(text):
    text = text.replace(" ", "")
    if "," in text and "." in text:
        grouping = "." if text.rfind(",") > text.rfind(".") else ","
        text = text.replace(grouping, "")
    return text.replace(",", ".")


def parse_vat_table(records, items, uncertain, rates):
    """Consume the item table, leaving the existing plain invoice parser for other pages."""
    start = next(
        (
            i
            for i, (raw, _, _) in enumerate(records)
            if re.search(
                r"description\s+qty\b.*net price.*net worth.*vat.*gross", raw, re.I
            )
        ),
        None,
    )
    if start is None:
        return records
    _, _, headings = records[start]
    desc_x = next((w[0] for w in headings if w[4].casefold() == "description"), None)
    qty_x = next((w[0] for w in headings if w[4].casefold() == "qty"), None)
    pending = None
    for raw, ev, words in records[start + 1 :]:
        if re.match(r"^(summary|total|subtotal)\b", raw, re.I):
            break
        if raw.casefold() == "worth":
            continue
        if desc_x is not None and qty_x is not None:
            margin = (qty_x - desc_x) * 0.07
            cells = [w[4] for w in words if w[0] >= desc_x - margin]
            text = " ".join(cells)
            continuation = (
                desc_x - margin <= words[0][0] < qty_x and words[-1][2] <= qty_x
            )
        else:
            text = re.sub(r"^\d+[.)]\s+", "", raw)
            continuation = False
        match = _VAT_ROW.fullmatch(text)
        if match:
            desc = match["description"]
            sku = re.match(r"\[([^]]+)\]\s*", desc)
            pending = dict(
                description=desc[sku.end() :] if sku else desc,
                sku=sku[1] if sku else None,
                evidence=ev,
                **{
                    k: decimal_text(match[k])
                    for k in ("qty", "unit_price", "line_total", "gross_total")
                },
            )
            items.append(pending)
            rate = Decimal(decimal_text(match["vat"])) / 100
            pending["vat_rate"] = str(rate)
            rates.setdefault(rate, ev)
        elif pending and continuation:
            pending["description"] += " " + raw
            evidence = pending["evidence"]
            evidence["raw_text"] += "\n" + raw
            x, y, r, b = evidence["bbox"]
            x1, y1, r1, b1 = ev["bbox"]
            evidence["bbox"] = [min(x, x1), min(y, y1), max(r, r1), max(b, b1)]
        else:
            pending = None
            uncertain.append(ev)
    return records[:start]


def extract(pdf, pages, dpi=200):
    pages.mkdir(parents=True, exist_ok=True)
    header, items, uncertain = {}, [], []
    rates = {}
    with fitz.open(pdf) as doc:
        if doc.needs_pass or not 1 <= len(doc) <= 30:
            raise ValueError("PDF phải mở được và có từ 1 đến 30 trang")
        scans = paddle_pages(doc, dpi)
        for page in doc:
            scale = 1350 / max(page.rect.width, page.rect.height)
            page.get_pixmap(matrix=fitz.Matrix(scale, scale)).save(
                pages / f"{page.number + 1}.png"
            )
            records = list(grouped_lines(page, dpi, scans.get(page.number)))
            gross_column = False
            for raw, ev, _ in parse_vat_table(records, items, uncertain, rates):
                if re.search(r"\bqty\b.*\bunit price\b", raw, re.I):
                    gross_column = bool(
                        re.search(r"\bgross (?:worth|total)\s*$", raw, re.I)
                    )
                    continue
                for key, pattern in FIELDS.items():
                    match = re.search(pattern, raw, re.IGNORECASE)
                    if match:
                        value = match[1]
                        if key == "tax_rate" and value.endswith("%"):
                            value = str(Decimal(value[:-1]) / 100)
                        header[key] = {"value": value, "evidence": ev}
                row = ROW.fullmatch(raw)
                if row:
                    desc, qty, price, total = row.groups()
                    sku = re.match(r"\[([^]]+)\]\s*", desc)
                    items.append(
                        dict(
                            description=desc[sku.end() :] if sku else desc,
                            sku=sku[1] if sku else None,
                            evidence=ev,
                            **{
                                k: v.replace(",", "")
                                for k, v in zip(
                                    ("qty", "unit_price", "line_total"),
                                    (qty, price, total),
                                )
                            },
                        )
                    )
                    if gross_column:
                        items[-1]["gross_total"] = items[-1]["line_total"]
                elif len(re.findall(r"\d+\.\d+", raw)) >= 2:
                    uncertain.append(ev)
        for item in items:
            qty = Decimal(item["qty"])
            if qty > 0 and "gross_total" in item:
                gross_unit = Decimal(item["gross_total"]) / qty
                item["gross_unit_price"] = format(
                    gross_unit, ".2f" if gross_unit.as_tuple().exponent >= -2 else "f"
                )
        if len(rates) == 1 and "tax_rate" not in header:
            rate, evidence = next(iter(rates.items()))
            header["tax_rate"] = {"value": str(rate), "evidence": evidence}
        return {
            "schema_version": "1.0",
            "header": header,
            "line_items": items,
            "page_count": len(doc),
            "uncertain": uncertain,
        }
