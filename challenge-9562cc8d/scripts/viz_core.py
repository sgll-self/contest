"""Scientific data visualization, chart selection, colorblind-safe encoding, and audit."""
from __future__ import annotations

import csv
import io
import json
import math
import re
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#000000", "#F0E442"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
LINESTYLES = ["-", "--", "-.", ":"]
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "--", "---", "nd", "bdl", "missing", "."}
SENTINELS = {-999.0, -9999.0, 9999.0, 99999.0}
SUPPORTED_CHARTS = {"box_jitter", "scatter_regression", "time_series", "category_bar", "correlation_heatmap"}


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
            rows = [{cols[i]: ("" if v is None else str(v)) for i, v in enumerate(r)} for r in cur.fetchall()]
            return cols, rows, {"source": path.name, "table": tables[0]}
        finally:
            con.close()
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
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
    if any(not c for c in cols) or len(set(cols)) != len(cols):
        raise ValueError("CSV/TSV header contains empty or duplicate fields; refusing ambiguous visualization input")
    rows = []
    for row_number, row in enumerate(all_rows[1:], 2):
        if len(row) > len(cols):
            raise ValueError(f"Delimited row {row_number} has more cells than the header; refusing to discard scientific values")
        rows.append({cols[i]: (row[i] if i < len(row) else "") for i in range(len(cols))})
    return cols, rows, {"source": path.name}


def parse_float(raw: str) -> Optional[float]:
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


T_CRITICAL_95 = {
    1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
    6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
    11: 2.2010, 12: 2.1788, 13: 2.1604, 14: 2.1448, 15: 2.1314,
    16: 2.1199, 17: 2.1098, 18: 2.1009, 19: 2.0930, 20: 2.0860,
    21: 2.0796, 22: 2.0739, 23: 2.0687, 24: 2.0639, 25: 2.0595,
    26: 2.0555, 27: 2.0518, 28: 2.0484, 29: 2.0452, 30: 2.0423,
    40: 2.0211, 60: 2.0003, 120: 1.9799,
}


def t_critical_95(df: int) -> tuple[float | None, str]:
    if df < 1:
        return None, "undefined for n<2"
    try:
        from scipy.stats import t as student_t  # type: ignore
        return float(student_t.ppf(0.975, df)), "Student t quantile (SciPy)"
    except Exception:
        if df <= 30:
            return T_CRITICAL_95[df], "Student t quantile (embedded reference table)"
        lower_df = max(key for key in T_CRITICAL_95 if key <= df) if any(key <= df for key in T_CRITICAL_95) else 120
        if df > 120:
            return 1.96, "normal approximation for df>120 without SciPy"
        return T_CRITICAL_95[lower_df], f"conservative embedded t value at df={lower_df} without SciPy"


def parse_time_value(raw: str) -> tuple[float | None, str | None]:
    numeric = parse_float(raw)
    if numeric is not None:
        return numeric, "numeric"
    value = raw.strip()
    if value.lower() in MISSING_TOKENS:
        return None, None
    try:
        normalized = value.replace("/", "-")
        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
        return float(mdates.date2num(parsed)), "ISO datetime"
    except (ValueError, OverflowError):
        return None, None


