"""Pure-Python + NumPy statistical analysis engine with assumption checks, effect sizes, CIs, and FDR.

Uses scipy.stats when available and numerical special-function fallbacks when absent.
Never treats missing/sentinel entries as 0 or skips assumption checks.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from scipy import stats as _scipy_stats  # type: ignore
except Exception:
    _scipy_stats = None

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "--", "---", "nd", "bdl", "missing", "."}
SENTINELS = {-999.0, -9999.0, 9999.0, 99999.0}


def _betacf(a: float, b: float, x: float) -> float:
    max_iter = 200
    eps = 3e-12
    fpmin = 1e-30
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def gammaincc(a: float, x: float) -> float:
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        ap = a
        summ = 1.0 / a
        delta = summ
        for _ in range(200):
            ap += 1.0
            delta *= x / ap
            summ += delta
            if abs(delta) < abs(summ) * 3e-12:
                break
        p = summ * math.exp(-x + a * math.log(x) - math.lgamma(a))
        return max(0.0, min(1.0, 1.0 - p))
    b = x + 1.0 - a
    c = 1.0 / 1e-30
    d = 1.0 / b
    h = d
    for i in range(1, 201):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-30:
            d = 1e-30
        c = b + an / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-12:
            break
    return max(0.0, min(1.0, math.exp(-x + a * math.log(x) - math.lgamma(a)) * h))


def normal_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def round_p(value: float | None) -> float | None:
    """Retain small probabilities instead of rounding them to a literal zero."""
    if value is None:
        return None
    return float(f"{max(0.0, min(1.0, float(value))):.12g}")


def t_p_two_sided(t_stat: float, df: float) -> float:
    if df <= 0 or math.isnan(t_stat):
        return 1.0
    if _scipy_stats is not None:
        return float(2.0 * _scipy_stats.t.sf(abs(t_stat), df))
    x = df / (df + t_stat * t_stat)
    return max(0.0, min(1.0, betainc(df / 2.0, 0.5, x)))


def t_crit_975(df: float) -> float:
    if df <= 0:
        return 1.96
    if _scipy_stats is not None:
        return float(_scipy_stats.t.ppf(0.975, df))
    lo, hi = 1.0, 20.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if t_p_two_sided(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def f_p_value(f_stat: float, df1: float, df2: float) -> float:
    if f_stat <= 0 or df1 <= 0 or df2 <= 0:
        return 1.0
    if _scipy_stats is not None:
        return float(_scipy_stats.f.sf(f_stat, df1, df2))
    x = df2 / (df2 + df1 * f_stat)
    return max(0.0, min(1.0, betainc(df2 / 2.0, df1 / 2.0, x)))


def chi2_p_value(x2: float, df: float) -> float:
    if x2 <= 0 or df <= 0:
        return 1.0
    if _scipy_stats is not None:
        return float(_scipy_stats.chi2.sf(x2, df))
    return gammaincc(df / 2.0, x2 / 2.0)


def _ranks(vals: Sequence[float]) -> List[float]:
    indexed = sorted(enumerate(vals), key=lambda x: x[1])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def _tie_correction(vals: Sequence[float]) -> float:
    counts = Counter(vals)
    n = len(vals)
    if n <= 1:
        return 1.0
    t_sum = sum(c ** 3 - c for c in counts.values() if c > 1)
    denom = n ** 3 - n
    return max(1e-12, 1.0 - t_sum / denom) if denom else 1.0


def adjust_p_values(records: List[Dict[str, Any]], p_key: str, prefix: str = "") -> None:
    """Add monotone Holm and BH adjusted p-values in place, ignoring missing p-values."""
    valid = [(idx, float(record[p_key])) for idx, record in enumerate(records) if record.get(p_key) is not None and math.isfinite(float(record[p_key]))]
    if not valid:
        return
    m = len(valid)
    order = sorted(valid, key=lambda item: (item[1], item[0]))
    running_holm = 0.0
    for rank, (idx, p_value) in enumerate(order):
        running_holm = max(running_holm, min(1.0, p_value * (m - rank)))
        records[idx][prefix + "p_holm"] = round_p(running_holm)
    running_bh = 1.0
    for reverse_rank in range(m - 1, -1, -1):
        idx, p_value = order[reverse_rank]
        running_bh = min(running_bh, min(1.0, p_value * m / (reverse_rank + 1)))
        records[idx][prefix + "p_fdr_bh"] = round_p(running_bh)
    for idx, _ in valid:
        records[idx][prefix + "multiplicity_family_size"] = m


def mann_whitney_exact_p(u1: float, n1: int, n2: int) -> float | None:
    """Exact two-sided U p-value for untied samples with at most 16 observations."""
    n = n1 + n2
    if n > 16 or n1 < 1 or n2 < 1 or abs(u1 - round(u1)) > 1e-9:
        return None
    observed = min(u1, n1 * n2 - u1)
    counts: Counter[int] = Counter()
    for selected in combinations(range(1, n + 1), n1):
        u = sum(selected) - n1 * (n1 + 1) // 2
        counts[u] += 1
    total = math.comb(n, n1)
    tail = sum(count for u, count in counts.items() if u <= observed + 1e-9)
    return min(1.0, 2.0 * tail / total)


def hodges_lehmann_shift(g1: Sequence[float], g2: Sequence[float]) -> Dict[str, Any]:
    """Median of all pairwise x-y differences, with deterministic percentile-bootstrap CI.

    The interval is an uncertainty estimate for the HL shift, not a probability
    statement about individual observations. A fixed seed makes it reproducible.
    """
    differences = sorted(a - b for a in g1 for b in g2)
    if not differences:
        return {"estimate": None, "ci95": None, "method": "undefined"}
    estimate = descriptive(differences)["median"]
    # Exact small-sample inversion is unnecessary for a location summary; a
    # deterministic nonparametric bootstrap also remains defined with ties.
    import random
    seed_material = f"{len(g1)}:{len(g2)}:{sum(g1):.12g}:{sum(g2):.12g}".encode("ascii")
    seed = int.from_bytes(__import__("hashlib").sha256(seed_material).digest()[:8], "big")
    rng = random.Random(seed)
    replicates = 1000 if len(differences) <= 10000 else 400
    boot: List[float] = []
    n1, n2 = len(g1), len(g2)
    for _ in range(replicates):
        b1 = [g1[rng.randrange(n1)] for _ in range(n1)]
        b2 = [g2[rng.randrange(n2)] for _ in range(n2)]
        pair_diffs = sorted(a - b for a in b1 for b in b2)
        m = len(pair_diffs)
        boot.append(pair_diffs[m // 2] if m % 2 else 0.5 * (pair_diffs[m // 2 - 1] + pair_diffs[m // 2]))
    boot.sort()
    return {
        "estimate": estimate,
        "ci95": [round(quantile_type7(boot, 0.025), 6), round(quantile_type7(boot, 0.975), 6)],
        "method": f"Hodges-Lehmann median pairwise difference; deterministic percentile bootstrap, {replicates} resamples, seed={seed}",
    }


def quantile_type7(sorted_vals: Sequence[float], probability: float) -> float:
    """Linear-interpolated sample quantile (Hyndman–Fan type 7)."""
    if not sorted_vals:
        raise ValueError("quantile of empty sequence")
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    position = (len(sorted_vals) - 1) * probability
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    fraction = position - lower
    return float(sorted_vals[lower] * (1.0 - fraction) + sorted_vals[upper] * fraction)


def descriptive(vals: Sequence[float]) -> Dict[str, Any]:
    n = len(vals)
    if n == 0:
        return {"n": 0}
    s = sorted(vals)
    mean = sum(s) / n
    var = sum((x - mean) ** 2 for x in s) / (n - 1) if n > 1 else 0.0
    sd = math.sqrt(max(0.0, var))
    se = sd / math.sqrt(n)
    med = s[n // 2] if n % 2 == 1 else 0.5 * (s[n // 2 - 1] + s[n // 2])
    q1 = quantile_type7(s, 0.25)
    q3 = quantile_type7(s, 0.75)
    m3 = sum((x - mean) ** 3 for x in s) / n
    m4 = sum((x - mean) ** 4 for x in s) / n
    m2 = sum((x - mean) ** 2 for x in s) / n
    skew = (m3 / (m2 ** 1.5)) if m2 > 0 else 0.0
    kurt_excess = (m4 / (m2 ** 2) - 3.0) if m2 > 0 else 0.0
    tc = t_crit_975(max(1, n - 1)) if n > 1 else 0.0
    return {
        "n": n,
        "mean": round(mean, 6),
        "sd": round(sd, 6),
        "se": round(se, 6),
        "ci95_mean": [round(mean - tc * se, 6), round(mean + tc * se, 6)] if n > 1 else [round(mean, 6), round(mean, 6)],
        "median": round(med, 6),
        "q1": round(q1, 6),
        "q3": round(q3, 6),
        "iqr": round(q3 - q1, 6),
        "quartile_method": "Hyndman-Fan type 7 (linear interpolation)",
        "min": round(s[0], 6),
        "max": round(s[-1], 6),
        "skewness": round(skew, 4),
        "excess_kurtosis": round(kurt_excess, 4),
    }


def normality_check(vals: Sequence[float]) -> Dict[str, Any]:
    n = len(vals)
    if n < 3:
        return {"test": "insufficient_n", "p_value": None, "normal_assumed": False, "note": "n < 3"}
    if len(set(vals)) <= 1:
        return {"test": "zero_variance", "p_value": 0.0, "normal_assumed": False, "note": "constant values"}
    if _scipy_stats is not None and n <= 5000:
        stat, p = _scipy_stats.shapiro(vals)
        return {"test": "shapiro_wilk", "statistic": round(float(stat), 5), "p_value": round_p(float(p)), "normal_assumed": bool(p >= 0.05)}
    d = descriptive(vals)
    jb = (n / 6.0) * (d["skewness"] ** 2 + 0.25 * (d["excess_kurtosis"] ** 2))
    p = chi2_p_value(jb, 2.0)
    return {"test": "jarque_bera_fallback", "statistic": round(jb, 5), "p_value": round_p(p), "normal_assumed": bool(p >= 0.05 and n >= 8)}


def levene_median(groups: List[List[float]]) -> Dict[str, Any]:
    valid = [g for g in groups if len(g) >= 2]
    if len(valid) < 2:
        return {"test": "levene_median", "p_value": None, "equal_var": False}
    if all(len(set(g)) == 1 for g in valid):
        return {"test": "levene_median", "statistic": None, "p_value": None, "equal_var": False, "status": "undefined_zero_variance"}
    if _scipy_stats is not None:
        stat, p = _scipy_stats.levene(*valid, center="median")
        if not (math.isfinite(float(stat)) and math.isfinite(float(p))):
            return {"test": "levene_median", "statistic": None, "p_value": None, "equal_var": False, "status": "undefined_zero_variance"}
        return {"test": "levene_median", "statistic": round(float(stat), 5), "p_value": round_p(float(p)), "equal_var": bool(p >= 0.05)}
    z_groups = []
    for g in valid:
        sg = sorted(g)
        m = sg[len(sg) // 2] if len(sg) % 2 else 0.5 * (sg[len(sg) // 2 - 1] + sg[len(sg) // 2])
        z_groups.append([abs(x - m) for x in g])
    k = len(z_groups)
    n_tot = sum(len(g) for g in z_groups)
    grand = sum(sum(g) for g in z_groups) / n_tot
    ss_b = sum(len(g) * ((sum(g) / len(g) - grand) ** 2) for g in z_groups)
    ss_w = sum(sum((x - sum(g) / len(g)) ** 2 for x in g) for g in z_groups)
    if ss_w == 0:
        return {"test": "levene_median", "statistic": 0.0, "p_value": 1.0, "equal_var": True}
    f_stat = (ss_b / (k - 1)) / (ss_w / (n_tot - k))
    p = f_p_value(f_stat, k - 1, n_tot - k)
    return {"test": "levene_median", "statistic": round(f_stat, 5), "p_value": round_p(p), "equal_var": bool(p >= 0.05)}


def two_group_compare(g1: List[float], g2: List[float], name1: str, name2: str, include_hl: bool = True) -> Dict[str, Any]:
    d1, d2 = descriptive(g1), descriptive(g2)
    if len(g1) < 2 or len(g2) < 2:
        return {"groups": [name1, name2], "status": "insufficient_sample_size", "descriptives": {name1: d1, name2: d2}}
    norm1, norm2 = normality_check(g1), normality_check(g2)
    lev = levene_median([g1, g2])
    m1, m2 = d1["mean"], d2["mean"]
    v1, v2 = d1["sd"] ** 2, d2["sd"] ** 2
    n1, n2 = len(g1), len(g2)
    diff = m1 - m2
    s_pool = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / max(1, n1 + n2 - 2))
    cohen_d = (diff / s_pool) if s_pool > 0 else 0.0
    j_corr = 1.0 - (3.0 / max(1.0, 4.0 * (n1 + n2) - 9.0))
    hedges_g = cohen_d * j_corr
    hedges_var = (n1 + n2) / (n1 * n2) + hedges_g ** 2 / max(1e-12, 2.0 * (n1 + n2 - 2))
    hedges_se = math.sqrt(max(0.0, hedges_var))
    hedges_ci = [round(hedges_g - 1.96 * hedges_se, 4), round(hedges_g + 1.96 * hedges_se, 4)]

    # Welch t-test
    se_w = math.sqrt(v1 / n1 + v2 / n2)
    if se_w > 0:
        t_w = diff / se_w
        num = (v1 / n1 + v2 / n2) ** 2
        den = ((v1 / n1) ** 2) / max(1, n1 - 1) + ((v2 / n2) ** 2) / max(1, n2 - 1)
        df_w = num / den if den > 0 else (n1 + n2 - 2)
        p_welch = t_p_two_sided(t_w, df_w)
        tc_w = t_crit_975(df_w)
        ci_diff = [round(diff - tc_w * se_w, 6), round(diff + tc_w * se_w, 6)]
    else:
        t_w, df_w, p_welch, ci_diff = 0.0, float(n1 + n2 - 2), 1.0, [round(diff, 6), round(diff, 6)]

    # Mann-Whitney U + Cliff's delta
    combined = g1 + g2
    rk = _ranks(combined)
    r1 = sum(rk[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    u = min(u1, u2)
    mu_u = n1 * n2 / 2.0
    tie_c = _tie_correction(combined)
    sig_u = math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12.0 * tie_c)
    centered_u = u1 - mu_u
    continuity = math.copysign(min(0.5, abs(centered_u)), centered_u) if centered_u else 0.0
    z_u = (centered_u - continuity) / sig_u if sig_u > 0 else 0.0
    exact_p = mann_whitney_exact_p(u1, n1, n2) if len(set(combined)) == len(combined) else None
    p_mwu = exact_p if exact_p is not None else 2.0 * (1.0 - normal_cdf(abs(z_u)))
    mw_method = "exact two-sided, no ties" if exact_p is not None else "two-sided normal approximation with tie and 0.5 continuity correction"
    cliffs_delta = (2.0 * u1 / (n1 * n2)) - 1.0

    use_param = bool(norm1["normal_assumed"] and norm2["normal_assumed"] and min(n1, n2) >= 5)
    primary = "welch_t_test" if use_param else "mann_whitney_u"
    p_primary = p_welch if use_param else p_mwu
    result = {
        "groups": [name1, name2],
        "descriptives": {name1: d1, name2: d2},
        "assumptions": {"normality": {name1: norm1, name2: norm2}, "homogeneity": lev},
        "selected_test": primary,
        "statistic": round(t_w if use_param else u1, 6),
        "df": round(df_w, 6) if use_param else None,
        "p_value": round_p(p_primary),
        "mean_diff": round(diff, 6),
        "ci95_mean_diff": ci_diff,
        "ci95_mean_diff_method": "Welch t confidence interval for the mean difference; retained as a sensitivity estimate when the rank-based test is primary",
        "effect_sizes": {
            "cohens_d": round(cohen_d, 4),
            "hedges_g": round(hedges_g, 4),
            "hedges_g_ci95": hedges_ci,
            "hedges_g_ci95_method": "normal approximation to the sampling distribution of Hedges g",
            "cliffs_delta": round(cliffs_delta, 4),
        },
        "sensitivity": {
            "welch_t": {"t": round(t_w, 4), "df": round(df_w, 2), "p": round_p(p_welch)},
            "mann_whitney_u": {"u": round(u1, 2), "u_min": round(u, 2), "u2": round(u2, 2), "z": round(z_u, 4), "p": round_p(p_mwu), "method": mw_method},
        },
        "interpretation": (f"Welch test compares mean {name1} minus {name2}; the mean difference and its 95% CI are the primary estimates." if use_param else "Mann-Whitney tests stochastic ordering/rank distributions, not generally a median difference; use the Hodges-Lehmann shift and Cliff delta for direction and magnitude."),
    }
    if not use_param and include_hl:
        result["hodges_lehmann_shift"] = hodges_lehmann_shift(g1, g2)
    return result


def welch_anova(groups: List[List[float]]) -> Dict[str, Any]:
    """Welch heteroscedastic one-way ANOVA for k independent groups."""
    k = len(groups)
    ns = [len(g) for g in groups]
    means = [sum(g) / len(g) for g in groups]
    variances = [sum((x - mean) ** 2 for x in g) / (n - 1) for g, mean, n in zip(groups, means, ns)]
    if k < 3 or min(ns) < 2 or min(variances) <= 0:
        return {"status": "not_applicable", "reason": "Welch ANOVA requires at least three groups, n>=2 and positive within-group variances."}
    weights = [n / var for n, var in zip(ns, variances)]
    weight_sum = sum(weights)
    weighted_mean = sum(w * mean for w, mean in zip(weights, means)) / weight_sum
    correction_terms = [(1.0 - w / weight_sum) ** 2 / (n - 1) for w, n in zip(weights, ns)]
    term = sum(correction_terms)
    if term <= 0:
        return {"status": "not_applicable", "reason": "Zero Welch degrees-of-freedom correction."}
    numerator = sum(w * (mean - weighted_mean) ** 2 for w, mean in zip(weights, means)) / (k - 1)
    denominator = 1.0 + 2.0 * (k - 2) * term / (k * k - 1)
    f_stat = numerator / denominator
    df2 = (k * k - 1) / (3.0 * term)
    return {"status": "ok", "F": round(f_stat, 6), "df1": k - 1, "df2": round(df2, 6), "p": round_p(f_p_value(f_stat, k - 1, df2))}


def multi_group_compare(groups: Dict[str, List[float]]) -> Dict[str, Any]:
    names = [k for k, v in groups.items() if len(v) >= 2]
    excluded_groups = {k: {"n": len(v), "reason": "fewer than two valid observations"} for k, v in groups.items() if len(v) < 2}
    if len(names) < 2:
        return {"status": "insufficient_groups", "excluded_groups": excluded_groups, "descriptives": {k: descriptive(v) for k, v in groups.items()}}
    if len(names) == 2:
        res = two_group_compare(groups[names[0]], groups[names[1]], names[0], names[1])
        res["analysis_type"] = "two_group"
        res["excluded_groups"] = excluded_groups
        return res

    vals_list = [groups[k] for k in names]
    norm = {k: normality_check(groups[k]) for k in names}
    lev = levene_median(vals_list)
    k = len(names)
    n_tot = sum(len(g) for g in vals_list)
    grand = sum(sum(g) for g in vals_list) / n_tot
    ss_b = sum(len(g) * ((sum(g) / len(g) - grand) ** 2) for g in vals_list)
    ss_w = sum(sum((x - sum(g) / len(g)) ** 2 for x in g) for g in vals_list)
    ss_t = ss_b + ss_w
    ms_b = ss_b / (k - 1)
    ms_w = ss_w / max(1, n_tot - k)
    f_stat = ms_b / ms_w if ms_w > 0 else 0.0
    p_anova = f_p_value(f_stat, k - 1, n_tot - k) if ms_w > 0 else 1.0
    eta2 = ss_b / ss_t if ss_t > 0 else 0.0
    omega2 = (ss_b - (k - 1) * ms_w) / (ss_t + ms_w) if ss_t + ms_w > 0 else 0.0

    # Kruskal-Wallis
    all_vals = [x for g in vals_list for x in g]
    rk = _ranks(all_vals)
    pos = 0
    h_sum = 0.0
    for g in vals_list:
        r_g = rk[pos: pos + len(g)]
        pos += len(g)
        r_mean = sum(r_g) / len(g)
        h_sum += len(g) * ((r_mean - (n_tot + 1) / 2.0) ** 2)
    h_raw = (12.0 / (n_tot * (n_tot + 1))) * h_sum
    h_corr = h_raw / _tie_correction(all_vals)
    p_kw = chi2_p_value(h_corr, k - 1)
    eps2 = (h_corr - k + 1) / max(1, n_tot - k)

    normal_all = all(v["normal_assumed"] for v in norm.values())
    use_param = normal_all
    welch = welch_anova(vals_list) if normal_all and not bool(lev.get("equal_var")) else {"status": "not_run"}
    if normal_all and bool(lev.get("equal_var")):
        selected, p_main = "one_way_anova", p_anova
    elif welch.get("status") == "ok":
        selected, p_main = "welch_anova", welch["p"]
    else:
        selected, p_main = "kruskal_wallis", p_kw

    # Pairwise post-hoc + Holm-Bonferroni & BH FDR
    pairs = []
    for i in range(k):
        for j in range(i + 1, k):
            cmp = two_group_compare(groups[names[i]], groups[names[j]], names[i], names[j], include_hl=False)
            p_raw = cmp["sensitivity"]["welch_t"]["p"] if use_param else cmp["sensitivity"]["mann_whitney_u"]["p"]
            pairs.append({
                "pair": f"{names[i]} vs {names[j]}",
                "mean_diff": cmp["mean_diff"],
                "hedges_g": cmp["effect_sizes"]["hedges_g"],
                "cliffs_delta": cmp["effect_sizes"]["cliffs_delta"],
                "p_raw": p_raw,
            })
    adjust_p_values(pairs, "p_raw")

    primary_statistic = f_stat if selected in {"one_way_anova", "welch_anova"} else h_corr
    if selected == "welch_anova":
        primary_statistic = welch["F"]
    primary_df = [k - 1, n_tot - k] if selected == "one_way_anova" else ([k - 1, welch["df2"]] if selected == "welch_anova" else k - 1)
    interpretation = {
        "one_way_anova": "One-way ANOVA compares group means under the estimated normality and homogeneous-variance conditions; eta squared is the unadjusted explained proportion and omega squared adjusts for the mean-square denominator.",
        "welch_anova": "Welch ANOVA compares group means without assuming equal variances. Pairwise Welch tests use Holm/BH correction; ordinary eta squared is retained only as a sensitivity description.",
        "kruskal_wallis": "Kruskal-Wallis compares rank distributions; a significant result does not by itself establish a median shift unless distribution shapes are comparable.",
    }[selected]
    if selected == "one_way_anova":
        primary_effects = {"eta_squared": round(eta2, 4), "omega_squared": round(omega2, 4)}
    elif selected == "welch_anova":
        primary_effects = {"eta_squared_sensitivity": round(eta2, 4)}
    else:
        primary_effects = {"epsilon_squared": round(max(0.0, eps2), 4)}
    return {
        "analysis_type": "multi_group",
        "groups": names,
        "excluded_groups": excluded_groups,
        "descriptives": {name: descriptive(groups[name]) for name in names},
        "assumptions": {"normality": norm, "homogeneity": lev},
        "selected_test": selected,
        "statistic": round(primary_statistic, 6),
        "df": primary_df,
        "p_value": round_p(p_main),
        "interpretation": interpretation,
        "effect_sizes": primary_effects,
        "sensitivity": {
            "one_way_anova": {"F": round(f_stat, 4), "df1": k - 1, "df2": n_tot - k, "p": round_p(p_anova)},
            "welch_anova": welch,
            "kruskal_wallis": {"H": round(h_corr, 4), "df": k - 1, "p": round_p(p_kw)},
        },
        "pairwise_posthoc": pairs,
    }


def correlation_analysis(x: List[float], y: List[float], x_name: str, y_name: str) -> Dict[str, Any]:
    n = len(x)
    if n < 3:
        return {"variables": [x_name, y_name], "n": n, "status": "insufficient_n"}
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    sxy = sum((x[i] - mx) * (y[i] - my) for i in range(n))
    if sxx <= 0 or syy <= 0:
        return {"variables": [x_name, y_name], "n": n, "status": "zero_variance"}
    r = max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))
    t_r = r * math.sqrt((n - 2) / max(1e-12, 1.0 - r * r))
    p_r = t_p_two_sided(t_r, n - 2) if abs(r) < 1.0 else 0.0
    if abs(r) < 0.999999 and n > 3:
        zr = 0.5 * math.log((1.0 + r) / (1.0 - r))
        se_z = 1.0 / math.sqrt(n - 3)
        ci_r = [round(math.tanh(zr - 1.96 * se_z), 4), round(math.tanh(zr + 1.96 * se_z), 4)]
    else:
        ci_r = [round(r, 4), round(r, 4)]
    rx, ry = _ranks(x), _ranks(y)
    mrx, mry = sum(rx) / n, sum(ry) / n
    srxx = sum((a - mrx) ** 2 for a in rx)
    sryy = sum((b - mry) ** 2 for b in ry)
    srxy = sum((rx[i] - mrx) * (ry[i] - mry) for i in range(n))
    rho = max(-1.0, min(1.0, srxy / math.sqrt(srxx * sryy))) if (srxx > 0 and sryy > 0) else 0.0
    t_rho = rho * math.sqrt((n - 2) / max(1e-12, 1.0 - rho * rho))
    p_rho = t_p_two_sided(t_rho, n - 2) if abs(rho) < 1.0 else 0.0
    slope = sxy / sxx
    intercept = my - slope * mx
    residual_ss = max(0.0, syy - slope * sxy)
    slope_se = math.sqrt((residual_ss / (n - 2)) / sxx)
    slope_tc = t_crit_975(n - 2)
    slope_ci = [round(slope - slope_tc * slope_se, 6), round(slope + slope_tc * slope_se, 6)]
    return {
        "variables": [x_name, y_name],
        "n": n,
        "pearson_r": round(r, 4),
        "pearson_ci95": ci_r,
        "pearson_p": round_p(p_r),
        "spearman_rho": round(rho, 4),
        "spearman_p": round_p(p_rho),
        "ols_slope": round(slope, 6),
        "ols_slope_ci95": slope_ci,
        "ols_slope_se": round(slope_se, 6),
        "ols_intercept": round(intercept, 6),
        "residual_df": n - 2,
        "r_squared": round(r * r, 4),
        "non_causal_note": "Association does not establish causation; check confounding and linearity.",
    }


def load_tabular(path: Path) -> Tuple[List[str], List[Dict[str, str]], Dict[str, Any]]:
    suf = path.suffix.lower()
    if suf in {".sqlite", ".db", ".sqlite3"}:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
            if not tables:
                return [], [], {"source": path.name, "error": "no tables"}
            cur = con.execute(f'SELECT * FROM "{tables[0]}"')
            cols = [d[0] for d in cur.description]
            rows = [{cols[i]: ("" if v is None else str(v)) for i, v in enumerate(row)} for row in cur.fetchall()]
            return cols, rows, {"source": path.name, "table": tables[0], "all_tables": tables}
        finally:
            con.close()
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    if suf == ".json":
        obj = json.loads(text)
        items = obj if isinstance(obj, list) else obj.get("rows") or obj.get("records") or obj.get("data") or []
        cols = list(dict.fromkeys(k for r in items if isinstance(r, dict) for k in r.keys()))
        rows = [{c: ("" if r.get(c) is None else str(r.get(c))) for c in cols} for r in items if isinstance(r, dict)]
        return cols, rows, {"source": path.name}
    delim = "\t" if suf == ".tsv" else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    all_rows = [r for r in reader if any(c.strip() for c in r)]
    if not all_rows:
        return [], [], {"source": path.name}
    cols = [c.strip() for c in all_rows[0]]
    rows = [{cols[i]: (r[i] if i < len(r) else "") for i in range(len(cols))} for r in all_rows[1:]]
    return cols, rows, {"source": path.name}


def parse_clean_float(raw: str) -> Optional[float]:
    s = raw.strip()
    if s.lower() in MISSING_TOKENS:
        return None
    try:
        v = float(s.replace(",", ""))
        if math.isnan(v) or math.isinf(v) or v in SENTINELS:
            return None
        return v
    except ValueError:
        return None


def analyze_table(
    cols: List[str],
    rows: List[Dict[str, str]],
    group_col: Optional[str] = None,
    value_col: Optional[str] = None,
) -> Dict[str, Any]:
    # Classify columns as numeric vs categorical
    num_cols: Dict[str, List[Optional[float]]] = {}
    cat_cols: Dict[str, List[Optional[str]]] = {}
    missing_summary: Dict[str, int] = {}
    for c in cols:
        parsed = [parse_clean_float(r.get(c, "")) for r in rows]
        non_empty = sum(1 for r in rows if r.get(c, "").strip().lower() not in MISSING_TOKENS)
        valid_num = sum(1 for v in parsed if v is not None)
        if non_empty > 0 and valid_num / non_empty >= 0.8 and not re.search(r"(?:^id$|_id$|^sample)", c, re.I):
            num_cols[c] = parsed
            missing_summary[c] = len(rows) - valid_num
        else:
            cat_cols[c] = [None if r.get(c, "").strip().lower() in MISSING_TOKENS else r.get(c, "").strip() for r in rows]
            missing_summary[c] = len(rows) - non_empty

    # Pick grouping column (categorical with 2..10 levels)
    gcol = group_col
    if not gcol:
        candidates = []
        for c, vals in cat_cols.items():
            uniq = {v for v in vals if v is not None}
            if 2 <= len(uniq) <= 10:
                candidates.append((len(uniq), c))
        if candidates:
            candidates.sort()
            gcol = candidates[0][1]

    if value_col and value_col in num_cols:
        target_nums = [value_col] if gcol else [value_col] + [c for c in num_cols if c != value_col]
    else:
        target_nums = list(num_cols.keys())
    overall_desc = {c: descriptive([v for v in num_cols[c] if v is not None]) for c in target_nums}

    group_comparisons: Dict[str, Any] = {}
    if gcol and gcol in cols:
        g_vals = [r.get(gcol, "").strip() for r in rows]
        for nc in target_nums:
            if nc == gcol:
                continue
            buckets: Dict[str, List[float]] = defaultdict(list)
            for gv, nv in zip(g_vals, num_cols[nc]):
                if gv.lower() not in MISSING_TOKENS and nv is not None:
                    buckets[gv].append(nv)
            if len(buckets) >= 2:
                group_comparisons[nc] = multi_group_compare(dict(buckets))

    outcome_records = [{"key": key, "p_value": value.get("p_value")} for key, value in group_comparisons.items()]
    adjust_p_values(outcome_records, "p_value", "across_outcomes_")
    for record in outcome_records:
        for key in ("across_outcomes_p_holm", "across_outcomes_p_fdr_bh", "across_outcomes_multiplicity_family_size"):
            if key in record:
                group_comparisons[record["key"]][key] = record[key]

    correlations: List[Dict[str, Any]] = []
    if value_col and value_col in num_cols and not gcol:
        correlation_indices = [(0, j) for j in range(1, len(target_nums))]
    else:
        correlation_indices = [(i, j) for i in range(len(target_nums)) for j in range(i + 1, len(target_nums))]
    for i, j in correlation_indices:
        c1, c2 = target_nums[i], target_nums[j]
        pairs = [(a, b) for a, b in zip(num_cols[c1], num_cols[c2]) if a is not None and b is not None]
        if len(pairs) >= 3:
            correlations.append(correlation_analysis([p[0] for p in pairs], [p[1] for p in pairs], c1, c2))

    adjust_p_values(correlations, "pearson_p", "pearson_")
    adjust_p_values(correlations, "spearman_p", "spearman_")

    return {
        "rows": len(rows),
        "numeric_columns": list(num_cols.keys()),
        "categorical_columns": list(cat_cols.keys()),
        "missing_counts_excluded_not_zeroed": missing_summary,
        "selected_group_column": gcol,
        "overall_descriptives": overall_desc,
        "group_comparisons": group_comparisons,
        "correlations": correlations,
    }
