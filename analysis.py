"""Run-level analyses. No campaign executables, traffic or model calls are needed."""
from collections import Counter
from math import comb
from statistics import fmean, median, stdev

from records import read_table, require

B = 100_000


def exact_u(x, y):
    """Mann-Whitney U and a two-sided permutation p, including tied observations.

    A dynamic program counts all labelled allocations by twice their rank sum.
    Double the smaller inclusive tail, capped at 1.
    """
    pool = x + y
    n, m = len(x), len(y)
    ranks = {v: 2 * sum(t < v for t in pool) + pool.count(v) + 1 for v in set(pool)}
    observed = sum(ranks[v] for v in x)
    ways = [Counter() for _ in range(n + 1)]
    ways[0][0] = 1
    for i, v in enumerate(pool):
        for k in range(min(i + 1, n), 0, -1):
            for total, count in ways[k-1].items():
                ways[k][total + ranks[v]] += count
    den = comb(n + m, n)
    require(sum(ways[n].values()) == den, 'Incomplete permutation distribution')
    lower = sum(w for r, w in ways[n].items() if r <= observed)
    upper = sum(w for r, w in ways[n].items() if r >= observed)
    return (observed - n * (n+1))/2, min(1.0, 2*min(lower, upper)/den)


def holm(rows):
    largest = 0.0
    for i, row in enumerate(sorted(rows, key=lambda r: r['p_raw'])):
        largest = max(largest, row['p_raw'] * (len(rows) - i))
        row['p_holm'] = min(largest, 1.0)


def bootstrap(x, y, seed, measure):
    import numpy as np
    rng = np.random.default_rng(seed)

    def resampled_means(values):
        a = np.asarray(values, dtype=float)
        return a[rng.integers(len(a), size=(B, len(a)))].mean(axis=1)

    a = resampled_means(x)
    if measure == 'paired_difference':
        dist = a
    else:
        b = resampled_means(y)
        dist = 100 * (1 - a / b) if measure == 'reduction_pct' else a - b
    return [float(v) for v in np.quantile(dist, [0.025, 0.975])]


def groups(table, metric, other):
    return [[float(r[metric]) for r in table if r['tool'] == name]
            for name in ('ChatFuMe', other)]


def describe(table, metric, other, subset):
    x, y = groups(table, metric, other)
    a, b = fmean(x), fmean(y)
    return dict(subset=subset, metric=metric, comparator=other, n_chat=len(x), n_other=len(y),
                mean_chat=a, mean_other=b, mean_diff=a-b, relative_change_pct=100*(a/b-1))


def compare(table, metric, other, seed, intervals):
    x, y = groups(table, metric, other)
    a, b = fmean(x), fmean(y)
    u, p = exact_u(x, y)
    usage = other == 'ChatAFL'
    lower = usage or metric == 'first_crash_s'
    probability = u/(len(x)*len(y))
    quantity = 'reduction_pct' if usage else 'mean_difference'
    low, high = bootstrap(x, y, seed, quantity) if intervals else (None, None)
    return dict(metric=metric, comparator=other, n_chat=len(x), n_other=len(y),
                mean_chat=a, sd_chat=stdev(x), mean_other=b, sd_other=stdev(y),
                quantity=quantity, estimate=100*(1-a/b) if usage else a-b,
                ci_low=low, ci_high=high, direction='lower' if lower else 'higher',
                A=1-probability if lower else probability, U=u, p_raw=p)


def analyze(intervals=False):
    one = read_table('rq1.csv')
    require(len(one) == 5 and sum(int(r['reported_observations']) for r in one) == 12,
            'RQ1 transcription differs')
    two = read_table('rq2.csv')
    for r in two:
        if r['total_cases']:
            require(int(r['total_cases']) >= int(r['unique_cases']) and
                    round(int(r['payload_bytes'])/int(r['total_cases']), 2) ==
                    float(r['avg_length_bytes']), 'RQ2 count/length mismatch')
        if r['lines_total']:
            # The archived reporter truncated the percentage to two decimals.
            pct = (10000*int(r['lines_covered']) // int(r['lines_total']))/100
            require(pct == float(r['coverage_pct']) and r['window'] == 'partial',
                    'RQ2 coverage mismatch')
        if r['first_crash_s']:
            require(r['status'] == 'crashed' and
                    abs(float(r['first_crash_s']) - float(r['elapsed_s'])) <= .000501,
                    'RQ2 time mismatch')

    def batch(key):
        return [r for r in two if r['experiment'] == key]

    metrics = ['total_cases', 'unique_cases', 'avg_length_bytes']
    comparisons, checks = [], []
    for metric in metrics:
        comparisons.append(compare(batch('fixed'), metric, 'FUME', 20261217, intervals))
        checks.append(describe(batch('buggy'), metric, 'FUME', 'preliminary'))
        checks.append(describe(batch('fixed'), metric, 'FUME', 'all_observed'))
        complete = [r for r in batch('fixed') if r['status'] == 'completed']
        checks.append(describe(complete, metric, 'FUME', 'completed_only'))
    cover = [r for r in batch('coverage') if r['table_run']]
    comparisons.append(compare(cover, 'coverage_pct', 'FUME', 20261227, intervals))
    comparisons.append(compare(batch('crash'), 'first_crash_s', 'FUME', 20261237, intervals))
    holm(comparisons)
    checks.append(describe(cover, 'coverage_pct', 'FUME', 'paper_partial'))
    checks.append(describe(batch('coverage'), 'coverage_pct', 'FUME', 'all_partial'))
    three = read_table('rq3.csv')
    for r in three:
        if r['match'] == 'unique_counts':
            count = sum(int(r[k]) for k in ('successful_calls', 'failed_calls', 'pending_calls'))
            require(count == int(r['calls']), 'RQ3 call count mismatch')
    usage = []
    for metric in ('reported_tokens', 'calls'):
        usage.append(compare(three, metric, 'ChatAFL', 20261206, intervals))
        linked = [r for r in three if r['match'] == 'unique_counts']
        ended = [r for r in linked if r['status'] == 'completed']
        complete = [r for r in ended if r['token_accounting_complete'] == 'True']
        for key, rows in [('paper', three), ('matched', linked), ('completed', ended),
                          ('completed_full_accounting', complete)]:
            checks.append(describe(rows, metric, 'ChatAFL', key))
    holm(usage)
    four = read_table('rq4.csv')
    require(len({r['block'] for r in four}) == len(four) == 10, 'RQ4 pairing changed')
    all_states = [int(r['all_states_first']) for r in four]
    selected = [int(r['select_states_second']) for r in four]
    diffs = [s-a for s, a in zip(selected, all_states)]
    wins, losses = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
    n = wins + losses
    p = min(1.0, 2*sum(comb(n, i) for i in range(min(wins, losses)+1)) / 2**n)
    low, high = bootstrap(diffs, None, 20261205, 'paired_difference') if intervals else (None, None)
    paired = dict(blocks=len(diffs), higher=wins, lower=losses, ties=len(diffs)-n,
                  mean_all=fmean(all_states), mean_selected=fmean(selected),
                  mean_difference=fmean(diffs), sd_difference=stdev(diffs),
                  median_difference=median(diffs), ci_low=low, ci_high=high, p_sign=p)
    return {'rq2': comparisons, 'rq3': usage, 'rq4': [paired], 'sensitivity': checks}