def select_chart_spec(
    cols: List[str],
    rows: List[Dict[str, str]],
    task_text: str = "",
    group_col: Optional[str] = None,
    x_col: Optional[str] = None,
    y_col: Optional[str] = None,
    chart_type: Optional[str] = None,
) -> Dict[str, Any]:
    if chart_type is not None and chart_type not in SUPPORTED_CHARTS:
        raise ValueError(f"Unsupported chart_type `{chart_type}`; choose one of {sorted(SUPPORTED_CHARTS)}")
    num_cols: List[str] = []
    cat_cols: List[str] = []
    time_cols: List[str] = []
    for c in cols:
        non_empty = [r.get(c, "").strip() for r in rows if r.get(c, "").strip().lower() not in MISSING_TOKENS]
        if not non_empty:
            continue
        if any(k in c.lower() for k in ("time", "date", "day", "hour", "year", "month", "cycle", "step")):
            if sum(1 for v in non_empty if parse_float(v) is not None or re.match(r"^\d{4}[-/]", v)) >= 0.8 * len(non_empty):
                time_cols.append(c)
                continue
        n_valid = sum(1 for v in non_empty if parse_float(v) is not None)
        if n_valid / len(non_empty) >= 0.8 and not re.search(r"(?:^id$|_id$|^sample)", c, re.I):
            num_cols.append(c)
        else:
            cat_cols.append(c)

    if y_col and y_col not in num_cols and chart_type not in {None, "category_bar"}:
        raise ValueError(f"Requested numeric y field `{y_col}` has no valid observations after missing/sentinel exclusion")
    if y_col and y_col not in num_cols and chart_type is None:
        raise ValueError(f"Requested numeric y field `{y_col}` has no valid observations after missing/sentinel exclusion")

    g_cand = group_col
    if not g_cand:
        for c in cat_cols:
            if c == x_col:
                continue
            uniq = {r.get(c, "").strip() for r in rows if r.get(c, "").strip().lower() not in MISSING_TOKENS}
            if 2 <= len(uniq) <= 8:
                g_cand = c
                break

    if not g_cand and chart_type != "correlation_heatmap":
        for c in list(num_cols):
            if re.search(r"(?:^|_)(?:class|group|treatment|category)(?:$|_)", c, re.I):
                levels = {r.get(c, "").strip() for r in rows if r.get(c, "").strip().lower() not in MISSING_TOKENS}
                if 2 <= len(levels) <= 8:
                    g_cand = c
                    break
    if g_cand and g_cand in num_cols and chart_type != "correlation_heatmap":
        num_cols = [c for c in num_cols if c != g_cand]
        if y_col == g_cand:
            raise ValueError("Grouping field cannot simultaneously be its own numeric outcome")

    lower_task = task_text.lower()
    if chart_type:
        selected = chart_type
        rationale = f"Explicit user/case chart type requested: {chart_type}."
        rejected = []
    elif x_col and y_col and x_col in num_cols and y_col in num_cols:
        selected = "scatter_regression"
        rationale = "Two continuous variables specified; scatter with an OLS fitted trend preserves individual paired observations without binning."
        rejected = [{"chart": "bar_chart", "reason": "Inappropriate for two continuous covariates."}]
    elif time_cols and num_cols and ("trend" in lower_task or "time" in lower_task or "series" in lower_task or not g_cand):
        selected = "time_series"
        x_col = x_col or time_cols[0]
        y_col = y_col or num_cols[0]
        rationale = f"Ordered series `{x_col}` vs continuous `{y_col}`; line+marker encoding preserves sequence."
        rejected = [{"chart": "grouped_bar", "reason": "Obscures continuity across ordered intervals."}]
    elif g_cand and num_cols:
        selected = "box_jitter"
        y_col = y_col or num_cols[0]
        rationale = f"Grouped comparison (`{g_cand}` vs `{y_col}`); boxplot + individual jittered points + mean/95% CI exposes spread and sample size."
        rejected = [
            {"chart": "pie_chart", "reason": "Angle/area decoding is inaccurate and unsuited for distribution comparison."},
            {"chart": "dynamite_bar", "reason": "Bar-only plots hide sample distribution, skew, and outliers."},
        ]
    elif len(num_cols) >= 5 and not g_cand:
        selected = "correlation_heatmap"
        rationale = f"Multivariable continuous table ({len(num_cols)} numeric fields); a pairwise-complete correlation matrix reveals cross-field structure without selecting an arbitrary variable pair."
        rejected = [{"chart": "single_scatter", "reason": "One arbitrary variable pair would omit the remaining continuous fields."}, {"chart": "pie_chart", "reason": "Sector angles cannot represent multivariable continuous association."}]
    elif len(num_cols) >= 2:
        selected = "scatter_regression"
        x_col = x_col or num_cols[0]
        y_col = y_col or num_cols[1]
        rationale = f"Continuous pair (`{x_col}` vs `{y_col}`); scatter with an OLS fitted trend preserves individual paired observations without binning loss."
        rejected = [{"chart": "pie_chart", "reason": "Unsuited for continuous bivariate data."}]
    else:
        selected = "category_bar"
        g_cand = g_cand or (cat_cols[0] if cat_cols else cols[0])
        rationale = f"Categorical frequency comparison for `{g_cand}` using zero-baselined bar lengths."
        rejected = [{"chart": "pie_chart", "reason": "Linear bar length enables more accurate visual comparison than sector angles."}]

    if selected == "scatter_regression":
        if x_col is None and y_col is None and len(num_cols) >= 2:
            x_col, y_col = num_cols[0], num_cols[1]
        elif x_col is not None and y_col is None:
            y_col = next((c for c in num_cols if c != x_col), None)
        elif y_col is not None and x_col is None:
            x_col = next((c for c in num_cols if c != y_col), None)
        if not x_col or not y_col or x_col == y_col or x_col not in num_cols or y_col not in num_cols:
            raise ValueError("scatter_regression requires two distinct numeric x/y fields")
    elif selected == "time_series":
        x_col = x_col or (time_cols[0] if time_cols else num_cols[0] if num_cols else None)
        y_col = y_col or next((c for c in num_cols if c != x_col), None)
        if not x_col or not y_col or x_col == y_col or y_col not in num_cols:
            raise ValueError("time_series requires an ordered numeric/ISO x field and a distinct numeric y field")
    elif selected == "box_jitter":
        y_col = y_col or (num_cols[0] if num_cols else None)
        if not g_cand or not y_col or y_col not in num_cols:
            raise ValueError("box_jitter requires a grouping field and a numeric y field")
    elif selected == "category_bar":
        if y_col:
            raise ValueError("category_bar encodes exact category counts and cannot silently substitute a requested numeric y outcome; omit y_col or choose a distribution chart")
        g_cand = g_cand or (cat_cols[0] if cat_cols else cols[0])

    return {
        "chart_type": selected,
        "group_col": g_cand,
        "x_col": x_col,
        "y_col": y_col or (num_cols[0] if num_cols else None),
        "numeric_columns": num_cols,
        "categorical_columns": cat_cols,
        "time_columns": time_cols,
        "rationale": rationale,
        "rejected_alternatives": rejected,
    }


