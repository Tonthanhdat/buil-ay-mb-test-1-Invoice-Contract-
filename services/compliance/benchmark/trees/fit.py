"""CPU-only out-of-fold negative mining within the training clusters."""

import math
from itertools import combinations_with_replacement

from ... import nonlinear, selective
from .. import splits
from ..preflight.freeze import digest, linked_clusters, locked_inputs, subset
from pathlib import Path


def fold_masks(pairs, buckets):
    """For each scored pair the pilot has seen neither endpoint cluster."""
    import numpy as np
    left = np.array([buckets[a] for a, _ in pairs])
    right = np.array([buckets[b] for _, b in pairs])
    for i, j in combinations_with_replacement(sorted(set(buckets.values())), 2):
        sample = ((left == i) & (right == j)) | ((left == j) & (right == i))
        if sample.any():
            unseen = (left != i) & (left != j) & (right != i) & (right != j)
            yield np.flatnonzero(unseen), np.flatnonzero(sample)


def mine(y, scores, fraction=.1):
    import numpy as np
    if not (0 < fraction < 1) or not np.isfinite(scores).all():
        raise ValueError("Invalid OOF scores or fraction")
    negative = np.flatnonzero(y == 0)
    order = np.argsort(-scores[negative], kind="stable")
    return negative[order[:math.ceil(fraction * len(negative))]]


def dataset():
    parts, titles, labels, _, _ = locked_inputs()
    train, names, y = subset(parts["train"], titles, labels)
    # Cluster IDs are used only for fold assignment and are not model inputs.
    _, _, clusters, _ = splits.load_wdc(Path("datasets/wdc_products"))
    linked = linked_clusters(names, names, clusters)
    buckets = {i: int(digest(f"hard-v1/{linked[clusters[i]]}".encode()), 16) % 4 for i in names}
    return (train, names, y, buckets), subset(parts["valid"], titles, labels)


def encode(pairs, names, labels):
    import numpy as np
    products = {i: selective.prepare(t) for i, t in names.items()}
    x = np.asarray([nonlinear.vector(products[a], products[b]) for a, b in pairs], dtype=np.float64)
    y = np.array([labels[p] for p in pairs], dtype=np.int32)
    return products, x, y


def fit(x, y, weights=None, rounds=90):
    import lightgbm as lgb
    data = lgb.Dataset(x, label=y, weight=weights)
    return lgb.train(dict(objective="binary", learning_rate=.07, num_leaves=15,
                          min_data_in_leaf=40, lambda_l2=2., max_depth=6,
                          deterministic=True, force_col_wise=True, num_threads=2,
                          seed=42, verbosity=-1), data, num_boost_round=rounds)


def mining(pairs, buckets, x, y):
    import numpy as np
    scores = np.full(len(y), np.nan)
    folds = []
    for train, test in fold_masks(pairs, buckets):
        if not np.isnan(scores[test]).all():
            raise ValueError("Repeated out-of-fold example")
        pilot = fit(x[train], y[train], rounds=55)
        scores[test] = pilot.predict(x[test], num_threads=2)
        folds.append([len(train), len(test)])
    hard = mine(y, scores)
    return hard, dict(folds=folds, negative_count=int((y == 0).sum()), hard_count=len(hard),
                      threshold=float(scores[hard].min()), hard_indices_sha256=digest(hard.astype("<i8").tobytes()))
