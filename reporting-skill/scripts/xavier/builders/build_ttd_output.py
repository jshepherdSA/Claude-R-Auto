"""
Builder for Prompt 1 Part A: the TTD_Output tab.

Produces one row per active campaign with columns A-W:
A Campaign, B Impressions, C Clicks, D CTR, E CPC, F-I Conv_01..04,
J-K Top Creatives, L-M Top Days, N-O Top Times, P-Q Top Browsers,
R-V Top Sites 1-5, W Top Device.
"""
from __future__ import annotations

from ..transforms.aggregate import aggregate_by, apply_campaign_merges, is_campaign_active, _num
from ..transforms.conversions import canonical_name
from ..transforms import rankings as rk
from ..transforms import formatting as fmt


def build_ttd_output(adapter, config, site_warnings=None) -> list[dict]:
    """Build the TTD_Output rows. If `site_warnings` (a list) is passed,
    top_sites appends a diagnostic for any active campaign that ranks <4
    sites, so short lists surface in the run log rather than silently."""
    merges = config.get("campaign_merges", {})
    conv_map = config["conversion_mapping"]

    campaign_rows = apply_campaign_merges(adapter.get_campaign_data(), merges)
    creatives = apply_campaign_merges(adapter.get_creatives_data(), merges)
    days = apply_campaign_merges(adapter.get_day_data(), merges)
    hours = apply_campaign_merges(adapter.get_hour_data(), merges)
    browsers = apply_campaign_merges(adapter.get_browser_data(), merges)
    devices = apply_campaign_merges(adapter.get_device_data(), merges)
    inventory = apply_campaign_merges(adapter.get_inventory_data(), merges)

    agg = aggregate_by(campaign_rows, ["campaign"])
    out = []
    for row in agg:
        raw = row["dimensions"]["campaign"]
        m = row["metrics"]
        if not is_campaign_active(m):
            out.append({"Campaign": canonical_name(raw, conv_map), "_inactive": True})
            continue

        def sub(rows):
            return [r for r in rows if r["dimensions"].get("campaign") == raw]

        imp, clk = _num(m.get("impressions")), _num(m.get("clicks"))
        cost = _num(m.get("cost"))
        creative_names = rk.top_creatives(sub(creatives))
        day_names = rk.top_days(sub(days))
        hour_vals = rk.top_hours(sub(hours))
        browser_names = rk.top_browsers(sub(browsers))
        device = rk.top_device(sub(devices))
        site_names = rk.top_sites(sub(inventory), config["site_ranking"],
                                  campaign=canonical_name(raw, conv_map),
                                  warnings=site_warnings)

        out.append({
            "Campaign": canonical_name(raw, conv_map),
            "Impressions": int(imp), "Clicks": int(clk),
            "CTR": fmt.ctr(clk, imp), "CPC": fmt.cpc(cost, clk),
            "Conv_01": int(_num(m.get("conv_01"))), "Conv_02": int(_num(m.get("conv_02"))),
            "Conv_03": int(_num(m.get("conv_03"))), "Conv_04": int(_num(m.get("conv_04"))),
            "Conv_07": int(_num(m.get("conv_07"))),  # not a spreadsheet column; drives the slide conversion table's Request Info rules
            "Top_Creative_1": _get(creative_names, 0), "Top_Creative_2": _get(creative_names, 1),
            "Top_Day_1": _get(day_names, 0), "Top_Day_2": _get(day_names, 1),
            "Top_Time_1": _get([fmt.hour_to_range(h) for h in hour_vals], 0),
            "Top_Time_2": _get([fmt.hour_to_range(h) for h in hour_vals], 1),
            "Top_Browser_1": _get(browser_names, 0), "Top_Browser_2": _get(browser_names, 1),
            "Top_Site_1": _get(site_names, 0), "Top_Site_2": _get(site_names, 1),
            "Top_Site_3": _get(site_names, 2), "Top_Site_4": _get(site_names, 3),
            "Top_Site_5": _get(site_names, 4),
            "Top_Device": device,
        })
    return out


def _get(lst, i):
    return lst[i] if i < len(lst) else ""
