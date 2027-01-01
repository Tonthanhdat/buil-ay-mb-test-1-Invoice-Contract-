from pathlib import Path
from time import perf_counter
from urllib.parse import unquote, urlparse

import pymupdf

from contracts.models import Extraction, Job
from services.compliance.engine import reconcile
from services.ocr.extract import extract


def run(job: Job, change_status):
    path = Path(unquote(urlparse(job.file_uri).path))
    change_status("OCR_RUNNING")
    t = perf_counter()
    if path.suffix == ".img":
        with pymupdf.open(stream=path.read_bytes()) as img:
            path = path.with_suffix(".pdf")
            path.write_bytes(img.convert_to_pdf())
    doc = Extraction.model_validate(
        extract(path, path.parent / "pages", job.config.dpi)
    ).model_dump()
    mid = perf_counter()
    change_status("MATCHING_RUNNING")
    compliance = reconcile(
        doc, job.contract_json, job.config.match_review_min, job.config.match_accept_min
    )
    return {
        "schema_version": "1.0",
        "session_id": job.session_id,
        "extraction": doc,
        "compliance": compliance,
        "latency_ms": {
            "ocr_ms": round((mid - t) * 1000, 2),
            "match_ms": round((perf_counter() - mid) * 1000, 2),
        },
    }
