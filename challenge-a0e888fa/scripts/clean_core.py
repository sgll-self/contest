"""Deterministic, reversible scientific table cleaning & quality audit engine.

Never fabricates population statistics or imputes missing/invalid source values.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk", "cp1252", "latin-1")
MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "--", "---", "missing", "."}
DEFAULT_SENTINELS = {-999.0, -9999.0, 9999.0, 99999.0, -99999.0}
LOD_RE = re.compile(r"^(?:<\s*(?:LOD|DL)?\s*([0-9]+(?:\.[0-9]+)?)|BDL|ND|N\.D\.|not\s*detected|below\s*detection|未检出|低于检出限)$", re.I)
SCI_MUL_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*[x×*]\s*10\^?\s*\(?([+-]?\d+)\)?\s*$")
UNIT_FACTORS: Dict[Tuple[str, str], float] = {
    ("ug/ml", "mg/l"): 1.0,
    ("mg/l", "ug/ml"): 1.0,
    ("ug/l", "mg/l"): 0.001,
    ("mg/l", "ug/l"): 1000.0,
    ("g/l", "mg/l"): 1000.0,
    ("mg/l", "g/l"): 0.001,
    ("ppb", "ppm"): 0.001,
    ("ppm", "ppb"): 1000.0,
    ("ug/g", "mg/kg"): 1.0,
    ("mg/kg", "ug/g"): 1.0,
    ("um", "mm"): 0.001,
    ("mm", "um"): 1000.0,
    ("k", "c"): 1.0,  # handled specially via offset
    ("%", "fraction"): 0.01,
    ("fraction", "%"): 100.0,
}


def norm_unit(u: str) -> str:
    s = (u or "").strip().lower().replace("μ", "u").replace("µ", "u").replace(" ", "")
    s = s.replace("°c", "c").replace("℃", "c")
    return s


def decode_text(path: Path) -> Tuple[str, str, int]:
    raw = path.read_bytes()
    for enc in ENCODINGS:
        try:
            text = raw.decode(enc)
            return text, enc, 0
        except UnicodeDecodeError:
            continue
    text = raw.decode("utf-8", errors="replace")
    return text, "utf-8-replace", text.count("\ufffd")


def load_table(path: Path) -> Tuple[List[str], List[Dict[str, str]], Dict[str, Any]]:
    meta: Dict[str, Any] = {"source_file": path.name, "encoding": "binary", "decode_replacements": 0, "delimiter": None}
    suf = path.suffix.lower()
    if suf in {".sqlite", ".db", ".sqlite3"}:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
            if not tables:
                return [], [], {**meta, "error": "no tables in sqlite"}
            tname = tables[0]
            cur = con.execute(f'SELECT * FROM "{tname}"')
            cols = [d[0] for d in cur.description]
            rows = [{cols[i]: ("" if v is None else str(v)) for i, v in enumerate(row)} for row in cur.fetchall()]
            meta.update({"encoding": "sqlite", "table": tname, "all_tables": tables})
            return cols, rows, meta
        finally:
            con.close()

    text, enc, rep = decode_text(path)
    meta["encoding"] = enc
    meta["decode_replacements"] = rep
    if suf == ".json":
        obj = json.loads(text)
        rows_raw = obj if isinstance(obj, list) else obj.get("rows") or obj.get("records") or obj.get("data") or []
        if not isinstance(rows_raw, list) or not rows_raw:
            return [], [], meta
        cols = list(dict.fromkeys(k for r in rows_raw if isinstance(r, dict) for k in r.keys()))
        rows = [{c: ("" if r.get(c) is None else str(r.get(c))) for c in cols} for r in rows_raw if isinstance(r, dict)]
        return cols, rows, meta

    if suf == ".md":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("|")]
        if len(lines) >= 2:
            split_row = lambda ln: [c.strip() for c in ln.strip("|").split("|")]
            cols = split_row(lines[0])
            data_lines = [ln for ln in lines[1:] if not re.fullmatch(r"[\s|:-]+", ln)]
            rows = [dict(zip(cols, split_row(ln) + [""] * len(cols))) for ln in data_lines]
            meta["delimiter"] = "|"
            return cols, rows, meta

    sample = "\n".join(text.splitlines()[:10])
    delim = "\t" if suf == ".tsv" else ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        delim = dialect.delimiter
    except csv.Error:
        pass
    meta["delimiter"] = delim
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    all_rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not all_rows:
        return [], [], meta
    cols = [c.strip() for c in all_rows[0]]
    duplicate_headers = sorted(name for name, count in Counter(cols).items() if name and count > 1)
    if duplicate_headers or any(not name for name in cols):
        raise ValueError(f"CSV header has duplicate/empty field names: duplicates={duplicate_headers}, empty_positions={[i + 1 for i, name in enumerate(cols) if not name]}")
    rows = []
    meta["padded_short_rows"] = []
    for row_number, raw_row in enumerate(all_rows[1:], 2):
        if len(raw_row) > len(cols):
            raise ValueError(f"CSV row {row_number} has {len(raw_row)} cells but header has {len(cols)}; refusing to discard trailing scientific values")
        if len(raw_row) < len(cols):
            meta["padded_short_rows"].append(row_number)
        padded = raw_row + [""] * max(0, len(cols) - len(raw_row))
        rows.append({cols[i]: padded[i] for i in range(len(cols))})
    return cols, rows, meta


def parse_number(raw: str, sentinels: set[float]) -> Tuple[Optional[float], str]:
    s = raw.strip().replace("−", "-").replace("\u00a0", " ")
    s_norm = "".join(chr(ord(ch) - 0xFEE0) if "\uff10" <= ch <= "\uff19" else ch for ch in s)
    if s_norm.lower() in MISSING_TOKENS:
        return None, "missing_entry"
    lod_m = LOD_RE.match(s_norm)
    if lod_m:
        return None, "below_lod"
    m_sci = SCI_MUL_RE.match(s_norm)
    if m_sci:
        val = float(m_sci.group(1)) * (10.0 ** int(m_sci.group(2)))
        return (None, "invalid_sentinel") if val in sentinels else (val, "valid_numeric")
    cleaned = s_norm.replace(",", "")
    if cleaned.endswith("%"):
        try:
            val = float(cleaned[:-1].strip())
            return val, "valid_percent"
        except ValueError:
            return None, "unparseable"
    try:
        val = float(cleaned)
        if math.isnan(val) or math.isinf(val):
            return None, "invalid_sentinel"
        if val in sentinels:
            return None, "invalid_sentinel"
        if val == 0.0:
            return 0.0, "true_zero"
        return val, "valid_numeric"
    except ValueError:
        return None, "unparseable"


def convert_unit(val: float, src_unit: str, dst_unit: str) -> Tuple[float, str, bool]:
    su, du = norm_unit(src_unit), norm_unit(dst_unit)
    if not su or not du or su == du:
        return val, "identity", True
    if su == "k" and du == "c":
        return val - 273.15, "K->C (-273.15)", True
    if su == "c" and du == "k":
        return val + 273.15, "C->K (+273.15)", True
    factor = UNIT_FACTORS.get((su, du))
    if factor is not None:
        return val * factor, f"{src_unit}->{dst_unit} (*{factor})", True
    return val, f"unmapped_unit:{src_unit}->{dst_unit}", False


def normalize_date(raw: str) -> Tuple[str, bool]:
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%Y.%m.%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d" if len(s) <= 10 else "%Y-%m-%dT%H:%M:%S"), True
        except ValueError:
            continue
    return s, False


def _canon_key(val: str) -> str:
    return re.sub(r"[\s_\-]+", "", val.strip().lower())


def clean_dataset(
    cols: List[str],
    rows: List[Dict[str, str]],
    dictionary: Dict[str, Any] | None = None,
    workorder: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    dictionary = dictionary or {}
    workorder = workorder or {}
    raw_specs = dictionary.get("columns", {})
    if isinstance(raw_specs, list):
        col_specs = {
            str(item.get("name") or item.get("field") or item.get("column")): item
            for item in raw_specs if isinstance(item, dict) and (item.get("name") or item.get("field") or item.get("column"))
        }
    elif isinstance(raw_specs, dict):
        col_specs = raw_specs
    else:
        col_specs = {}
    sentinels = set(DEFAULT_SENTINELS)
    for x in dictionary.get("missing_sentinels", []):
        try:
            sentinels.add(float(x))
        except (TypeError, ValueError):
            pass

    # Map abbreviations/aliases if dictionary declares rename_map
    rename_map: Dict[str, str] = {}
    for c in cols:
        spec = col_specs.get(c, {})
        target = spec.get("canonical_name") or workorder.get("rename_columns", {}).get(c) or c
        rename_map[c] = str(target).strip()

    out_cols = [rename_map[c] for c in cols]
    unit_col_candidates = [c for c in cols if "unit" in c.lower() or "单位" in c]
    row_unit_col = workorder.get("unit_column") or (unit_col_candidates[0] if unit_col_candidates else None)

    missing_counts: Dict[str, Counter] = {rename_map[c]: Counter() for c in cols}
    unit_conversions: List[Dict[str, Any]] = []
    change_records: List[Dict[str, Any]] = []
    missing_cells: List[Dict[str, Any]] = []
    cleaned_rows: List[Dict[str, Any]] = []
    numeric_buckets: Dict[str, List[Tuple[int, float]]] = defaultdict(list)

    for idx, raw_row in enumerate(rows):
        row_out: Dict[str, Any] = {"_source_row": idx + 1, "_qc_flags": []}
        row_unmapped_unit = False
        row_unit_val = raw_row.get(row_unit_col, "").strip() if row_unit_col else ""
        for orig_c in cols:
            c = rename_map[orig_c]
            spec = col_specs.get(orig_c) or col_specs.get(c) or {}
            ctype = str(spec.get("type", "auto")).lower()
            raw_val = str(raw_row.get(orig_c, ""))
            trimmed = raw_val.strip()

            if ctype in {"numeric", "float", "int"} or (
                ctype == "auto" and orig_c != row_unit_col and re.search(r"^(?:[+-]?\d|NA|N/A|NaN|ND|BDL|<|\s*$)", trimmed, re.I)
                and not re.match(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", trimmed)
            ):
                val, cls = parse_number(raw_val, sentinels)
                if val is None:
                    if cls == "unparseable" and ctype == "auto":
                        row_out[c] = trimmed
                    else:
                        row_out[c] = None
                        missing_counts[c][cls] += 1
                        missing_cells.append({"row": idx + 1, "column": c, "classification": cls})
                        row_out["_qc_flags"].append(f"{c}:{cls}")
                        change_records.append({
                            "row": idx + 1, "column": c, "rule_id": f"classify_{cls}",
                            "before": raw_val, "after": None, "reason": f"Classified as {cls}; not imputed.",
                        })
                else:
                    target_unit = spec.get("target_unit") or spec.get("unit")
                    src_unit = spec.get("source_unit") or row_unit_val or target_unit
                    final_val = val
                    if target_unit and src_unit and norm_unit(src_unit) != norm_unit(target_unit):
                        conv_val, rule_desc, ok = convert_unit(val, src_unit, target_unit)
                        if ok:
                            final_val = conv_val
                            unit_conversions.append({"row": idx + 1, "column": c, "before": val, "after": final_val, "rule": rule_desc})
                            change_records.append({
                                "row": idx + 1, "column": c, "rule_id": "unit_conversion",
                                "before": f"{val} {src_unit}", "after": f"{final_val} {target_unit}", "reason": rule_desc,
                            })
                        else:
                            row_unmapped_unit = True
                            row_out["_qc_flags"].append(f"{c}:unmapped_unit")
                    elif trimmed != str(final_val) and cls == "valid_numeric":
                        change_records.append({
                            "row": idx + 1, "column": c, "rule_id": "numeric_format_normalize",
                            "before": raw_val, "after": final_val, "reason": "Normalized separator/scientific notation.",
                        })
                    row_out[c] = final_val
                    numeric_buckets[c].append((idx, final_val))
            elif ctype == "date" or (ctype == "auto" and re.match(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", trimmed)):
                if trimmed.lower() in MISSING_TOKENS:
                    row_out[c] = None
                    missing_counts[c]["missing_entry"] += 1
                    missing_cells.append({"row": idx + 1, "column": c, "classification": "missing_entry"})
                    row_out["_qc_flags"].append(f"{c}:missing_entry")
                else:
                    iso, ok = normalize_date(trimmed)
                    if ok and iso != raw_val:
                        change_records.append({
                            "row": idx + 1, "column": c, "rule_id": "date_iso8601",
                            "before": raw_val, "after": iso, "reason": "Normalized date format to ISO-8601.",
                        })
                    if not ok:
                        row_out["_qc_flags"].append(f"{c}:invalid_date")
                    row_out[c] = iso if ok else trimmed
            else:
                if raw_val != trimmed:
                    change_records.append({
                        "row": idx + 1, "column": c, "rule_id": "trim_whitespace",
                        "before": raw_val, "after": trimmed, "reason": "Trimmed surrounding whitespace.",
                    })
                row_out[c] = trimmed if trimmed.lower() not in MISSING_TOKENS else None
                if row_out[c] is None:
                    missing_counts[c]["missing_entry"] += 1
                    missing_cells.append({"row": idx + 1, "column": c, "classification": "missing_entry"})
        # When one row-level unit column describes all numeric fields and the
        # dictionary declares one target unit, normalize that metadata as well.
        # Otherwise 12.5 mg/L and 12500 ug/L remain falsely labelled as
        # different after their values have both been converted to mg/L.
        if row_unit_col and not row_unmapped_unit:
            target_units = {
                str(spec.get("target_unit")) for spec in col_specs.values()
                if isinstance(spec, dict) and spec.get("target_unit")
            }
            if len(target_units) == 1:
                unit_out_col = rename_map.get(row_unit_col, row_unit_col)
                normalized_unit = next(iter(target_units))
                before_unit = row_out.get(unit_out_col)
                row_out[unit_out_col] = normalized_unit
                if before_unit not in {None, normalized_unit}:
                    change_records.append({
                        "row": idx + 1, "column": unit_out_col, "rule_id": "unit_metadata_normalize",
                        "before": before_unit, "after": normalized_unit, "reason": "Aligned row-level unit metadata with the declared target unit after value conversion.",
                    })
        cleaned_rows.append(row_out)

    # Outlier diagnostics (flagging only; never silent deletion/imputation)
    outlier_flags: List[Dict[str, Any]] = []
    for c, items in numeric_buckets.items():
        if len(items) < 4:
            spec = col_specs.get(c) or next((col_specs.get(orig, {}) for orig, canonical in rename_map.items() if canonical == c), {})
            lo, hi = spec.get("min"), spec.get("max")
            for r_idx, v in items:
                if (lo is not None and v < lo) or (hi is not None and v > hi):
                    cleaned_rows[r_idx]["_qc_flags"].append(f"{c}:physical_bound_violation")
                    outlier_flags.append({"row": r_idx + 1, "column": c, "value": v, "rule": "physical_bounds", "bounds": [lo, hi]})
            continue
        vals = sorted(v for _, v in items)
        q1 = vals[len(vals) // 4]
        q3 = vals[(3 * len(vals)) // 4]
        iqr = q3 - q1
        spec = col_specs.get(c) or next((col_specs.get(orig, {}) for orig, canonical in rename_map.items() if canonical == c), {})
        lo = spec.get("min")
        hi = spec.get("max")
        for r_idx, v in items:
            phys_bad = (lo is not None and v < lo) or (hi is not None and v > hi)
            iqr_bad = iqr > 0 and (v < q1 - 3.0 * iqr or v > q3 + 3.0 * iqr)
            if phys_bad or iqr_bad:
                tag = "physical_bound_violation" if phys_bad else "statistical_outlier_3iqr"
                cleaned_rows[r_idx]["_qc_flags"].append(f"{c}:{tag}")
                outlier_flags.append({
                    "row": r_idx + 1, "column": c, "value": v, "rule": tag,
                    "action": "flagged_retained", "iqr_bounds": [q1 - 3.0 * iqr, q3 + 3.0 * iqr],
                })

    # Primary-key and near-duplicate resolution. Repeated measurements of one
    # sample are not duplicates unless the workorder declares a complete unique
    # key. Conflicting keys are retained by default; destructive conflict
    # resolution requires an explicit workorder action.
    pk_value = workorder.get("primary_key") or workorder.get("unique_key")
    if isinstance(pk_value, str):
        pk_cols = [pk_value]
    elif isinstance(pk_value, list):
        pk_cols = [str(c) for c in pk_value]
    else:
        pk_cols = []
    pk_cols = [rename_map.get(c, c) for c in pk_cols]
    if pk_cols:
        dedup_key_cols = pk_cols
        auto_exact_only = False
    else:
        dedup_key_cols = out_cols
        auto_exact_only = True
    conflict_action = str(workorder.get("duplicate_conflict_action", "retain_and_flag")).lower()

    seen_keys: Dict[Tuple[str, ...], int] = {}
    duplicate_groups: List[Dict[str, Any]] = []
    dropped_indices: set[int] = set()
    for i, row in enumerate(cleaned_rows):
        key = tuple(_canon_key("" if row.get(k) is None else str(row.get(k))) for k in dedup_key_cols)
        # Incomplete keys cannot establish identity. Exact-row fallback still
        # permits removal when every declared field is present (including zero).
        key_complete = all(key) if pk_cols else any(key)
        if key_complete and key in seen_keys:
            kept_idx = seen_keys[key]
            kept = cleaned_rows[kept_idx]
            conflicts = [c for c in out_cols if c not in dedup_key_cols and row.get(c) != kept.get(c)]
            if auto_exact_only:
                conflicts = []
            drop = not conflicts or conflict_action in {"drop_second", "keep_first", "drop_conflicts"}
            duplicate_groups.append({
                "key_columns": dedup_key_cols,
                "key": list(key),
                "kept_source_row": kept["_source_row"],
                "duplicate_source_row": row["_source_row"],
                "value_conflicts": conflicts,
                "action": ("dropped_exact_duplicate" if not conflicts else
                           "flagged_conflicting_duplicate_retained" if not drop else
                           "flagged_conflicting_duplicate_dropped_by_workorder"),
            })
            if drop:
                dropped_indices.add(i)
            else:
                row["_qc_flags"].append("conflicting_primary_key_retained")
            change_records.append({
                "row": row["_source_row"], "column": ",".join(dedup_key_cols), "rule_id": "dedup_primary_key",
                "before": f"row_{row['_source_row']}", "after": f"merged_to_row_{kept['_source_row']}" if drop else "retained_separate_row",
                "reason": ("Exact duplicate under declared key" if not conflicts else
                           "Conflicting key retained for review; no observation silently discarded" if not drop else
                           "Conflict removal explicitly authorized by workorder") + "; conflicts=" + (",".join(conflicts) or "none"),
            })
        else:
            if key_complete:
                seen_keys[key] = i
    final_rows = [r for i, r in enumerate(cleaned_rows) if i not in dropped_indices]

    # Exact consistency audit between report counts and final_rows. Reconcile
    # every classified missing cell through row removal, not just row totals.
    post_missing = {c: sum(1 for r in final_rows if r.get(c) is None) for c in out_cols}
    report_missing_sum = {c: sum(missing_counts[c].values()) for c in out_cols}
    retained_source_rows = {int(r["_source_row"]) for r in final_rows}
    retained_missing: Dict[str, Counter] = {c: Counter() for c in out_cols}
    removed_missing: Dict[str, Counter] = {c: Counter() for c in out_cols}
    for cell in missing_cells:
        target = retained_missing if int(cell["row"]) in retained_source_rows else removed_missing
        target[cell["column"]][cell["classification"]] += 1
    field_reconciliation: Dict[str, Any] = {}
    for c in out_cols:
        pre = report_missing_sum[c]
        removed = sum(removed_missing[c].values())
        retained = sum(retained_missing[c].values())
        observed_nulls = post_missing[c]
        field_reconciliation[c] = {
            "pre_dedup_classified_nulls": pre, "removed_with_duplicate_rows": removed,
            "retained_classified_nulls": retained, "observed_post_clean_nulls": observed_nulls,
            "passed": pre - removed == retained == observed_nulls,
        }
    row_arithmetic_ok = len(final_rows) == len(rows) - len(dropped_indices)
    consistent = row_arithmetic_ok and all(item["passed"] for item in field_reconciliation.values())

    unresolved_issue_counts = Counter()
    for row in final_rows:
        for flag in row.get("_qc_flags", []):
            if flag.endswith(":unmapped_unit") or flag.endswith(":invalid_date") or flag == "conflicting_primary_key_retained":
                unresolved_issue_counts[flag] += 1

    return {
        "columns": out_cols,
        "column_rename_map": rename_map,
        "unresolved_issue_counts": dict(unresolved_issue_counts),
        "rows_in": len(rows),
        "rows_out": len(final_rows),
        "duplicates_removed": len(dropped_indices),
        "cleaned_rows": final_rows,
        "missing_breakdown": {c: dict(missing_counts[c]) for c in out_cols if missing_counts[c]},
        "post_clean_nulls": post_missing,
        "post_clean_missing_breakdown": {c: dict(retained_missing[c]) for c in out_cols if retained_missing[c]},
        "removed_missing_breakdown": {c: dict(removed_missing[c]) for c in out_cols if removed_missing[c]},
        "field_level_reconciliation": field_reconciliation,
        "pre_dedup_classified_nulls": report_missing_sum,
        "unit_conversions": unit_conversions,
        "outlier_flags": outlier_flags,
        "duplicate_groups": duplicate_groups,
        "change_records": change_records,
        "consistency_check": {
            "passed": consistent,
            "row_arithmetic_passed": row_arithmetic_ok,
            "field_level_missing_reconciliation_passed": all(item["passed"] for item in field_reconciliation.values()),
            "rows_in_minus_dedup_equals_rows_out": f"{len(rows)} - {len(dropped_indices)} == {len(final_rows)}",
        },
    }
