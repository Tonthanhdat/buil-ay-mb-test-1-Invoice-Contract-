"""Run from the repo root with python -m services.ocr.check."""

from pathlib import Path
import json
import pymupdf
from contracts.models import Extraction
from .extract import extract


def main():
    folder = Path(__file__).parent / ".local/check"
    folder.mkdir(parents=True, exist_ok=True)
    sample = Path("samples/invoice.pdf")
    text = extract(sample, folder / "text")
    fixture = json.loads(Path("contracts/v1/fixtures/mock_ocr_output.json").read_text())
    assert text == fixture
    with pymupdf.open(sample) as source, pymupdf.open() as output:
        for page in source:
            image = page.get_pixmap(dpi=180).tobytes()
            dest = output.new_page(width=page.rect.width, height=page.rect.height)
            dest.insert_image(dest.rect, stream=image)
        (folder / "scan.pdf").write_bytes(output.tobytes(deflate=True))
    scan = Extraction.model_validate(extract(folder / "scan.pdf", folder / "scan"))
    (folder / "result.json").write_text(scan.model_dump_json(indent=2))
    assert [r.unit_price for r in scan.line_items] == ["19.9880", "36.00"], (
        scan.line_items
    )
    for number, row in enumerate(scan.line_items, 1):
        ev = row.evidence
        assert ev.source == "ocr" and ev.page_number == number
        x, y, r, b = ev.bbox
        assert 0 <= x < r <= 1 and 0 <= y < b <= 1
    print("OK: text fixture, 2 scanned pages, prices, evidence, contract v1")


if __name__ == "__main__":
    main()
