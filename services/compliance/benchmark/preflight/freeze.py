"""Fail-closed manifest for supplementary benchmarks. No model fitting or predictions."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from contracts.models import Contract, Extraction

from .. import splits
from ..external import audit_external
from .cases import compliance, robustness


ROOT = Path(__file__).resolve().parent
LOCAL = splits.HERE / "local" / "preflight"
LOCK = ROOT / "manifest.json"
LOCK_SHA256 = "6f4ac912a06703601f8de40280fa1b81795d78d57ef8f1de3bff308ce503e02e"
SEED = "wdc-independent-clusters-v1"


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_once(path, data):
    with path.open("x", encoding="utf8") as output:
        output.write(json.dumps(data, indent=2, sort_keys=True) + "\n")


def verify(path, data):
    if json.loads(path.read_bytes()) != data:
        raise ValueError(f"Frozen benchmark drift: {path.name}")


def validation_cluster(cluster):
    return int(digest(f"{SEED}/{cluster}".encode()), 16) % 4 == 0


def linked_clusters(listings, titles, clusters):
    """Co-assign entire components of clusters connected by equal normalized titles."""
    parents, first = {}, {}

    def root(c):
        while parents[c] != c:
            parents[c] = parents[parents[c]]
            c = parents[c]
        return c

    for i in sorted(listings):
        c = clusters[i]
        parents.setdefault(c, c)
        other = first.setdefault(splits.title_key(titles[i]), c)
        a, b = root(c), root(other)
        parents[max(a, b)] = min(a, b)
    return {c: root(c) for c in parents}


def entity_split(pairs, clusters, select=validation_cluster):
    result = dict(train=set(), valid=set(), boundary=set())
    assignments = {clusters[i]: select(clusters[i]) for i in splits.ids(pairs)}
    for a, b in pairs:
        left, right = assignments[clusters[a]], assignments[clusters[b]]
        name = "boundary" if left != right else "valid" if left else "train"
        result[name].add((a, b))
    return result


def wdc_manifest(source, titles, clusters, labels):
    previous = json.loads((splits.HERE / "phase3_results.json").read_bytes())
    old, removed = splits.partition(source, titles, clusters)
    checks = splits.audit(source, old, removed, titles, clusters)
    checks["manifest"], _ = splits.manifest(old)
    if checks != previous["splits"]:
        raise ValueError("Historical WDC partition changed")
    external = audit_external(LOCAL.parent / "abt_buy", titles.values())
    if external != previous["external"]:
        raise ValueError("External reference changed")

    pool = old["train"] | old["valid"]
    groups = linked_clusters(splits.ids(pool), titles, clusters)
    parts = entity_split(pool, clusters, lambda c: validation_cluster(groups[c]))
    if sum(map(len, parts.values())) != len(pool) or set.union(*parts.values()) != pool:
        raise ValueError("Incomplete development accounting")
    train, valid = (splits.ids(parts[k]) for k in ("train", "valid"))
    overlap = {
        "pairs": len(parts["train"] & parts["valid"]),
        "listings": len(train & valid),
        "clusters": len({clusters[i] for i in train} & {clusters[i] for i in valid}),
        "titles": len({splits.title_key(titles[i]) for i in train}
                      & {splits.title_key(titles[i]) for i in valid}),
    }
    if any(overlap.values()) or any({labels[p] for p in parts[k]} != {0, 1}
                                    for k in ("train", "valid")):
        raise ValueError(f"Invalid entity split: {overlap}")
    manifest, indexes = splits.manifest(parts)
    for name, pairs in parts.items():
        listing_ids = splits.ids(pairs)
        manifest[name].update(
            clusters=len({clusters[i] for i in listing_ids}), listings=len(listing_ids),
            positives=sum(labels[p] for p in pairs),
            content=digest(encoded([(a, b, clusters[a], clusters[b], titles[a], titles[b],
                                     labels[a, b]) for a, b in sorted(pairs)])),
        )
    info = dict(source="WDC web product offers, benchmark labels", seed=SEED,
                pool=len(pool), parts=manifest, overlap=overlap, clusters=len(groups),
                linked_components=len(set(groups.values())),
                preserved={k: checks["manifest"][k] for k in ("gs", "holdout")},
                abt_buy=external["sha256"])
    return info, parts, indexes


def synthetic_manifest(cases, codes):
    keys, skus, names, unique = set(), set(), set(), set()
    scenarios, decisions = Counter(), Counter()
    inputs, truth = hashlib.sha256(), hashlib.sha256()
    covered = set()
    for case in cases:
        identity = (case.key, case.scenario)
        if identity in unique:
            raise ValueError("Duplicate case")
        unique.add(identity)
        keys.add(case.key)
        spec = Contract.model_validate(case.contract)
        doc = Extraction.model_validate(case.doc)
        if len({i.sku for i in spec.line_items}) != len(spec.line_items):
            raise ValueError("Synthetic catalog contains duplicate SKUs")
        skus.update(i.sku for i in spec.line_items)
        names.update(splits.title_key(i.description) for i in spec.line_items)
        for code, severity, line in case.issues:
            if severity not in codes[code] or (line is not None and not 1 <= line <= len(doc.line_items)):
                raise ValueError("Invalid v1 issue specification")
            covered.add(code)
        scenarios[case.scenario] += 1
        decisions[case.decision] += 1
        inputs.update(encoded([identity, case.contract, case.doc]) + b"\n")
        truth.update(encoded([identity, case.decision, case.issues, case.target]) + b"\n")
    return dict(source="synthetic v1", n=len(unique), base_cases=len(keys),
                scenarios=dict(scenarios), decisions=dict(decisions), codes=sorted(covered),
                inputs_sha256=inputs.hexdigest(), labels_sha256=truth.hexdigest()), (keys, skus, names)


def prepare():
    hashes = json.loads((splits.HERE / "baseline.json").read_bytes())["sha256"]
    for name in ("train.jsonl", "test.jsonl", "ground_truth.json"):
        if file_hash(Path("datasets/three_way_matching") / name) != hashes[name]:
            raise ValueError(f"Historical Three-Way source changed: {name}")
    source, titles, clusters, labels = splits.load_wdc(Path("datasets/wdc_products"))
    wdc, parts, indexes = wdc_manifest(source, titles, clusters, labels)
    codes_path = Path("contracts/v1/error_codes.json")
    codes = json.loads(codes_path.read_bytes())["business"]
    comp, robust = list(compliance()), list(robustness())
    compliance_info, c = synthetic_manifest(comp, codes)
    robust_info, r = synthetic_manifest(robust, codes)
    if (set(compliance_info["codes"]) != set(codes) or any(a & b for a, b in zip(c, r))
            or (c[2] | r[2]) & {splits.title_key(t) for t in titles.values()}):
        raise ValueError("Incomplete v1 coverage or overlapping synthetic catalogs")
    # Referenced data are used only to check provenance, not for prediction.
    history = json.loads(Path("datasets/three_way_matching/ground_truth.json").read_bytes())
    synthetic_names = c[2] | r[2]
    synthetic_skus = c[1] | r[1]
    for case in history["cases"]:
        docs = case["expected_extracted_data"]
        for role in ("purchase_order", "invoice"):
            for line in docs[role]["lines"]:
                if line["sku"] in synthetic_skus or splits.title_key(line["description"]) in synthetic_names:
                    raise ValueError("Synthetic identity overlaps historical data")
    files = [Path("contracts/models.py"), codes_path, *Path("contracts/v1").glob("*.schema.json"),
             Path("services/compliance/benchmark/baseline.json"),
             Path("services/compliance/benchmark/phase3_results.json"),
             Path("services/compliance/engine.py")]
    reference = {p.as_posix(): file_hash(p) for p in files}
    if reference["services/compliance/engine.py"] != hashes["engine.py"]:
        raise ValueError("Baseline engine changed")
    manifest = dict(protocol=1, source_sha256=hashes, reference=reference, wdc=wdc,
                    compliance=compliance_info, robustness=robust_info)
    return manifest, parts, indexes, titles, labels, comp, robust


def locked_inputs():
    if digest(LOCK.read_bytes().replace(b"\r\n", b"\n")) != LOCK_SHA256:
        raise ValueError("Manifest changed; evaluation stopped")
    manifest, parts, indexes, titles, labels, comp, robust = prepare()
    verify(LOCK, manifest)
    for name, value in indexes.items():
        if (LOCAL / f"{name}_pairs.csv").read_bytes() != value:
            raise ValueError(f"Local index changed: {name}")
    return parts, titles, labels, comp, robust


def subset(pairs, titles, labels):
    return sorted(pairs), {i: titles[i] for i in splits.ids(pairs)}, {p: labels[p] for p in pairs}


def training_only():
    """Future fitting entry point. Never expose validation, boundary or reserved examples."""
    parts, titles, labels, _, _ = locked_inputs()
    return subset(parts["train"], titles, labels)


def load_locked():
    parts, titles, labels, comp, robust = locked_inputs()
    return (*subset(parts["valid"], titles, labels), comp, robust)


def main():
    data, _, indexes, *_ = prepare()
    if LOCK.exists():
        verify(LOCK, data)
    else:
        write_once(LOCK, data)
    LOCAL.mkdir(parents=True, exist_ok=True)
    for name, content in indexes.items():
        path = LOCAL / f"{name}_pairs.csv"
        if path.exists() and path.read_bytes() != content:
            raise ValueError(f"Refusing to overwrite a changed index: {name}")
        if not path.exists():
            path.write_bytes(content)
    print("Manifest (LF)", digest(LOCK.read_bytes().replace(b"\r\n", b"\n")))
    print(data["wdc"]["parts"], data["wdc"]["overlap"])
    print("Synthetic cases", data["compliance"]["n"], data["robustness"]["n"])


if __name__ == "__main__":
    main()
