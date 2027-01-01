"""Run from the repository root. All outputs are local by default."""

import argparse
import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path

from . import three_way, wdc


HERE = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", type=Path, default=Path("datasets"))
    parser.add_argument("--simulate-three-way", action="store_true",
                        help="Use only PO/invoice fields from ground_truth_json as perfect OCR")
    args = parser.parse_args()
    wdc_root = args.datasets / "wdc_products"
    three_root = args.datasets / "three_way_matching"
    sources = sorted(wdc_root.glob("*pair.zip"))
    if args.simulate_three_way:
        sources.extend(three_root / n for n in ("ground_truth.json", "train.jsonl", "test.jsonl"))
    local = HERE / "local"
    local.mkdir(exist_ok=True)
    result = {
        "environment": dict(python=platform.python_version(), platform=platform.platform(),
                            cpu=platform.processor(), rapidfuzz=version("rapidfuzz"),
                            pydantic=version("pydantic")),
        "sha256": {p.name: digest(p) for p in [*sources, HERE.parent / "engine.py",
                                               Path("contracts/models.py")]},
        "protocol": dict(review_min=0.62, accept_min=0.82, warmup_calls=100,
                         latency="perf_counter_ns, nearest rank, engine only, single process",
                         wdc="title or description; score > 82; no SKU",
                         three_way="strict, USD, 0% variance; HOLD -> REVIEW"),
    }
    with (local / "wdc_errors.jsonl").open("w", encoding="utf-8") as errors:
        result["wdc"] = wdc.evaluate(wdc_root, errors)
    print("WDC unique", result["wdc"]["unique"])
    if args.simulate_three_way:
        with (local / "three_way_errors.jsonl").open("w", encoding="utf-8") as errors:
            result["three_way"] = three_way.evaluate(three_root, errors)
        print("Three-Way simulation", result["three_way"]["splits"]["test"]["overall"])
    output = local / ("baseline.json" if args.simulate_three_way else "wdc.json")
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