def scatter_display_style(n: int) -> Tuple[float, float]:
    if n <= 200:
        return 32.0, 0.85
    scale = math.sqrt(200.0 / n)
    return max(12.0, 32.0 * scale), max(0.25, 0.85 * scale)


def render_chart(
    cols: List[str],
    rows: List[Dict[str, str]],
    spec: Dict[str, Any],
    out_dir: Path,
    units: Dict[str, str] | None = None,
    title: str = "Scientific Data Visualization",
    save_png: bool = True,
    save_svg: bool = True,
    save_pdf: bool = True,
) -> Dict[str, Any]:
    units = units or {}
    plt.rcParams.update({
        "font.sans-serif": ["DejaVu Sans", "SimHei", "Microsoft YaHei", "Arial"],
        "axes.unicode_minus": False,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 1.0,
        "font.size": 10,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
    })

    fig, ax = plt.subplots(figsize=(6.8, 4.4), dpi=300)
    ctype = spec["chart_type"]
    plotted_n = 0
    plotted_stats: Dict[str, Any] = {}
    error_bar_def = "none"
    special_audit: Dict[str, Any] = {}

    if ctype == "box_jitter" and spec["group_col"] and spec["y_col"]:
        gcol, ycol = spec["group_col"], spec["y_col"]
        buckets: Dict[str, List[float]] = defaultdict(list)
        excluded_missing_group = 0
        for r in rows:
            gv = r.get(gcol, "").strip()
            yv = parse_float(r.get(ycol, ""))
            if yv is None:
                continue
            if gv.lower() in MISSING_TOKENS:
                excluded_missing_group += 1
                continue
            buckets[gv].append(yv)
        if excluded_missing_group:
            special_audit["excluded_missing_group_rows"] = excluded_missing_group
        labels = list(buckets.keys())
        data = [buckets[k] for k in labels]
        plotted_n = sum(len(d) for d in data)
        if not data:
            raise ValueError("No valid numeric observations to plot")
        bp = ax.boxplot(data, positions=range(1, len(labels) + 1), widths=0.45, patch_artist=True, showfliers=False)
        rng = np.random.default_rng(42)
        for idx, (box, vals, lbl) in enumerate(zip(bp["boxes"], data, labels)):
            color = OKABE_ITO[idx % len(OKABE_ITO)]
            box.set(facecolor=color, alpha=0.28, edgecolor=color, linewidth=1.4)
            bp["medians"][idx].set(color="#111111", linewidth=1.8)
            xs = rng.normal(idx + 1, 0.06, size=len(vals))
            ax.scatter(xs, vals, color=color, marker=MARKERS[idx % len(MARKERS)], s=28, alpha=0.85, zorder=3, label=f"{lbl} (n={len(vals)})")
            arr = np.asarray(vals, dtype=float)
            mean = float(np.mean(arr))
            sd = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
            tc, tc_method = t_critical_95(len(arr) - 1)
            ci95 = float(tc) * sd / math.sqrt(len(arr)) if tc is not None else None
            ax.errorbar(idx + 1.24, mean, yerr=ci95 if ci95 is not None else 0.0, fmt="D", color="#111111", markersize=4.5, capsize=3, linewidth=1.2, zorder=4)
            plotted_stats[lbl] = {"n": len(vals), "median": round(float(np.median(arr)), 4), "mean": round(mean, 4), "ci95_half": round(ci95, 4) if ci95 is not None else None, "ci95_df": len(vals) - 1 if len(vals) > 1 else None, "ci95_method": tc_method, "min": float(np.min(arr)), "max": float(np.max(arr))}
        ax.set_xticks(range(1, len(labels) + 1))
        ax.set_xticklabels([f"{k}\n(n={len(buckets[k])})" for k in labels])
        y_unit = units.get(ycol, "")
        ax.set_ylabel(f"{ycol} ({y_unit})" if y_unit else ycol)
        ax.set_xlabel(gcol)
        error_bar_def = "Box=IQR with median line; black diamond/whisker=mean ± Student-t 95% CI (n-1 df; CI undefined for n=1); points=individual observations"
        ax.legend(frameon=False, fontsize=8.5, loc="best")

    elif ctype == "correlation_heatmap":
        variables = list(spec.get("numeric_columns", []))[:20]
        omitted = list(spec.get("numeric_columns", []))[20:]
        p = len(variables)
        if p < 2:
            raise ValueError("Correlation heatmap requires at least two numeric fields")
        matrix = np.full((p, p), np.nan, dtype=float)
        pair_n = np.zeros((p, p), dtype=int)
        for i, ci in enumerate(variables):
            for j in range(i, p):
                cj = variables[j]
                pairs = [(parse_float(r.get(ci, "")), parse_float(r.get(cj, ""))) for r in rows]
                pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
                n = len(pairs)
                pair_n[i, j] = pair_n[j, i] = n
                if i == j:
                    value = 1.0 if n >= 2 and np.std([x for x, _ in pairs]) > 0 else np.nan
                elif n >= 3:
                    xs = np.asarray([x for x, _ in pairs], dtype=float)
                    ys = np.asarray([y for _, y in pairs], dtype=float)
                    value = float(np.corrcoef(xs, ys)[0, 1]) if np.std(xs) > 0 and np.std(ys) > 0 else np.nan
                else:
                    value = np.nan
                matrix[i, j] = matrix[j, i] = value
        plotted_n = int(pair_n.max()) if pair_n.size else 0
        if plotted_n < 3 or not np.isfinite(matrix).any():
            raise ValueError("Insufficient pairwise-complete observations for correlation heatmap")
        fig.set_size_inches(max(6.8, p * 0.72), max(5.4, p * 0.66), forward=True)
        image = ax.imshow(np.ma.masked_invalid(matrix), cmap="RdBu_r", vmin=-1, vmax=1)
        colorbar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04)
        colorbar.set_label("Pearson r (pairwise complete)")
        ax.set_xticks(range(p), variables, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(p), variables, fontsize=8)
        for i in range(p):
            for j in range(p):
                value = matrix[i, j]
                label = "NA" if not np.isfinite(value) else f"{value:.2f}"
                text_color = "white" if np.isfinite(value) and abs(value) >= 0.65 else "#111111"
                ax.text(j, i, label, ha="center", va="center", fontsize=7, color=text_color)
        ax.set_xticks(np.arange(-0.5, p, 1), minor=True)
        ax.set_yticks(np.arange(-0.5, p, 1), minor=True)
        ax.grid(which="minor", color="white", linewidth=0.8)
        ax.tick_params(which="minor", bottom=False, left=False)
        error_bar_def = "Pairwise-complete Pearson correlation; no imputation and no error bars. Cell NA denotes insufficient pairs or zero variance."
        plotted_stats = {
            "variables": variables, "omitted_variables_over_display_limit": omitted,
            "correlation_method": "Pearson r on pairwise-complete observations",
            "pairwise_n": pair_n.tolist(),
            "correlation_matrix": [[round(float(v), 5) if np.isfinite(v) else None for v in row] for row in matrix],
            "maximum_pairwise_n": plotted_n,
        }

    elif ctype == "scatter_regression" and spec["x_col"] and spec["y_col"]:
        xc, yc = spec["x_col"], spec["y_col"]
        pts = []
        excluded_missing_group = 0
        for row in rows:
            x, y = parse_float(row.get(xc, "")), parse_float(row.get(yc, ""))
            if x is None or y is None:
                continue
            group = row.get(spec["group_col"], "").strip() if spec.get("group_col") else "All"
            if group.lower() in MISSING_TOKENS:
                excluded_missing_group += 1
                continue
            pts.append((x, y, group or "All"))
        if excluded_missing_group:
            special_audit["excluded_missing_group_rows"] = excluded_missing_group
        if len(pts) < 2:
            raise ValueError("Insufficient valid pairs for scatter plot")
        plotted_n = len(pts)
        groups = list(dict.fromkeys(g for _, _, g in pts))
        point_size, point_alpha = scatter_display_style(len(pts))
        if len(pts) > 200:
            special_audit["overplotting_mitigation"] = f"N>200: point size={point_size:.3f}, alpha={point_alpha:.3f}; all individual pairs retained"
        for idx, grp in enumerate(groups):
            xs = [x for x, y, g in pts if g == grp]
            ys = [y for x, y, g in pts if g == grp]
            ax.scatter(xs, ys, color=OKABE_ITO[idx % len(OKABE_ITO)], marker=MARKERS[idx % len(MARKERS)], s=point_size, alpha=point_alpha, label=f"{grp} (n={len(xs)})")
        all_x = np.array([x for x, _, _ in pts], dtype=float)
        all_y = np.array([y for _, y, _ in pts], dtype=float)
        r_val = float(np.corrcoef(all_x, all_y)[0, 1]) if np.std(all_x) > 0 and np.std(all_y) > 0 else None
        fit: Dict[str, Any] = {"scope": "pooled unadjusted OLS across valid pairs; group-colored points do not imply group-adjusted regression"}
        if np.std(all_x) > 0:
            slope, intercept = np.polyfit(all_x, all_y, 1)
            x_line = np.linspace(float(np.min(all_x)), float(np.max(all_x)), 100)
            y_line = slope * x_line + intercept
            fit_label = f"Pooled OLS (slope={slope:.3g}; r={r_val:.3f})" if r_val is not None else f"Pooled OLS (slope={slope:.3g}; r=NA)"
            ax.plot(x_line, y_line, color="#111111", linestyle="--", linewidth=1.4, label=fit_label)
            residuals = all_y - (slope * all_x + intercept)
            slope_ci = None
            slope_se = None
            if len(pts) > 2:
                slope_se = math.sqrt(float(np.sum(residuals ** 2)) / (len(pts) - 2) / float(np.sum((all_x - np.mean(all_x)) ** 2)))
                tc, tc_method = t_critical_95(len(pts) - 2)
                if tc is not None:
                    slope_ci = [round(float(slope - tc * slope_se), 6), round(float(slope + tc * slope_se), 6)]
            fit.update({"status": "fitted", "slope": round(float(slope), 6), "intercept": round(float(intercept), 6), "slope_se": round(slope_se, 6) if slope_se is not None else None, "slope_ci95": slope_ci, "slope_ci_method": tc_method if len(pts) > 2 else "undefined for residual df<1", "r_squared": round(r_val ** 2, 4) if r_val is not None else 0.0})
        else:
            fit.update({"status": "not_fitted_zero_x_variance", "reason": "OLS slope is undefined when all x values are identical; individual points are still shown."})
        ax.set_xlabel(f"{xc} ({units[xc]})" if units.get(xc) else xc)
        ax.set_ylabel(f"{yc} ({units[yc]})" if units.get(yc) else yc)
        error_bar_def = "Individual valid pairs; pooled unadjusted OLS only when x varies, with Student-t slope 95% CI when residual df>=1; no imputation"
        plotted_stats = {"n": plotted_n, "pearson_r": round(r_val, 4) if r_val is not None else None, "fit": fit, "display_style": {"point_size": round(point_size, 4), "alpha": round(point_alpha, 4), "large_n_threshold": 200}}
        ax.legend(frameon=False, fontsize=8.5, loc="best")

    elif ctype == "time_series" and spec["x_col"] and spec["y_col"]:
        xc, yc = spec["x_col"], spec["y_col"]
        gcol = spec.get("group_col")
        buckets_ts: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
        invalid_time = 0
        excluded_missing_group = 0
        time_kinds: set[str] = set()
        for idx_r, r in enumerate(rows):
            yv = parse_float(r.get(yc, ""))
            if yv is None:
                continue
            xv, time_kind = parse_time_value(r.get(xc, ""))
            if xv is None or time_kind is None:
                invalid_time += 1
                continue
            time_kinds.add(time_kind)
            gv = r.get(gcol, "").strip() if gcol else "Series"
            if gv.lower() in MISSING_TOKENS:
                excluded_missing_group += 1
                continue
            buckets_ts[gv or "Series"].append((xv, yv))
        if excluded_missing_group:
            special_audit["excluded_missing_group_rows"] = excluded_missing_group
        if len(time_kinds) > 1:
            raise ValueError("Mixed numeric and ISO-date time encodings require explicit normalization before plotting")
        if invalid_time:
            special_audit["excluded_invalid_time_rows"] = invalid_time
        special_audit["time_axis_encoding"] = next(iter(time_kinds)) if time_kinds else None
        if time_kinds == {"ISO datetime"}:
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
            fig.autofmt_xdate()
        if not buckets_ts:
            raise ValueError("No valid time-series observations")
        for idx, (grp, pairs) in enumerate(buckets_ts.items()):
            pairs.sort(key=lambda p: p[0])
            xs = [p[0] for p in pairs]
            ys = [p[1] for p in pairs]
            plotted_n += len(pairs)
            ax.plot(xs, ys, color=OKABE_ITO[idx % len(OKABE_ITO)], marker=MARKERS[idx % len(MARKERS)], linestyle=LINESTYLES[idx % len(LINESTYLES)], linewidth=1.8, markersize=5, label=f"{grp} (n={len(pairs)})")
            plotted_stats[grp] = {"n": len(pairs), "min_x": min(xs), "max_x": max(xs), "min_y": min(ys), "max_y": max(ys)}
        ax.set_xlabel(f"{xc} ({units[xc]})" if units.get(xc) else xc)
        ax.set_ylabel(f"{yc} ({units[yc]})" if units.get(yc) else yc)
        error_bar_def = "Observed points connected in sorted, actually parsed numeric/ISO time order; invalid time values are excluded and counted, never replaced by row indices"
        ax.legend(frameon=False, fontsize=8.5, loc="best")

    elif ctype == "category_bar":
        gcol = spec["group_col"] or cols[0]
        counts: Dict[str, int] = defaultdict(int)
        for r in rows:
            gv = r.get(gcol, "").strip()
            if gv.lower() not in MISSING_TOKENS:
                counts[gv] += 1
        items = sorted(counts.items(), key=lambda kv: -kv[1])
        if not items:
            raise ValueError("No categorical values to plot")
        labels = [k for k, _ in items]
        vals = [v for _, v in items]
        plotted_n = sum(vals)
        colors = [OKABE_ITO[i % len(OKABE_ITO)] for i in range(len(labels))]
        bars = ax.bar(range(len(labels)), vals, color=colors, edgecolor="#222222", linewidth=0.8)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=20 if len(labels) > 4 else 0, ha="right" if len(labels) > 4 else "center")
        ax.set_ylim(0, max(vals) * 1.15)
        ax.set_ylabel("Count (n)")
        ax.set_xlabel(gcol)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + max(vals) * 0.02, str(v), ha="center", va="bottom", fontsize=9)
        plotted_stats = dict(items)
        error_bar_def = "Exact counts from zero baseline"
    else:
        raise ValueError(f"Chart type `{ctype}` lacks its required fields; no fallback chart was substituted")

    ax.set_title(f"{title} (N={plotted_n})", fontsize=11, pad=10)
    if ctype == "correlation_heatmap":
        ax.grid(False, which="major")
    else:
        ax.grid(axis="y", linestyle=":", alpha=0.35)
    fig.tight_layout()

    out_dir.mkdir(parents=True, exist_ok=True)
    generated: Dict[str, str] = {}
    if save_png:
        png_path = out_dir / "figure.png"
        fig.savefig(png_path, dpi=300, bbox_inches="tight")
        generated["png"] = png_path.name
    if save_svg:
        svg_path = out_dir / "figure.svg"
        fig.savefig(svg_path, bbox_inches="tight")
        generated["svg"] = svg_path.name
    if save_pdf:
        pdf_path = out_dir / "figure.pdf"
        fig.savefig(pdf_path, bbox_inches="tight")
        generated["pdf"] = pdf_path.name
    plt.close(fig)

    consistency_checks: Dict[str, bool] = {}
    if ctype == "box_jitter":
        consistency_checks["group_point_counts"] = plotted_n == sum(int(v["n"]) for v in plotted_stats.values()) and plotted_n > 0
        consistency_checks["student_t_ci_metadata"] = all(v.get("ci95_method") for v in plotted_stats.values())
    elif ctype == "correlation_heatmap":
        consistency_checks["matrix_dimensions"] = matrix.shape == (len(variables), len(variables)) and pair_n.shape == matrix.shape
        consistency_checks["symmetric_pairs_and_correlations"] = bool(np.array_equal(pair_n, pair_n.T) and np.allclose(matrix, matrix.T, equal_nan=True))
        consistency_checks["correlation_bounds"] = bool(np.all((matrix[~np.isnan(matrix)] >= -1.0) & (matrix[~np.isnan(matrix)] <= 1.0)))
        consistency_checks["maximum_pair_n"] = plotted_n == int(pair_n.max()) and plotted_n >= 3
    elif ctype == "scatter_regression":
        consistency_checks["scatter_pair_count"] = plotted_stats.get("n") == plotted_n and plotted_n >= 2
        consistency_checks["fit_status_explicit"] = plotted_stats.get("fit", {}).get("status") in {"fitted", "not_fitted_zero_x_variance"}
    elif ctype == "time_series":
        consistency_checks["series_point_counts"] = plotted_n == sum(int(v["n"]) for v in plotted_stats.values()) and plotted_n > 0
        consistency_checks["actual_time_encoding"] = special_audit.get("time_axis_encoding") in {"numeric", "ISO datetime"}
    else:
        consistency_checks["category_counts"] = plotted_n == sum(int(v) for v in plotted_stats.values()) and plotted_n > 0

    export_checks: Dict[str, bool] = {}
    export_metadata: Dict[str, Any] = {}
    if "png" in generated:
        with Image.open(out_dir / generated["png"]) as image:
            dpi_values = image.info.get("dpi", (0.0, 0.0))
            export_checks["png_300_dpi"] = min(dpi_values) >= 299.0 and image.width > 300 and image.height > 300
            export_metadata["png"] = {"width_px": image.width, "height_px": image.height, "dpi": [float(v) for v in dpi_values]}
    if "svg" in generated:
        svg_text = (out_dir / generated["svg"]).read_text(encoding="utf-8", errors="replace")
        export_checks["svg_vector_content"] = "<svg" in svg_text and len(svg_text) > 1000
    if "pdf" in generated:
        export_checks["pdf_header"] = (out_dir / generated["pdf"]).read_bytes()[:4] == b"%PDF"
    limitations: List[str] = []
    if ctype == "correlation_heatmap" and plotted_stats.get("omitted_variables_over_display_limit"):
        limitations.append(f"Variables omitted above display limit: {plotted_stats['omitted_variables_over_display_limit']}")
    if special_audit.get("excluded_invalid_time_rows"):
        limitations.append(f"Excluded {special_audit['excluded_invalid_time_rows']} rows with unparseable time values.")
    if special_audit.get("excluded_missing_group_rows"):
        limitations.append(f"Excluded {special_audit['excluded_missing_group_rows']} otherwise-valid observations with missing/sentinel group labels; these were not plotted as scientific groups.")
    if ctype == "scatter_regression" and plotted_stats.get("fit", {}).get("status") == "not_fitted_zero_x_variance":
        limitations.append("OLS fit omitted because x has zero variance; scatter points remain available.")

    audit = {
        "chart_type": ctype,
        "plotted_observations": plotted_n,
        "colorblind_safe_palette": "RdBu_r diverging scale plus numeric cell annotations" if ctype == "correlation_heatmap" else "Okabe-Ito + redundant marker/linestyle",
        "error_bar_definition": error_bar_def,
        "zero_baseline_enforced": ctype == "category_bar",
        "plotted_stats": plotted_stats,
        "exports": generated,
        "consistency_checks": consistency_checks,
        "export_checks": export_checks,
        "export_metadata": export_metadata,
        "limitations": limitations,
        **special_audit,
        "data_visual_consistency_passed": bool(consistency_checks) and all(consistency_checks.values()) and all(export_checks.values()),
    }
    return audit
