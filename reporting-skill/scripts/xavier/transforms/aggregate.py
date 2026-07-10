"""
Ad-group -> campaign aggregation, and the Addiction Counseling merge.
Both must run BEFORE any ranking or metric computation (per the document).
"""
from __future__ import annotations
import re
from collections import defaultdict


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def apply_campaign_merges(rows: list[dict], merges: dict) -> list[dict]:
    """Rename any campaign whose name matches a merge rule to the canonical
    merged name, so later aggregation sums them into one campaign."""
    if not merges:
        return rows
    out = []
    for r in rows:
        r = {"dimensions": dict(r["dimensions"]), "metrics": dict(r["metrics"])}
        camp = str(r["dimensions"].get("campaign", ""))
        for canonical, rule in merges.items():
            if rule["match_contains"].lower() in camp.lower():
                r["dimensions"]["campaign"] = canonical
                break
        out.append(r)
    return out


def aggregate_by(rows: list[dict], dim_keys: list[str], metric_keys: list[str] | None = None) -> list[dict]:
    """Sum metrics grouped by the given dimension keys."""
    buckets: dict[tuple, dict] = {}
    for r in rows:
        dims = r["dimensions"]
        key = tuple(str(dims.get(k, "")) for k in dim_keys)
        if key not in buckets:
            buckets[key] = {"dimensions": {k: dims.get(k) for k in dim_keys},
                            "metrics": defaultdict(float)}
        keys = metric_keys if metric_keys is not None else r["metrics"].keys()
        for m in keys:
            buckets[key]["metrics"][m] += _num(r["metrics"].get(m))
    result = []
    for b in buckets.values():
        b["metrics"] = dict(b["metrics"])
        result.append(b)
    return result


def is_campaign_active(metrics: dict) -> bool:
    """A campaign is inactive if impressions, clicks, AND conversions are all 0."""
    imp = _num(metrics.get("impressions"))
    clk = _num(metrics.get("clicks"))
    conv = sum(_num(v) for k, v in metrics.items()
               if "conv" in k.lower() or "conversion" in k.lower())
    return not (imp == 0 and clk == 0 and conv == 0)
