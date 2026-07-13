"""
Google output: one row per Google campaign that maps to a community, keyed by
community so the deck can attach it to that community's Display slide. Google
campaigns are named "XX-Community" (state code prefix); the prefix is stripped
and the remainder matched to a community. Campaigns that map to no single
community (e.g. "IN-Muncie (2)", "GA-Thomasville Communities (4)") are warned
about and produce no slide.
"""
from __future__ import annotations

import re

from xavier.transforms.aggregate import aggregate_by, _num
from xavier.transforms import formatting as fmt
from ..transforms import rankings as rk

_PREFIX_RE = re.compile(r"^\s*[A-Za-z]{2}\s*-\s*")


def _strip_prefix(campaign: str) -> str:
    return _PREFIX_RE.sub("", str(campaign)).strip()


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def _camp(r):
    d = r["dimensions"]
    return d.get("campaign.name") or d.get("campaign") or d.get("Campaign")


def _plain_metrics(rows):
    """Strip the 'metrics.' prefix so the clicks-first rankers (which read
    plain 'clicks'/'impressions') see Google Ads metric values."""
    out = []
    for r in rows:
        m = {k.replace("metrics.", ""): v for k, v in r["metrics"].items()}
        out.append({"dimensions": r["dimensions"], "metrics": m})
    return out


def match_community(google_campaign: str, communities: list) -> str | None:
    """Map a Google campaign to a community. Exact-normalized match on the
    prefix-stripped name first ('IN-Crestwood' -> 'Crestwood'); then a
    leading-token fallback so descriptive campaigns resolve to their community
    ('IN-Muncie (2)' -> 'Muncie', 'GA-Thomasville Communities (4)' ->
    'Thomasville'), longest community first to prefer the most specific. None
    when it names no configured community."""
    target = _norm(_strip_prefix(google_campaign))
    for c in communities:
        if _norm(c) == target:
            return c
    for c in sorted(communities, key=lambda x: len(_norm(x)), reverse=True):
        cn = _norm(c)
        if cn and (target == cn or target.startswith(cn + " ")):
            return c
    return None


def _weighted_cpc(prows):
    clk = sum(_num(r["metrics"].get("metrics.clicks")) for r in prows)
    cost = sum(_num(r["metrics"].get("metrics.average_cpc")) *
               _num(r["metrics"].get("metrics.clicks")) for r in prows)
    return fmt.cpc(cost, clk)


def _top_of_page(campaign, top_page_rows):
    for r in top_page_rows:
        if _camp(r) == campaign:
            val = _num(next((v for k, v in r["metrics"].items()
                             if "top_impression_percentage" in k),
                            next(iter(r["metrics"].values()), 0)))
            if val == 0:
                return "—"
            return f"{val * 100:.2f}%" if val <= 1 else f"{val:.2f}%"
    return "—"


def _reverse_state_map(config):
    out = {}
    for state, comms in config.get("community_state_map", {}).items():
        for c in comms:
            out[str(c).strip().lower()] = state
    return out


def build_google_output(adapter, config, communities, warnings=None):
    """communities = candidate community names to match Google campaigns
    against (config communities ∪ display communities). Returns
    (rows_by_community, meta); each row carries its State from the config map."""
    warnings = warnings if warnings is not None else []
    rev = _reverse_state_map(config)
    perf = adapter.get_google_performance()
    keywords = adapter.get_google_keywords()
    top_page = adapter.get_google_top_of_page()

    campaigns = []
    for r in perf:
        c = _camp(r)
        if c and c not in campaigns:
            campaigns.append(c)

    by_community, unmatched = {}, []
    for camp in campaigns:
        prows = [r for r in perf if _camp(r) == camp]
        imp = sum(_num(r["metrics"].get("metrics.impressions")) for r in prows)
        clk = sum(_num(r["metrics"].get("metrics.clicks")) for r in prows)
        if imp == 0 and clk == 0:
            continue
        community = match_community(camp, communities)
        if community is None:
            unmatched.append(camp)
            warnings.append(f"Google campaign '{camp}' maps to no single community — no slide")
            continue

        prows_p = _plain_metrics(prows)
        days = fmt.sort_days_chrono([str(d).title() for d in
                                     rk.top_n_by_clicks(prows_p, _day_key(prows), 2)])
        times = [fmt.hour_to_range(h) for h in
                 sorted(int(_num(x)) for x in rk.top_n_by_clicks(prows_p, _hour_key(prows), 2))]
        kw = rk.top_keywords(_plain_metrics([r for r in keywords if _camp(r) == camp]), 4)

        row = {
            "Community": community, "State": rev.get(community.strip().lower()),
            "Campaign": camp,
            "Impressions": int(imp), "Clicks": int(clk),
            "CTR": fmt.ctr(clk, imp), "CPC": _weighted_cpc(prows),
            "Top_of_Page": _top_of_page(camp, top_page),
        }
        for i in range(2):
            row[f"Top_Day_{i + 1}"] = days[i] if i < len(days) else "—"
            row[f"Top_Time_{i + 1}"] = times[i] if i < len(times) else "—"
        for i in range(4):
            row[f"Keyword_{i + 1}"] = kw[i] if i < len(kw) else "—"
        by_community[community] = row

    return by_community, {"warnings": warnings, "unmatched": unmatched}


def _day_key(rows):
    for k in ("segments.day_of_week", "day_of_week"):
        if rows and k in rows[0]["dimensions"]:
            return k
    return "segments.day_of_week"


def _hour_key(rows):
    for k in ("segments.hour", "hour_of_day"):
        if rows and k in rows[0]["dimensions"]:
            return k
    return "segments.hour"
