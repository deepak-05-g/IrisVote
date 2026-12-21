from collections import Counter, defaultdict
from time import perf_counter

from app.iris_engine.matching import compare_iris_templates, IncompatibleTemplateError
from app.iris_engine.processing import decode_image, process_decoded_iris_image, IrisProcessingError

from .metrics import pair_metrics, rate, uncertainty


def evaluate(rows, threshold, seed):
    gallery, probes = [], []
    failures, failures_by_role = Counter(), Counter()
    times = Counter()

    def timed(stage, fn, *args):
        start = perf_counter()
        try:
            return fn(*args)
        finally:
            times[stage] += (perf_counter() - start) * 1000

    for row in rows:
        if row.split != "test":
            continue
        result = gray = None
        try:
            gray = timed("decode", decode_image, row.data)
            result = timed("extraction", process_decoded_iris_image, gray)
        except IrisProcessingError as exc:
            failures[exc.code] += 1
            failures_by_role[row.role] += 1
        finally:
            if gray is not None:
                gray.fill(0)
        (gallery if row.role == "gallery" else probes).append((row, result))

    genuine, impostor = [], []
    counts = defaultdict(lambda: [[0, 0] for _ in range(4)])
    missed = Counter()
    planned = Counter()
    searches = Counter()
    for probe, query in probes:
        stats = counts[probe.subject]
        best = {}
        mated = False
        for item, enrolled in gallery:
            if item.eye != probe.eye:
                continue
            same = item.subject == probe.subject
            mated |= same
            planned["genuine" if same else "impostor"] += 1
            if query is None or enrolled is None:
                missed["acquisition"] += 1
                continue
            try:
                score = timed("comparison", compare_iris_templates, query.template, query.mask,
                              enrolled.template, enrolled.mask, query.width, query.height).distance
            except IncompatibleTemplateError:
                missed["insufficient_overlap"] += 1
                continue
            (genuine if same else impostor).append(score)
            pair = stats[1 if same else 0]
            pair[0] += int((score > threshold) if same else (score <= threshold))
            pair[1] += 1
            best[item.subject] = min(score, best.get(item.subject, 1.0))
        # Stable gallery order breaks equal-distance ties.
        winner = min(best, key=best.get) if best else None
        returned = winner if winner is not None and best[winner] <= threshold else None
        if not best:
            searches["unscored"] += 1
        kind = "mated" if mated else "nonmated"
        searches[kind] += 1
        error = int(returned != probe.subject if mated else returned is not None)
        searches[kind + "_errors"] += error
        stats[3 if mated else 2][0] += error
        stats[3 if mated else 2][1] += 1

    n = len(probes) + len(gallery)
    metrics = pair_metrics(genuine, impostor, threshold)
    metrics.update({
        "images": n, "processed": n - failures.total(),
        "processing_success_rate": 1 - failures.total() / n if n else None,
        "failure_codes": dict(failures), "failure_roles": dict(failures_by_role),
        "planned_pairs": dict(planned), "unscored_pairs": dict(missed),
        "gallery_captures": len(gallery), "gallery_subjects": len({r.subject for r, _ in gallery}),
        "probes": len(probes), "unscored_searches": searches["unscored"],
        "fpir": rate(searches["nonmated_errors"], searches["nonmated"]),
        "fnir_rank1": rate(searches["mated_errors"], searches["mated"]),
        "probe_bootstrap_95": uncertainty(counts, seed) if counts else {},
    })
    comparisons = len(genuine) + len(impostor) + missed["insufficient_overlap"]
    times["mean_comparison"] = times["comparison"] / comparisons if comparisons else None
    return metrics, dict(times)
