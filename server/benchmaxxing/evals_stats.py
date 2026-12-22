"""The statistics behind the model evaluations, stdlib only: Wilson intervals, a group bootstrap, the exact McNemar test,
Holm adjustment and the provisional difficulty levels. Pure functions on numbers; no file or page knowledge."""
from decimal import ROUND_HALF_UP, Decimal
from math import comb, sqrt

Z = 1.96


def wilson(k, n, z=Z):
    """95% Wilson score interval for k successes in n, as fractions."""
    if n <= 0:
        raise ValueError("a score needs at least one task")
    p, z2 = k / n, z * z
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def bootstrap(sizes, vectors):
    """95% interval for a score when whole groups are resampled with replacement. `sizes` is the number of tasks in each
    group (all equal), `vectors` one list of solved counts per group for each system. The distribution of the resampled
    score is computed exactly, not drawn, so it has no sampling noise and needs no seed; the interval is its 2.5th to
    97.5th percentile. Returns one (low, high) per system, or None where the interval has no width (a perfect score, or
    the same share in every group)."""
    m = len(sizes)
    if m < 2:
        raise ValueError("a group bootstrap needs at least two groups")
    if len(set(sizes)) != 1:
        raise ValueError("a group bootstrap needs groups of equal size")
    total, out = m * sizes[0], []
    for v in vectors:
        pmf = [0.0] * (max(v) + 1)
        for a in v:
            pmf[a] += 1 / m
        dist = [1.0]
        for _ in range(m):
            nxt = [0.0] * (len(dist) + len(pmf) - 1)
            for i, x in enumerate(dist):
                for j, y in enumerate(pmf):
                    nxt[i + j] += x * y
            dist = nxt
        cum, edges = 0.0, []
        for t, x in enumerate(dist):
            cum += x
            for q in (0.025, 0.975):
                if len(edges) == (q == 0.975) and cum >= q - 1e-12:
                    edges.append(t)
        lo, hi = edges
        out.append((lo / total, hi / total) if lo < hi else None)
    return out


def mcnemar(a, b):
    """Exact two-sided McNemar p for `a` tasks only the first system solved and `b` only the second."""
    n = a + b
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(a, b) + 1)) / 2 ** n)


def holm(ps):
    """Holm step-down adjustment of a list of p values."""
    adj, run = [0.0] * len(ps), 0.0
    for rank, i in enumerate(sorted(range(len(ps)), key=lambda i: ps[i])):
        run = max(run, min(1.0, (len(ps) - rank) * ps[i]))
        adj[i] = run
    return adj


def p_text(p):
    """Three decimals below 0.1 and two above, halves rounded up. A p that would read 0.050 gets a fourth, so the text never
    hides which side of 0.05 it is on."""
    if p < 0.001:
        return "below 0.001"
    places = lambda d: str(Decimal(repr(p)).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP))
    if places(3) == "0.050":
        return places(4)
    return places(3) if p < 0.1 else places(2)


def levels(groups, systems):
    """Three provisional difficulty levels from groups of related tasks. `groups` is [(label, tasks)] in the order of the
    data file; `systems` is, for every system, the number it solved in each group. Groups are ranked by the share of
    attempts solved (ties keep file order); the two highest are Level 1, the two lowest Level 3, the rest Level 2. Each
    level also carries the range of its solved count when any one system is left out."""
    if len(groups) < 5:
        raise ValueError("difficulty levels need at least five groups")
    shares = [sum(s[i] for s in systems) / (len(systems) * g[1]) for i, g in enumerate(groups)]
    order = sorted(range(len(groups)), key=lambda i: -shares[i])
    parts = [order[:2], order[2:-2], order[-2:]]
    out = []
    for n, idx in enumerate(parts, 1):
        tasks = sum(groups[i][1] for i in idx)
        per = [sum(s[i] for i in idx) for s in systems]
        passes, attempts = sum(per), tasks * len(systems)
        reduced = tasks * (len(systems) - 1)
        omit = [passes - p for p in per]
        out.append({"level": n, "label": f"Level {n}", "groups": [groups[i][0] for i in sorted(idx)], "tasks": tasks,
                    "passes": passes, "attempts": attempts, "rate": passes / attempts, "omit_min": min(omit),
                    "omit_max": max(omit), "omit_attempts": reduced, "omit_low": min(omit) / reduced,
                    "omit_high": max(omit) / reduced})
    return out
