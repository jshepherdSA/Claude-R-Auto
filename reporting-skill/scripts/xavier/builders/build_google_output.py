"""
Builder for Prompt 3: Google_Output.

Columns A-M: Campaign, Impressions, Clicks, CPC, Top Day 1-2, Top Time 1-2,
Keyword 1-4, Top of Page %.
Weighted-average CPC = sum(Avg.CPC * clicks) / sum(clicks).
"""
from __future__ import annotations

from ..transforms.aggregate import aggregate_by, _num
from ..transforms import formatting as fmt


def build_google_output(adapter, config) -> list[dict]:
    perf = adapter.get_google_performance()
    keywords = adapter.get_google_keywords()
    top_page = adapter.get_google_top_of_page()

    campaigns = _distinct_campaigns(perf)
    out = []
    for camp in campaigns:
        prows = [r for r in perf if _camp(r) == camp]
        imp = sum(_num(r["metrics"].get("impressions") or r["metrics"].get("metrics.impressions")) for r in prows)
        clk = sum(_num(r["metrics"].get("clicks") or r["metrics"].get("metrics.clicks")) for r in prows)
        conv = sum(_num(r["metrics"].get("conversions") or r["metrics"].get("metrics.conversions")) for r in prows)
        if imp == 0 and clk == 0 and conv == 0:
            continue

        # weighted-average CPC
        total_cost = sum(
            _num(r["metrics"].get("average_cpc") or r["metrics"].get("metrics.average_cpc")) *
            _num(r["metrics"].get("clicks") or r["metrics"].get("metrics.clicks"))
            for r in prows
        )
        cpc = fmt.cpc(total_cost, clk)

        days = [str(d).title() for d in
                _top_dim_by_conv(prows, ["segments.day_of_week", "day_of_week", "Day of week"], 2)]
        hours = _top_dim_by_conv(prows, ["segments.hour", "hour_of_day", "Hour of day"], 2)
        kw = _top_keywords([r for r in keywords if _camp(r) == camp], 4)
        top_pct = _top_of_page(camp, top_page)

        out.append({
            "Campaign": camp,
            "Impressions": int(imp), "Clicks": int(clk), "CPC": cpc,
            "Top_Day_1": fmt.sort_days_chrono(days)[0] if days else "—",
            "Top_Day_2": (fmt.sort_days_chrono(days)[1:] or ["—"])[0],
            "Top_Time_1": (_times(hours)[0:1] or ["—"])[0],
            "Top_Time_2": (_times(hours)[1:2] or ["—"])[0],
            "Keyword_1": _g(kw, 0), "Keyword_2": _g(kw, 1),
            "Keyword_3": _g(kw, 2), "Keyword_4": _g(kw, 3),
            "Top_of_Page": top_pct,
        })
    return out


def _camp(r):
    d = r["dimensions"]
    return d.get("campaign") or d.get("campaign.name") or d.get("Campaign")


def _distinct_campaigns(rows):
    seen = []
    for r in rows:
        c = _camp(r)
        if c and c not in seen:
            seen.append(c)
    return seen


def _top_dim_by_conv(rows, dim_aliases, n):
    key = next((k for k in dim_aliases if any(k in r["dimensions"] for r in rows)), dim_aliases[0])
    agg = aggregate_by(rows, [key])
    agg.sort(key=lambda r: sum(_num(v) for kk, v in r["metrics"].items() if "conv" in kk.lower()), reverse=True)
    return [r["dimensions"][key] for r in agg[:n]]


def _times(hours):
    out = []
    for h in sorted(int(_num(x)) for x in hours if str(x).strip() != ""):
        out.append(fmt.hour_to_range(h))
    return out


def _top_keywords(rows, n):
    agg = aggregate_by(rows, [_kw_key(rows)])
    agg.sort(key=lambda r: sum(_num(v) for k, v in r["metrics"].items() if "click" in k.lower()), reverse=True)
    return [list(r["dimensions"].values())[0] for r in agg[:n]]


def _kw_key(rows):
    if not rows:
        return "keyword"
    for k in rows[0]["dimensions"]:
        if "keyword" in k.lower() or "search" in k.lower():
            return k
    return list(rows[0]["dimensions"])[-1]


def _top_of_page(campaign, top_page_rows):
    """metrics.top_impression_percentage per campaign (campaign report; the
    source exposes no URL dimension for this metric)."""
    for r in top_page_rows:
        if _camp(r) == campaign:
            metrics = r["metrics"]
            val = _num(next(
                (v for k, v in metrics.items() if "top_impression_percentage" in k),
                next(iter(metrics.values()), 0)))
            if val == 0:
                return "—"
            return f"{val * 100:.2f}%" if val <= 1 else f"{val:.2f}%"
    return "—"


def _g(lst, i):
    return lst[i] if i < len(lst) else "—"
