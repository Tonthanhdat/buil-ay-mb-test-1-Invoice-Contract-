"""Lock the holdouts, then evaluate only WDC validation."""

import argparse
import hashlib
import json
from pathlib import Path

from .external import audit_external
from .ranking import evaluate
from .splits import HERE, audit, ids, load_wdc, manifest, partition


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", type=Path, default=Path("datasets"))
    parser.add_argument("--fetch-abt-buy", action="store_true",
                        help="Download missing pinned CSV files from pyJedAI")
    args = parser.parse_args()
    local = HERE / "local"
    local.mkdir(exist_ok=True)
    source, titles, clusters, labels = load_wdc(args.datasets / "wdc_products")
    splits, removed = partition(source, titles, clusters)
    checks = audit(source, splits, removed, titles, clusters)
    checks["manifest"], indexes = manifest(splits)
    external = audit_external(local / "abt_buy", titles.values(), args.fetch_abt_buy)
    lock = HERE / "phase3_results.json"
    files = (HERE.parent / "engine.py", Path("contracts/models.py"),
             Path("contracts/v1/error_codes.json"))
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    if lock.exists():
        previous = json.loads(lock.read_bytes())
        if previous["splits"] != checks or previous["external"] != external:
            raise ValueError("Frozen partition changed. Check the split protocol and dataset.")
        if previous["sha256"] != hashes:
            raise ValueError("Baseline engine or v1 contract changed. Run experiments separately.")
    for name, content in indexes.items():
        (local / f"{name}_pairs.csv").write_bytes(content)
    valid = splits["valid"]
    # Restrict both data and labels at the evaluator boundary.
    results = evaluate(valid, {i: titles[i] for i in ids(valid)}, {p: labels[p] for p in valid})
    report = dict(splits=checks, external=external, validation=results, sha256=hashes)
    output = local / "phase3_results.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(output)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
