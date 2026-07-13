"""
Display output: one row per community (behavioral ad group) plus one
aggregated Retargeting row. No conversions, no geography, no device.

Each behavioral ad group is a community. The community name is the ad group
name with its "-XX - Behavioral" suffix stripped; its state comes from the
config community->state map (which overrides the "-XX" suffix). A live
community not in the map is warned about and flagged _unmapped (never dropped).
"""
from __future__ import annotations

import re

from xavier.transforms.aggregate import aggregate_by, _num
from xavier.transforms import formatting as fmt
from ..transforms import rankings as rk

_SUFFIX_RE = re.compile(r"\s*-\s*[A-Za-z]{2}\s*-\s*Behavioral\s*$", re.I)


def community_name(ad_group: str) -> str:
    """'Delaware Acres-IN - Behavioral' -> 'Delaware Acres'."""
    return _SUFFIX_RE.sub("", str(ad_group)).strip()


def _reverse_state_map(config: dict) -> dict:
    out = {}
    for state, communities in config.get("community_state_map", {}).items():
        for c in communities:
            out[str(c).strip().lower()] = state
    return out


def _active(m) -> bool:
    return _num(m.get("impressions")) > 0 or _num(m.get("clicks")) > 0


def _chrono_days(days):
    return fmt.sort_days_chrono(days)


def _chrono_times(hour_ints):
    return [fmt.hour_to_range(h) for h in sorted(hour_ints)]


def _stats(m):
    imp, clk, cost = _num(m.get("impressions")), _num(m.get("clicks")), _num(m.get("cost"))
    return {
        "Impressions": int(imp), "Clicks": int(clk),
        "CTR": fmt.ctr(clk, imp), "CPC": fmt.cpc(cost, clk),
    }


def _row_for(community, state, rows_by_tab, ad_groups, config, site_warnings):
    """Assemble one display row from the given ad-group rows across tabs."""
    def sub(rows):
        return [r for r in rows if r["dimensions"].get("ad_group") in ad_groups]

    agg = aggregate_by(sub(rows_by_tab["adgroup"]), [])  # sum all -> single bucket
    m = agg[0]["metrics"] if agg else {}
    creatives = rk.top_creatives(sub(rows_by_tab["creatives"]), 2)
    days = _chrono_days(rk.top_days(sub(rows_by_tab["day"]), 2))
    times = _chrono_times(rk.top_hours(sub(rows_by_tab["hour"]), 2))
    sites = rk.top_sites(sub(rows_by_tab["site"]), config["site_ranking"], n=5,
                         community=community, warnings=site_warnings)

    row = {"Community": community, "State": state, **_stats(m)}
    for i in range(5):
        row[f"Top_Site_{i + 1}"] = sites[i] if i < len(sites) else "—"
    for i in range(2):
        row[f"Top_Creative_{i + 1}"] = creatives[i] if i < len(creatives) else "—"
        row[f"Top_Time_{i + 1}"] = times[i] if i < len(times) else "—"
        row[f"Top_Day_{i + 1}"] = days[i] if i < len(days) else "—"
    return row


def build_display_output(adapter, config, warnings=None, site_warnings=None):
    """Returns (rows, meta). `rows` is per-community display rows (behavioral)
    plus one Retargeting row last. `warnings`/`site_warnings` collect the
    unmapped-community and site-shortfall diagnostics."""
    warnings = warnings if warnings is not None else []
    site_warnings = site_warnings if site_warnings is not None else []
    behavioral = str(config["behavioral_campaign"]).lower()
    retargeting = str(config["retargeting_campaign"]).lower()
    rev = _reverse_state_map(config)

    tabs = {
        "adgroup": adapter.get_adgroup_data(),
        "creatives": adapter.get_creatives_data(),
        "day": adapter.get_day_data(),
        "hour": adapter.get_hour_data(),
        "site": adapter.get_site_data(),
    }

    def campaign_of(r):
        return str(r["dimensions"].get("campaign", ""))

    # --- behavioral: one community per ad group -----------------------------
    # active ad groups within the behavioral campaign
    active_ags = {}
    for r in tabs["adgroup"]:
        if campaign_of(r).lower() != behavioral:
            continue
        if not _active(r["metrics"]):
            continue
        ag = r["dimensions"].get("ad_group")
        active_ags[ag] = community_name(ag)

    rows = []
    for ag, community in active_ags.items():
        state = rev.get(community.strip().lower())
        unmapped = state is None
        if unmapped:
            warnings.append(f"unmapped community '{community}' (ad group '{ag}') — "
                            f"not in community_state_map; placed in Unmapped bucket")
        row = _row_for(community, state or "Unmapped", tabs, {ag}, config, site_warnings)
        row["_unmapped"] = unmapped
        rows.append(row)

    # --- retargeting: aggregate all its ad groups -> one row ----------------
    ret_ags = {r["dimensions"].get("ad_group") for r in tabs["adgroup"]
               if campaign_of(r).lower() == retargeting and _active(r["metrics"])}
    if ret_ags:
        ret = _row_for("Retargeting", None, tabs, ret_ags, config, site_warnings)
        ret["_retargeting"] = True
        rows.append(ret)

    return rows, {"warnings": warnings, "site_warnings": site_warnings}
