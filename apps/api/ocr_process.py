"""Private stdin/stdout channel. Only server-generated session paths are accepted."""

import hashlib
import json
import sys

import pymupdf

from db.db import ROOT, database
from services.ocr.extract import extract


def inspect(raw):
    with pymupdf.open(stream=raw) as doc:
        if doc.needs_pass or not 1 <= len(doc) <= 30:
            raise ValueError("page limit")
        for page in doc:
            if (
                page.rect.is_empty
                or page.rect.get_area() * (200 / 72) ** 2 > 40_000_000
            ):
                raise ValueError("page size")
        return doc.is_pdf


if __name__ == "__main__":
    if sys.argv[1] == "inspect":
        try:
            print("pdf" if inspect(sys.stdin.buffer.read()) else "image")
        except Exception:
            sys.exit(2)
    else:
        request = json.load(sys.stdin.buffer)
        digest = hashlib.sha256(request["token"].encode()).hexdigest()
        with database() as db:
            grant = db.execute(
                "DELETE FROM ocr_grants WHERE token_hash=? AND session_id=? "
                "AND expires>=unixepoch() RETURNING filename",
                (digest, request["session_id"]),
            ).fetchone()
        if not grant or grant["filename"] not in {"input.pdf", "input.img"}:
            raise ValueError("Invalid grant")
        root = (ROOT / "sessions").resolve()
        path = (root / request["session_id"] / grant["filename"]).resolve()
        if path.parents[1] != root or path.as_uri() != request["uri"]:
            raise ValueError("Invalid scope")
        if path.suffix == ".img":
            with pymupdf.open(stream=path.read_bytes()) as img:
                path = path.with_suffix(".pdf")
                path.write_bytes(img.convert_to_pdf())
        result = extract(path, path.parent / "pages", request["dpi"])
        print(json.dumps(result))
