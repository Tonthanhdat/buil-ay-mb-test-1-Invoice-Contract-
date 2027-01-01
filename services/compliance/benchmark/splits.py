"""Deterministic WDC development partitions. Never score the reserved pairs here."""

import gzip
import hashlib
import json
import unicodedata
from collections import Counter
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

from .wdc import product_text

HERE = Path(__file__).resolve().parent
SEED = "wdc-phase3-v1"


def title_key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def reserved(cluster):
    key = f"{SEED}:{cluster}".encode()
    return int.from_bytes(hashlib.sha256(key).digest(), "big") % 5 == 0


def pair_key(a, b):
    return (a, b) if a < b else (b, a)


def ids(pairs):
    return {i for pair in pairs for i in pair}


def title_pairs(pairs, keys):
    return {pair_key(keys[a], keys[b]) for a, b in pairs}


def partition(raw, titles, clusters):
    # Keep every historical test pair. Validation takes precedence over train.
    keys = {i: title_key(t) for i, t in titles.items()}
    source = {s: {pair_key(*p) for p in v} for s, v in raw.items()}
    gs = source["gs"]
    dev = (source["valid"] | source["train"]) - gs
    test_titles = {keys[i] for i in ids(gs)}
    test_pairs = title_pairs(gs, keys)
    reserved_ids = {i for i, c in clusters.items() if reserved(c)}
    holdout = {p for p in dev if all(i in reserved_ids and keys[i] not in test_titles
                                     for i in p)}
    holdout_titles = {keys[i] for i in ids(holdout)}
    clean, removed = set(), Counter()
    for pair in dev - holdout:
        a, b = pair
        if a in reserved_ids or b in reserved_ids:
            removed["reserved_boundary_or_seen_title"] += 1
        elif keys[a] in holdout_titles or keys[b] in holdout_titles:
            removed["holdout_title"] += 1
        elif pair_key(keys[a], keys[b]) in test_pairs:
            removed["gs_title_pair"] += 1
        else:
            clean.add(pair)
    valid = clean & source["valid"]
    valid_keys = title_pairs(valid, keys)
    train = {p for p in clean - valid if pair_key(keys[p[0]], keys[p[1]]) not in valid_keys}
    removed["valid_title_pair"] = len(clean - valid) - len(train)
    return dict(gs=gs, holdout=holdout, valid=valid, train=train), removed


def load_wdc(root):
    source = {"train": set(), "valid": set(), "gs": set()}
    titles, clusters, labels = {}, {}, {}
    hashes = json.loads((HERE / "baseline.json").read_bytes())["sha256"]
    for name in sorted(n for n in hashes if n.endswith("pair.zip")):
        archive = root / name
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != hashes[name]:
                raise ValueError(f"Dataset changed: {name}")
        with ZipFile(archive) as src:
            for member in sorted(src.namelist()):
                split = member.split("_")[1].split(".")[0]
                with src.open(member) as raw, gzip.open(raw) as rows:
                    for line in rows:
                        row = json.loads(line)
                        pair = pair_key(row["id_left"], row["id_right"])
                        source[split].add(pair)
                        if labels.setdefault(pair, row["label"]) != row["label"]:
                            raise ValueError("Conflicting pair label")
                        for side in ("left", "right"):
                            i = row["id_" + side]
                            title = product_text(row, side)
                            cluster = row["cluster_id_" + side]
                            if (title_key(titles.setdefault(i, title)) != title_key(title)
                                    or clusters.setdefault(i, cluster) != cluster):
                                raise ValueError(f"Conflicting listing {i}")
    return source, titles, clusters, labels


def audit(source, splits, removed, titles, clusters):
    keys = {i: title_key(t) for i, t in titles.items()}
    overlap = {}
    for a, b in combinations(splits, 2):
        left, right = splits[a], splits[b]
        common = dict(
            pairs=len(left & right),
            title_pairs=len(title_pairs(left, keys) & title_pairs(right, keys)),
            listings=len(ids(left) & ids(right)),
            titles=len({keys[i] for i in ids(left)} & {keys[i] for i in ids(right)}),
            clusters=len({clusters[i] for i in ids(left)} & {clusters[i] for i in ids(right)}),
        )
        if common["pairs"] or common["title_pairs"]:
            raise ValueError(f"Pair leakage: {a}, {b}")
        if "holdout" in (a, b) and (common["listings"] or common["titles"]
                                     or ("gs" not in (a, b) and common["clusters"])):
            raise ValueError(f"Holdout leakage: {a}, {b}")
        overlap[f"{a}_{b}"] = common
    raw_count = len(set.union(*source.values()))
    if (splits["gs"] != source["gs"] or not all(splits.values())
            or raw_count != sum(map(len, splits.values())) + sum(removed.values())):
        raise ValueError("Invalid split coverage")
    dev = source["train"] | source["valid"]
    return dict(seed=SEED, raw_unique=raw_count, raw_development=len(dev),
                raw_test_in_dev=len(source["gs"] & dev),
                raw_train_valid_overlap=len(source["train"] & source["valid"]),
                raw_train_valid_outside_test=len((source["train"] & source["valid"]) - source["gs"]),
                excluded=dict(removed), overlaps=overlap)


def manifest(splits):
    result = {}
    indexes = {}
    for name, pairs in splits.items():
        content = "".join(f"{a},{b}\n" for a, b in sorted(pairs)).encode("ascii")
        result[name] = dict(n=len(pairs), sha256=hashlib.sha256(content).hexdigest())
        if name in ("train", "valid"):
            indexes[name] = content
    return result, indexes
