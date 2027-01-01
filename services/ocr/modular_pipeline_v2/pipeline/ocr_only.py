from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from .common import result_data, result_save, write_json


def _records(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert PaddleOCR's parallel text/box arrays to sorted line records."""
    res = data.get("res", data)
    texts = res.get("rec_texts", [])
    boxes = res.get("rec_polys", res.get("dt_polys", []))
    scores = res.get("rec_scores", [])
    rows = []
    for i, text in enumerate(texts):
        if i >= len(boxes) or not str(text).strip():
            continue
        points = boxes[i]
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
        rows.append({"text": str(text).strip(), "x": (min(xs) + max(xs)) / 2,
                     "y": (min(ys) + max(ys)) / 2,
                     "score": float(scores[i]) if i < len(scores) else None})
    return sorted(rows, key=lambda r: (r["y"], r["x"]))


def _number(text: str) -> float | None:
    text = re.sub(r"[$€£\s]", "", text).replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def invoice_json(data: dict[str, Any]) -> dict[str, Any]:
    """Extract fields from a common invoice layout using OCR text and box positions.

    This is a deterministic baseline parser, not a general document-understanding model.
    Missing or ambiguous values stay null.
    """
    rows = _records(data)
    texts = [r["text"] for r in rows]
    joined = "\n".join(texts)

    def capture(pattern: str) -> str | None:
        match = re.search(pattern, joined, re.I)
        return match.group(1).strip() if match else None

    invoice_id = capture(r"Invoice\s*(?:no\.?|number|#)\s*:?\s*([\w-]+)")
    issue_date = capture(r"(?:Date\s+of\s+issue|Issue\s+date)\s*:?\s*\n?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})")
    vendor_tax = capture(r"Tax\s*Id\s*:\s*([\w-]+)")
    tax_ids = re.findall(r"Tax\s*Id\s*:\s*([\w-]+)", joined, re.I)
    vendor_iban = capture(r"IBAN\s*:\s*([A-Z0-9]+)")

    # Seller and client blocks are located by their headings and separated by page half.
    seller_heading = next((r for r in rows if r["text"].lower().rstrip(":") == "seller"), None)
    client_heading = next((r for r in rows if r["text"].lower().rstrip(":") == "client"), None)
    vendor_name = client_name = None
    vendor_address = client_address = None
    if seller_heading:
        seller_lines = [r["text"] for r in rows if seller_heading["y"] < r["y"] < seller_heading["y"] + 300 and r["x"] < (client_heading["x"] if client_heading else float("inf")) and not re.search(r"Tax\s*Id|IBAN", r["text"], re.I)]
        if seller_lines:
            vendor_name, vendor_address = seller_lines[0], ", ".join(seller_lines[1:]) or None
    if client_heading:
        client_lines = [r["text"] for r in rows if client_heading["y"] < r["y"] < client_heading["y"] + 300 and r["x"] >= client_heading["x"] and not re.search(r"Tax\s*Id|IBAN", r["text"], re.I)]
        if client_lines:
            client_name, client_address = client_lines[0], ", ".join(client_lines[1:]) or None

    # Detect item rows from numbered entries. Boxes in the table are mapped to columns.
    anchors = [r for r in rows if re.fullmatch(r"\d+\.", r["text"]) ]
    items = []
    if anchors:
        x_max = max(r["x"] for r in rows) or 1
        summary_start = next((r["y"] for r in rows if r["text"].strip().lower() == "summary"), float("inf"))
        for idx, anchor in enumerate(anchors):
            bottom = (anchor["y"] + anchors[idx + 1]["y"]) / 2 if idx + 1 < len(anchors) else min(anchor["y"] + 170, summary_start - 5)
            band = [r for r in rows if anchor["y"] - 5 <= r["y"] < bottom]
            description_parts = [r["text"] for r in band if anchor["x"] + 25 < r["x"] < x_max * .40 and not re.fullmatch(r"\d+[.,]?\d*", r["text"])]
            cols: dict[str, list[tuple[float, str]]] = {k: [] for k in ("quantity", "unit", "unit_price", "net_amount", "tax_rate", "gross_amount")}
            for r in band:
                frac = r["x"] / x_max
                t = r["text"]
                if frac > .39 and frac < .53 and re.search(r"\d", t): cols["quantity"].append((r["x"], t))
                elif frac > .43 and frac < .55 and re.fullmatch(r"[A-Za-z]+", t): cols["unit"].append((r["x"], t))
                elif frac >= .55 and frac < .68 and re.search(r"\d", t): cols["unit_price"].append((r["x"], t))
                elif frac >= .68 and frac < .79 and re.search(r"\d", t): cols["net_amount"].append((r["x"], t))
                elif frac >= .79 and frac < .92 and re.search(r"%", t): cols["tax_rate"].append((r["x"], t))
                elif frac >= .92 and re.search(r"\d", t): cols["gross_amount"].append((r["x"], t))
            def first(key: str) -> str | None:
                values = cols[key]
                return min(values, key=lambda p: p[0])[1] if values else None
            tax_text = first("tax_rate")
            items.append({
                "line_number": int(anchor["text"].rstrip(".")),
                "description": " ".join(description_parts) or None,
                "sku": None,
                "quantity": _number(first("quantity") or ""),
                "unit": first("unit"),
                "unit_price": _number(first("unit_price") or ""),
                "discount_pct": None,
                "net_amount": _number(first("net_amount") or ""),
                "tax_rate": (_number(tax_text[:-1]) / 100 if tax_text else None),
                "gross_amount": _number(first("gross_amount") or ""),
            })

    summary_heading = next((r for r in rows if r["text"].strip().lower() == "summary"), None)
    summary_rows = [r["text"] for r in rows if summary_heading and summary_heading["y"] < r["y"] < summary_heading["y"] + 300]
    tax_rate = next((float(m.group(1)) / 100 for t in summary_rows if (m := re.search(r"(\d+(?:[.,]\d+)?)\s*%", t))), None)
    summary_values: dict[str, float] = {}
    total_y = next((r["y"] for r in rows if r["text"].strip().lower() == "total"), float("inf"))
    for r in rows:
        if not (summary_heading and summary_heading["y"] < r["y"] < total_y):
            continue
        if not re.fullmatch(r"\$?\s*\d[\d.,]*", r["text"]):
            continue
        frac = r["x"] / (max(row["x"] for row in rows) or 1)
        key = "net_amount" if .62 <= frac < .75 else "tax_amount" if .75 <= frac < .89 else "gross_amount" if frac >= .89 else None
        if key and key not in summary_values:
            summary_values[key] = _number(r["text"])

    currency = "USD" if "$" in joined else None
    return {
        "invoice_id": invoice_id,
        "issue_date": issue_date,
        "vendor_name": vendor_name,
        "vendor_address": vendor_address,
        "vendor_tax_id": tax_ids[0] if tax_ids else vendor_tax,
        "vendor_iban": vendor_iban,
        "client_name": client_name,
        "client_address": client_address,
        "client_tax_id": tax_ids[1] if len(tax_ids) > 1 else None,
        "currency": currency,
        "net_terms": None,
        "line_items": items,
        "summary": {
            "net_amount": summary_values.get("net_amount"),
            "tax_rate": tax_rate,
            "tax_amount": summary_values.get("tax_amount"),
            "gross_amount": summary_values.get("gross_amount"),
        },
    }


def run_ocr_image(image: Path, base: Path, args: Any, paddle_types: tuple[Any, ...]) -> dict[str, Any]:
    _, _, PaddleOCR, _ = paddle_types
    stages = base / "stages"
    input_dir = stages / "01_input"
    result_dir = stages / "02_ocr_flat" / "result_01"
    input_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)
    saved = input_dir / image.name
    if image.resolve() != saved.resolve():
        shutil.copy2(image, saved)
    model = PaddleOCR(device=args.device, use_doc_orientation_classify=False,
                      use_doc_unwarping=False, use_textline_orientation=False,
                      text_detection_model_name="PP-OCRv6_medium_det",
                      text_recognition_model_name="PP-OCRv6_medium_rec")
    results = list(model.predict(input=str(saved)))
    if not results:
        raise RuntimeError("PaddleOCR returned no results")
    raw = result_data(results[0])
    write_json(result_dir / "coordinate.json", raw)
    write_json(result_dir / "ocr.json", invoice_json(raw))
    result_save(results[0], "save_to_img", result_dir)
    result_save(results[0], "save_to_json", result_dir)
    return {
        "mode": "ocr",
        "source": str(image.resolve()),
        "device": args.device,
        "models": {"detector": "PP-OCRv6_medium_det", "recognizer": "PP-OCRv6_medium_rec"},
        "stages": [
            {"id": "01_input", "path": "stages/01_input"},
            {"id": "02_ocr_flat", "path": "stages/02_ocr_flat", "outputs": ["coordinate.json", "ocr.json"]},
        ],
        "result_count": len(results),
    }
