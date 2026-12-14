"""Descriptive statistics on independent generations, never on repeated API attempts."""
from collections import Counter
from itertools import combinations, product
import math
from statistics import fmean, stdev


def ratio(x, y):
    return x / y if y else None


def mean(xs):
    xs = list(xs)
    return fmean(xs) if xs else None


def jaccard(left, right):
    return ratio(len(left & right), len(left | right))


def within(xs):
    # An observation participates in many pairs. Delete a whole generation at a
    # time to estimate the standard error instead of treating pairs as IID.
    n = len(xs)
    incident = [0.] * n
    total = 0.
    count = 0
    for i, j in combinations(range(n), 2):
        score = jaccard(xs[i], xs[j])
        if score is None:
            raise ValueError("Both sets empty. Exclude unresolved models before comparing.")
        total += score
        incident[i] += score
        incident[j] += score
        count += 1
    se = None
    if n >= 3:
        leave_one = [(total - x) / (count - n + 1) for x in incident]
        se = stdev(leave_one) * (n - 1) / math.sqrt(n)
    return {"pairs": count, "jaccard": ratio(total, count), "jackknife_se": se}


def extracted(row):
    return (row.get("graph") or {}).get("status") == "extracted"


def states(row):
    return frozenset(row["selected"])


def edges(row):
    return frozenset(tuple(pair) for pair in row["graph"]["edges"])


def items(rows, metric):
    if metric == "state":
        return [states(r) for r in rows if r["selected"]]
    return [edges(r) for r in rows if extracted(r)]


def modal_share(xs):
    return max(Counter(xs).values()) / len(xs) if xs else None


def summarize(job, rows, planned, candidates):
    selected = items(rows, "state")
    graphs = [r for r in rows if extracted(r)]
    links = [edges(r) for r in graphs]
    signatures = [r["graph"]["signature"] for r in graphs]
    first = [states(r) for r in rows if r["first_selection_valid"]]
    within_subset = [jaccard(edges(a), edges(b)) for a, b in combinations(graphs, 2)
                     if states(a) == states(b)]
    first_valid = len(first)
    model_count = sum(r["graph"] is not None for r in rows)
    result = {k: job[k] for k in ("group", "protocol", "temperature", "seed")}
    result.update(
        planned=planned, finished=len(rows), first_selection_valid=first_valid,
        first_selection_valid_rate=ratio(first_valid, len(rows)),
        first_selection_jaccard=within(first)["jaccard"],
        valid_selections=len(selected), valid_selection_rate=ratio(len(selected), len(rows)),
        distinct_subsets=len(set(selected)), modal_subset_share=modal_share(selected),
        generated_models=model_count, extracted=len(graphs),
        extraction_rate=ratio(len(graphs), model_count), graph_yield=ratio(len(graphs), len(rows)),
        unresolved=model_count - len(graphs), distinct_topologies=len(set(signatures)),
        modal_topology_share=modal_share(signatures),
        distinct_code_texts=len({r["model_sha256"] for r in rows if "model_sha256" in r}),
        mean_graph_states=mean(len(r["graph"]["states"]) for r in graphs),
        mean_edges=mean(map(len, links)), same_subset_edge_pairs=len(within_subset),
        same_subset_edge_jaccard=mean(within_subset),
        same_subset_different_edges=sum(x < 1 for x in within_subset),
        graphs_with_extra_states=sum(bool(r["graph"]["outside_selection"]) for r in graphs),
        graphs_with_missing_states=sum(bool(r["graph"]["missing_from_graph"]) for r in graphs),
        graphs_with_unreachable_states=sum(bool(r["graph"]["unreachable"]) for r in graphs),
        failed_format=sum(r["status"] == "format_failed" for r in rows),
        retries=sum(r["retries"] for r in rows),
        transport_errors=sum(r["transport_errors"] for r in rows),
    )
    for label, sets in (("state", selected), ("edge", links)):
        result.update({label + "_" + k: v for k, v in within(sets).items()})
    rates = []
    for state in candidates:
        count = sum(state in s for s in selected)
        rates.append({"group": job["group"], "state": state, "count": count,
                      "valid_selections": len(selected), "frequency": ratio(count, len(selected))})
    return result, rates
