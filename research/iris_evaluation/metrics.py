from bisect import bisect_right
import numpy as np


def rate(errors, n):
    return {"errors": errors, "n": n, "rate": errors / n if n else None, "low_count": n < 30}


def pair_metrics(genuine, impostor, threshold):
    g, i = sorted(genuine), sorted(impostor)

    def rates(t):
        return rate(bisect_right(i, t), len(i)), rate(len(g) - bisect_right(g, t), len(g))

    def point(t):
        fmr, fnmr = rates(t)
        return {"threshold": t, "fmr": fmr["rate"], "fnmr": fnmr["rate"]}

    eer = None
    if g and i:
        # Linear interpolation of the empirical error crossing including tied scores.
        previous = (0., 1.)
        for t in sorted(set(g + i)):
            row = point(t)
            x, y = row["fmr"], row["fnmr"]
            if x >= y:
                a, b = previous
                eer = a + (x - a) * (b - a) / (b - a + x - y)
                break
            previous = x, y
    fmr, fnmr = rates(threshold)
    return {
        "fmr": fmr, "fnmr": fnmr, "eer_interpolated": eer,
        "thresholds": [point(t) for t in sorted({n / 100 for n in range(0, 51, 5)} | {threshold})],
        "histogram": {"edges": [n / 20 for n in range(21)],
                      "genuine": np.histogram(g, bins=20, range=(0, 1))[0].tolist(),
                      "impostor": np.histogram(i, bins=20, range=(0, 1))[0].tolist()},
    }


def uncertainty(subject_counts, seed):
    """Resample probe subjects as clusters, conditional on this fixed gallery."""
    rng = np.random.default_rng(seed)
    rows = np.array(list(subject_counts.values()))
    intervals = {}
    for j, key in enumerate(("fmr", "fnmr", "fpir", "fnir")):
        counts = rows[:, j, :]
        counts = counts[counts[:, 1] > 0]
        if len(counts) < 5:
            intervals[key] = None
            continue
        draws = [counts[rng.integers(len(counts), size=len(counts))].sum(axis=0) for _ in range(500)]
        intervals[key] = np.percentile([x / y for x, y in draws], [2.5, 97.5]).tolist()
    return intervals
