"""Confusion counts and nearest-rank percentiles."""

from math import ceil


def ratio(n, d):
    return n / d if d else None


def prf(tp, fp, fn):
    return dict(tp=tp, fp=fp, fn=fn, precision=ratio(tp, tp + fp),
                recall=ratio(tp, tp + fn), f1=ratio(2 * tp, 2 * tp + fp + fn))


def binary(tp, fp, fn, tn):
    n = tp + fp + fn + tn
    return dict(**prf(tp, fp, fn), tn=tn, n=n, accuracy=ratio(tp + tn, n),
                false_match_rate=ratio(fp, fp + tn))


def latency(times_ns):
    if not times_ns:
        return None
    ordered = sorted(times_ns)
    return {f"p{p}_us": ordered[ceil(p * len(ordered) / 100) - 1] / 1000
            for p in (50, 95)}
