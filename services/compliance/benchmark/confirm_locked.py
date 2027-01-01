"""Resume the locked confirmation with the reserved WDC partition, outside development."""

import json
from pathlib import Path

from . import confirmation as run
from . import splits
from .preflight.freeze import LOCK, encoded, file_hash, locked_inputs, subset, write_once
from .selection import LOCAL, ROOT


def main():
    if run.REPORT.exists():
        raise FileExistsError("Confirmation already recorded")
    model, lock_hash = run.load_frozen()
    _, _, _, comp, robust = locked_inputs()
    raw, titles, clusters, labels = splits.load_wdc(Path("datasets/wdc_products"))
    historical, _ = splits.partition(raw, titles, clusters)
    reserved = historical["holdout"]
    expected = json.loads(LOCK.read_bytes())["wdc"]["preserved"]["holdout"]
    if splits.manifest({"holdout": reserved})[0]["holdout"] != expected:
        raise ValueError("Reserved pair list differs from locked manifest")
    adapter = ROOT / "confirm_locked.py"
    metadata = dict(selection_sha256=lock_hash, adapter_sha256=file_hash(adapter),
                    holdout=expected)
    path = ROOT / "confirmation_input.json"
    if not path.exists():
        write_once(path, metadata)
    elif json.loads(path.read_bytes()) != metadata:
        raise ValueError("Confirmation adapter lock mismatch")
    results = dict(metadata, synthetic=run.diagnostics(model, comp, robust),
                   invoice_simulation=run.invoice_regression(model))
    results["wdc_holdout"] = run.wdc(model, *subset(reserved, titles, labels))
    (LOCAL / "partial.json").write_bytes(encoded(results))
    results["abt_buy"] = run.external(model)
    write_once(run.REPORT, results)
    print(run.REPORT)


if __name__ == "__main__":
    main()
