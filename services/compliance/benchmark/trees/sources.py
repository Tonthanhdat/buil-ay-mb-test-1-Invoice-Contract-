"""Register two external pair benchmarks without passing any record to a scorer."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from urllib.request import urlopen

from ...matcher import normalize
from ..preflight.freeze import LOCK_SHA256, digest, locked_inputs, verify, write_once
from ..splits import HERE

ROOT = Path(__file__).resolve().parent
LOCAL = HERE / "local"
REV = "52985564a93fb11308439516d3e17a033d43ec8f"
URL = f"https://raw.githubusercontent.com/megagonlabs/ditto/{REV}/data/er_magellan/Structured/"
SOURCES = {
    "Amazon-Google": (
        "84ef5f7747296990a3775d2c8774949e720df643106b1b447682265f41929b26",
        "baa53c43706e979441aaf653698bb477294b6fa16328fd272fcdc56ca040c094",
        "fb4a50692f296435d9ecd4b310acc1318ff7d6d1e13924f0b211d1f906dacbef"),
    "Walmart-Amazon": (
        "092fccd11c1cc1ffe54a702af276641218ce9506e6d60fb5a29a3c67d87892c3",
        "4b07b12d5eb411736da03385d7543a34c77e5d9d364c25d67e987ebabc58c92c",
        "85ee132c4e45073a4b5ab8168d5db8af3e354b7b46dae19fd111757c0a6a97f6"),
}


def read(name, fetch=False):
    folder = LOCAL / name.lower().replace("-", "_")
    rows = []
    for split, expected in zip(("train", "valid", "test"), SOURCES[name]):
        path = folder / (split + ".txt")
        if not path.exists() and fetch:
            with urlopen(URL + name + "/" + path.name, timeout=30) as stream:
                data = stream.read(4_000_000)
            if digest(data) != expected:
                raise ValueError("Unexpected download")
            folder.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        data = path.read_bytes()
        if digest(data) != expected:
            raise ValueError(f"{name} {split} changed")
        for line in data.decode().splitlines():
            left, right, y = line.split("\t")
            a, b = [x.split("COL title VAL", 1)[1].split(" COL ", 1)[0].strip()
                    for x in (left, right)]
            if y not in ("0", "1") or not a or not b:
                raise ValueError(f"Invalid record in {path.name}")
            rows.append((a, b, int(y)))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    fetch = parser.parse_args().fetch
    _, titles, _, comp, robust = locked_inputs()
    seen = {normalize(t) for t in titles.values()}
    for name in ("abt.csv", "buy.csv"):
        with (LOCAL / "abt_buy" / name).open(encoding="utf8") as f:
            seen.update(normalize(x["name"]) for x in csv.DictReader(f, delimiter="|"))
    seen.update(normalize(i["description"]) for case in comp + robust
                for i in case.contract["line_items"])
    report = dict(url=URL, wdc_lock=LOCK_SHA256, fields=["title"], splits=["train","valid","test"])
    for name in SOURCES:
        rows = read(name, fetch)
        keys = defaultdict(set)
        for a, b, label in rows:
            keys[normalize(a), normalize(b)].add(label)
        names = {x for pair in keys for x in pair}
        report[name] = dict(n=len(rows), positive=sum(y for _, _, y in rows),
                            unique_names=len(names), shared_titles=len(names & seen),
                            normalized_title_pairs=len(keys), conflicting_pairs=sum(
                                len(labels) > 1 for labels in keys.values()),
                            sha256=list(SOURCES[name]),
                            purpose="confirmation" if name == "Amazon-Google" else "reserved")
        seen.update(names)
    path = ROOT / "external_lock.json"
    if path.exists():
        verify(path, report)
    else:
        write_once(path, report)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
