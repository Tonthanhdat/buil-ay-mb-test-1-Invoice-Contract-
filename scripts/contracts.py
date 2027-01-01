import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import TypeAdapter

from apps.api.main import app, folder, process
from contracts.models import Completed, Contract, Extraction, Job, SessionResponse
from db.db import database, init

base = Path("contracts/v1")
fixtures = base / "fixtures"
spec = Contract.model_validate_json(
    (fixtures / "sow_37451664_contract.json").read_bytes()
)
schemas = {
    "contract": Contract,
    "session_request": Job,
    "session_response": SessionResponse,
    "extraction": Extraction,
}


def dump(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def generate(root):
    import hashlib

    from apps.api.main import VERSION

    for name, model in schemas.items():
        dump(base / f"{name}.schema.json", TypeAdapter(model).json_schema())
    dump(base / "openapi.json", app.openapi())
    sid = "ses_20270101_abcd1234ef56"
    with patch("apps.api.main.ROOT", root), patch("db.db.ROOT", root):
        init()
        path = folder(sid)
        path.mkdir(parents=True)
        pdf = Path("samples/invoice.pdf").read_bytes()
        (path / "input.pdf").write_bytes(pdf)
        job = Job(
            schema_version="1.0",
            session_id=sid,
            file_uri=(path / "input.pdf").as_uri(),
            contract_json=spec,
            config={"dpi": 200, "match_review_min": 0.62, "match_accept_min": 0.82},
        )
        import time

        keys = {
            "invoice_sha256": hashlib.sha256(pdf).hexdigest(),
            "contract_sha256": hashlib.sha256(
                json.dumps(spec.model_dump(mode="json"), sort_keys=True).encode()
            ).hexdigest(),
            "pipeline_version": VERSION,
        }
        with database() as db:
            db.execute(
                "INSERT INTO sessions(id,status,invoice_sha256,contract_sha256,pipeline_version) "
                "VALUES (:sid,'QUEUED',:invoice_sha256,:contract_sha256,:pipeline_version)",
                dict(sid=sid, **keys),
            )
        process(job, time.perf_counter(), keys)
        payload = json.loads((path / "result.json").read_text(encoding="utf-8"))
        payload["latency_ms"] = {"ocr_ms": 50, "match_ms": 2, "total_ms": 55}
        dump(fixtures / "mock_ocr_output.json", payload["extraction"])
        dump(fixtures / "mock_session_completed.json", payload)
        for page in (path / "pages").glob("*.png"):
            (fixtures / page.name).write_bytes(page.read_bytes())


if __name__ == "__main__":
    if "--generate" in sys.argv:
        with TemporaryDirectory() as directory:
            generate(Path(directory))
    for name, model in schemas.items():
        assert (
            json.loads((base / f"{name}.schema.json").read_text(encoding="utf-8"))
            == TypeAdapter(model).json_schema()
        ), name
    assert (
        json.loads((base / "openapi.json").read_text(encoding="utf-8")) == app.openapi()
    ), "openapi"
    doc = Extraction.model_validate_json(
        (fixtures / "mock_ocr_output.json").read_bytes()
    )
    result = Completed.model_validate_json(
        (fixtures / "mock_session_completed.json").read_bytes()
    )
    assert result.extraction == doc and result.contract_id == spec.contract_id
    codes = json.loads((base / "error_codes.json").read_text(encoding="utf-8"))[
        "business"
    ]
    for issue in result.discrepancies:
        assert issue.severity in codes[issue.code]
    print("OK: v1 schemas, OpenAPI, 3 fixtures")
