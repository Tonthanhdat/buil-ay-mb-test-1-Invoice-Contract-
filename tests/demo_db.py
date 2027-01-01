"""Run from the repository root with python -m tests.demo_db [--step]."""

import argparse
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from database import db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", action="store_true", help="Pause after each write")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    fixture = root / "contracts/v1/fixtures/mock_session_completed.json"
    result = json.loads(fixture.read_bytes())
    parent = root / "data/db-demo"
    parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=parent))
    print("SQLite:", folder / "app-v1.sqlite")

    def inspect(stage):
        print(f"\n{stage} | {db.get_status(sid)}")
        with db.database() as conn:
            for table in ("sessions", "extractions", "discrepancies", "reviews"):
                rows = [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]
                for row in rows:
                    if "body" in row:
                        row["body"] = json.loads(row["body"])
                print(table, json.dumps(rows, indent=2))
        if args.step:
            input("Refresh SQLite Viewer, then press Enter...")

    with patch.object(db, "ROOT", folder):
        db.init()
        sid = db.create_session(
            result["invoice_sha256"], result["contract_sha256"], result["pipeline_version"]
        )
        result["session_id"] = sid
        result["artifacts"]["pdf_pages_url"] = f"/sessions/{sid}/pages"
        review = {"schema_version": "1.0", "decision": "REVIEW", "note": "Check price"}
        payload = {"result": result, "review": review}
        (folder / "input.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        inspect("1. Create session")
        db.update_status(sid, "PROCESSING")
        inspect("2. Start processing")
        db.save_extraction(sid, result["extraction"])
        inspect("3. Save extraction")
        db.save_result(result)
        inspect("4. Save result")
        db.add_review(sid, review)
        inspect("5. Add review")
        report = db.get_report_data(sid)
        (folder / "output.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        history = report["reviews"]
        if report != dict(result, reviews=history):
            raise AssertionError("Report differs from input. Compare input.json and output.json")
        if len(history) != 1 or any(
            history[0][key] != review[key] for key in ("decision", "note")
        ):
            raise AssertionError("Review differs from input")
        print("PASS - Report and review match input.")
        print("Files:", folder)


if __name__ == "__main__":
    main()
