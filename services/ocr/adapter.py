"""Translate PP-OCRv6 pixel boxes into the invoice parser's page coordinates."""

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import pymupdf as fitz

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".local"


def paddle_pages(doc, dpi):
    indices = [page.number for page in doc if not page.get_text("words")]
    if not indices:
        return {}
    engine = os.getenv("INVOICE_OCR_ENGINE", "auto")
    if engine not in {"auto", "paddle", "tesseract"}:
        raise ValueError("INVOICE_OCR_ENGINE must be auto, paddle or tesseract")
    if engine == "tesseract":
        return {}
    python = Path(
        os.getenv("INVOICE_OCR_PYTHON", LOCAL / "runtime/bin/python")
    ).absolute()
    models = Path(
        os.getenv("INVOICE_OCR_MODELS", Path.home() / ".paddlex/official_models")
    ).absolute()
    ready = python.is_file() and all(
        (models / f"PP-OCRv6_medium_{kind}" / "inference.pdiparams").is_file()
        for kind in ("det", "rec")
    )
    if not ready:
        if engine == "auto":
            return {}
        raise FileNotFoundError(
            "Missing Paddle interpreter or PP-OCRv6_medium_det/rec. See services/ocr/README.md"
        )

    LOCAL.mkdir(exist_ok=True)
    env = dict(
        os.environ,
        HOME=str(LOCAL),
        OMP_NUM_THREADS="4",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="4",
        PADDLE_PDX_CACHE_HOME=str(LOCAL / "cache"),
        PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True",
        INVOICE_OCR_MODELS=str(models),
    )
    with TemporaryDirectory(dir=LOCAL) as tmp:
        env["TMPDIR"] = tmp
        folder = Path(tmp)
        sizes = {}
        for index in indices:
            pix = doc[index].get_pixmap(dpi=dpi, alpha=False)
            sizes[index] = (pix.width, pix.height)
            pix.save(folder / f"{index}.png")
            del pix
        try:
            subprocess.run(
                [str(python), "-B", str(ROOT / "paddle_runner.py"), tmp],
                cwd=folder,
                env=env,
                check=True,
                timeout=60 + 90 * len(indices),
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("PP-OCRv6 timeout") from exc
        return {
            i: pixel_words(doc[i], size, json.loads((folder / f"{i}.json").read_text()))
            for i, size in sizes.items()
        }


def pixel_words(page, size, records):
    width, height = size
    sx, sy = page.rect.width / width, page.rect.height / height
    words = []
    for record in records:
        if not record["box"] or not record["text"].strip():
            continue
        x0, y0, x1, y1 = record["box"]
        rect = fitz.Rect(x0 * sx, y0 * sy, x1 * sx, y1 * sy) & page.rect
        if not rect.is_empty:
            # lines() applies rotation once to all native and OCR word boxes.
            words.append((*tuple(rect * page.derotation_matrix), record["text"]))
    return words
