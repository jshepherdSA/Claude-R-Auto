"""
Clicks-first ranking for Lasso (no conversions anywhere). Reuses Xavier's
site-filter helpers (bundle-id / numeric / tail-aggregate / app-name),
domain-combining, creative extension stripping, and hour parsing — only the
sort key changes to (clicks, impressions).
"""
from __future__ import annotations

from collections import Counter

from xavier.transforms.aggregate import aggregate_by, _num
from xavier.transforms.rankings import (
    _is_bundle_id, _is_pure_numeric, clean_domain, _exclude_reason,
    _parse_hour, strip_extension,
)


def _clicks(m):
    return _num(m.get("clicks"))


def _imps(m):
    return _num(m.get("impressions"))


def _rank_key(r):
    return (_clicks(r["metrics"]), _imps(r["metrics"]))


def top_n_by_clicks(rows, dim_key, n=2):
    agg = aggregate_by(rows, [dim_key], ["clicks", "impressions"])
    agg = [r for r in agg if _clicks(r["metrics"]) > 0 or _imps(r["metrics"]) > 0]
    agg.sort(key=_rank_key, reverse=True)
    return [r["dimensions"][dim_key] for r in agg[:n]]


def top_creatives(rows, n=2):
    return [strip_extension(x) for x in top_n_by_clicks(rows, "creative", n)]


def top_days(rows, n=2):
    return top_n_by_clicks(rows, "day_of_week", n)


def top_hours(rows, n=2):
    live = [r for r in rows if str(r["dimensions"].get("report_hour_utc", "")).strip() != ""]
    agg = aggregate_by(live, ["report_hour_utc"], ["clicks", "impressions"])
    agg = [r for r in agg if _clicks(r["metrics"]) > 0 or _imps(r["metrics"]) > 0]
    agg.sort(key=_rank_key, reverse=True)
    return [_parse_hour(r["dimensions"]["report_hour_utc"]) for r in agg[:n]]


def top_keywords(rows, n=4):
    key = _kw_key(rows)
    if key is None:
        return []
    return top_n_by_clicks(rows, key, n)


def _kw_key(rows):
    if not rows:
        return None
    for k in rows[0]["dimensions"]:
        if "keyword" in k.lower() or "search" in k.lower():
            return k
    return list(rows[0]["dimensions"])[-1]


def top_sites(rows, cfg, n=5, community=None, warnings=None):
    """Filter + combine same-domain + rank by clicks, then impressions.
    Emits a run-log diagnostic (like Xavier) when <n sites survive."""
    filtered, excluded = [], []
    for r in rows:
        dims = r["dimensions"]
        site = str(dims.get("site", "")).strip()
        app = str(dims.get("app_name", "")).strip()
        if app.lower() in ("n/a", "na", "none", "-", "—"):
            app = ""
        reason = _exclude_reason(site, app)
        if reason:
            m = r["metrics"]
            excluded.append((app or site or "(blank)", reason, _clicks(m), _imps(m)))
            continue
        filtered.append(r)

    for r in filtered:
        r["dimensions"]["_domain"] = clean_domain(r["dimensions"]["site"])
    combined = aggregate_by(filtered, ["_domain"], ["clicks", "impressions"])
    # only rank sites with activity (imp+clk > 0), matching the pipeline-wide
    # "active" rule — a 0-impression/0-click site is not a top performer.
    combined = [r for r in combined if _clicks(r["metrics"]) > 0 or _imps(r["metrics"]) > 0]
    combined.sort(key=_rank_key, reverse=True)
    domains = [r["dimensions"]["_domain"] for r in combined[:n]]

    if warnings is not None and len(domains) < n:
        by_reason = Counter(reason for _, reason, _, _ in excluded)
        breakdown = ", ".join(f"{r}={c}" for r, c in sorted(by_reason.items())) or "none"
        warnings.append(f"'{community}': only {len(domains)} site(s) ranked (want {n}); "
                        f"filtered {len(excluded)} rows [{breakdown}]")
    return domains
