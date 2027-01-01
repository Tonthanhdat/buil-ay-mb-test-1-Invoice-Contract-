"""Provision and audit the sealed pyJedAI Abt-Buy subset. No scorer import."""

import csv
import hashlib
import io
from urllib.request import urlopen

from .splits import title_key


REVISION = "eb446095f921af3207bbefd570cc65e818194419"
BASE = f"https://raw.githubusercontent.com/AI-team-UoA/pyJedAI/{REVISION}/data/ccer/D2/"
HASHES = {
    "abt.csv": "8370815f2beaeee938459397ef2343d99abf0a40506351ad8db9a70247e64a37",
    "buy.csv": "75ca7059f38587af57f1843cefcb9a8fe3ad14ae21855ab17593d03f0f02cd82",
    "gt.csv": "f78f39dc38609594fe9c8d0f7868a46e51c5684f0a1467b23f9c4a5af219ad7c",
}


def audit_external(root, wdc_titles, download=False):
    files = {}
    for name, digest in HASHES.items():
        path = root / name
        if path.exists():
            data = path.read_bytes()
        elif download:
            with urlopen(BASE + name, timeout=30) as response:
                data = response.read(1_000_000)
        else:
            raise FileNotFoundError(f"{name} missing. Use --fetch-abt-buy to provision.")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected external data: {name}")
        if not path.exists():
            root.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        files[name] = list(csv.DictReader(io.StringIO(data.decode("utf-8")), delimiter="|"))

    seen = {title_key(t) for t in wdc_titles}
    counts = {}
    mapping = files["gt.csv"]
    for key, name in (("D1", "abt.csv"), ("D2", "buy.csv")):
        rows = files[name]
        ids = {r["id"] for r in rows}
        if (len(ids) != len(rows) or len(rows) != len(mapping)
                or ids != {r[key] for r in mapping}
                or any(not r["name"].strip() for r in rows)):
            raise ValueError(f"Inconsistent external catalog: {name}")
        counts[name] = dict(n=len(rows), shared_wdc_titles=sum(
            title_key(r["name"]) in seen for r in rows))
    return dict(source=BASE, sha256=HASHES, catalogs=counts, links=len(mapping),
                candidate_pairs=len(files["abt.csv"]) * len(files["buy.csv"]),
                scored=False)
