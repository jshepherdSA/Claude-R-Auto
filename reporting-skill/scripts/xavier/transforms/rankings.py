"""
Ranking helpers: top creatives, days, times, browsers, device, and sites.
All conversion sums use "All Last Click + View Conversions" (or the adapter's
conversion metric). Site ranking implements the full filter + tiebreak rules.
"""
from __future__ import annotations
import re
from collections import Counter

from .aggregate import aggregate_by, _num

CONV = "all_conversions"   # adjust to the actual conversion metric key from the adapter


def _conv(metrics: dict) -> float:
    for k in metrics:
        if "conv" in k.lower():
            return _num(metrics[k])
    return 0.0


def top_n_by_conversions(rows, dim_key, n=2):
    agg = aggregate_by(rows, [dim_key])
    agg.sort(key=lambda r: _conv(r["metrics"]), reverse=True)
    return [r["dimensions"][dim_key] for r in agg[:n]]


def top_creatives(rows, n=2):
    names = top_n_by_conversions(rows, "creative", n)
    return [strip_extension(x) for x in names]


def strip_extension(creative: str) -> str:
    """Strip file extension but keep dimensions (e.g. 'Banner 300x250.jpg' -> 'Banner 300x250')."""
    return re.sub(r"\.(jpe?g|png|gif|html?|zip|mp4)$", "", str(creative), flags=re.I)


def top_days(rows, n=2):
    return top_n_by_conversions(rows, "day_of_week", n)


def _parse_hour(v) -> int:
    """Whatagraph's report_hour_utc values are strings like '15:00'."""
    s = str(v).strip()
    return int(s.split(":")[0]) if ":" in s else int(_num(s))


def top_hours(rows, n=2):
    agg = aggregate_by([r for r in rows if str(r["dimensions"].get("report_hour_utc", "")).strip() != ""], ["report_hour_utc"])
    agg.sort(key=lambda r: _conv(r["metrics"]), reverse=True)
    return [_parse_hour(r["dimensions"]["report_hour_utc"]) for r in agg[:n]]


def top_browsers(rows, n=2):
    return top_n_by_conversions(rows, "browser", n)


def top_device(rows):
    ranked = top_n_by_conversions(rows, "device_type", 1)
    return f"{ranked[0]} - #1" if ranked else ""


# --- Site ranking ---------------------------------------------------------

# Reverse-DNS app bundles start with a TLD-ish label (com.vitastudio.mahjong).
# Match ONLY on this explicit set, not a "3+ labels" length heuristic — else
# subdomained real domains (www.yahoo.com, mail.yahoo.com) get wrongly dropped.
_BUNDLE_HEAD_TLDS = {"com", "net", "org", "io", "co", "uk", "edu", "gov"}


def _is_bundle_id(site: str) -> bool:
    s = str(site).strip()
    if " " not in s and re.match(r"^[a-z0-9]+(\.[a-z0-9]+){2,}$", s, re.I):
        return s.split(".")[0].lower() in _BUNDLE_HEAD_TLDS
    return False


def _is_pure_numeric(site: str) -> bool:
    return str(site).strip().isdigit()


def clean_domain(site: str) -> str:
    """yahoo.com, mail.yahoo.com -> 'Yahoo'."""
    s = re.sub(r"^https?://", "", str(site).strip().lower())
    s = re.sub(r"^www\.", "", s)
    parts = s.split(".")
    core = parts[-2] if len(parts) >= 2 else parts[0]
    return core.capitalize()


def _exclude_reason(site: str, app: str) -> str | None:
    """First filter rule that excludes a row, mirroring the order applied in
    top_sites(); None means the row survives. `app` is already normalized
    (literal "N/A" cleared to "")."""
    if site.lower() == "[tail aggregate]":
        return "tail-aggregate"
    if _is_pure_numeric(site):
        return "numeric"
    if _is_bundle_id(site):
        return "bundle-id"
    if app:
        return "app-name"
    return None


def _site_shortfall_warning(campaign, n_returned, excluded) -> str:
    """Diagnostic for a campaign that yielded <4 ranked sites. `excluded` is a
    list of (name, reason, conv, clicks, impressions) for every filtered row.
    Lists filtered rows that had conversions or clicks — the only plausible
    'real site wrongly dropped' candidates — so a genuinely small campaign is
    distinguishable from one whose filters ate a legitimate publisher."""
    by_reason = Counter(reason for _, reason, _, _, _ in excluded)
    breakdown = ", ".join(f"{r}={c}" for r, c in sorted(by_reason.items())) or "none"
    active = sorted([e for e in excluded if e[2] > 0 or e[3] > 0],
                    key=lambda e: (e[2], e[3], e[4]), reverse=True)
    lines = [f"'{campaign}': only {n_returned} site(s) ranked (want >=4); "
             f"filtered {len(excluded)} rows [{breakdown}]"]
    if active:
        lines.append("    filtered rows with activity (check for wrongly-dropped real sites):")
        for name, reason, conv, clk, imp in active[:12]:
            lines.append(f"      {name}  [{reason}]  {int(conv)} conv, {int(clk)} clk, {int(imp)} imp")
        if len(active) > 12:
            lines.append(f"      (+{len(active) - 12} more with activity)")
    else:
        lines.append("    no filtered row had conversions or clicks — campaign is genuinely small")
    return "\n".join(lines)


def top_sites(rows, cfg, n=5, campaign=None, warnings=None):
    """Filter + combine same-domain + rank by conversions, then clicks, then
    impressions. When <4 sites survive and `warnings` is provided, append a
    diagnostic (campaign, survivor count, filtered-out sites + reasons).
    Never pads with blanks — a short list is reported, not backfilled."""
    filtered = []
    excluded = []   # (name, reason, conv, clicks, impressions)
    for r in rows:
        dims = r["dimensions"]
        site = str(dims.get("site", "")).strip()
        app = str(dims.get("app_name", "")).strip()
        if app.lower() in ("n/a", "na", "none", "-", "—"):   # Whatagraph sends literal "N/A"
            app = ""
        reason = _exclude_reason(site, app)
        if reason:
            m = r["metrics"]
            excluded.append((app or site or "(blank)", reason,
                             _conv(m), _num(m.get("clicks")), _num(m.get("impressions"))))
            continue
        filtered.append(r)

    # combine same-domain variants
    for r in filtered:
        r["dimensions"]["_domain"] = clean_domain(r["dimensions"]["site"])
    combined = aggregate_by(filtered, ["_domain"], ["all_conversions", "clicks", "impressions"])

    def sort_key(r):
        m = r["metrics"]
        return (_conv(m), _num(m.get("clicks")), _num(m.get("impressions")))

    with_conv = [r for r in combined if _conv(r["metrics"]) >= 1]
    without = [r for r in combined if _conv(r["metrics"]) < 1]
    with_conv.sort(key=sort_key, reverse=True)
    without.sort(key=lambda r: (_num(r["metrics"].get("clicks")), _num(r["metrics"].get("impressions"))), reverse=True)
    ranked = (with_conv + without)[:n]
    domains = [r["dimensions"]["_domain"] for r in ranked]

    if warnings is not None and len(domains) < 4:
        warnings.append(_site_shortfall_warning(campaign, len(domains), excluded))
    return domains
