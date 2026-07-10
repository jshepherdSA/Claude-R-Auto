"""
Formatting: hour->12h range, CTR/CPC, chronological day/time sorting.
"""
from __future__ import annotations

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def hour_to_range(h: int) -> str:
    """0 -> '12:00am - 1:00am', 13 -> '1:00pm - 2:00pm', etc."""
    def label(hr):
        hr %= 24
        if hr == 0:
            return "12:00am"
        if hr < 12:
            return f"{hr}:00am"
        if hr == 12:
            return "12:00pm"
        return f"{hr - 12}:00pm"
    return f"{label(h)} - {label(h + 1)}"


def ctr(clicks, impressions) -> str:
    if not impressions:
        return "0.00%"
    return f"{(clicks / impressions) * 100:.2f}%"


def cpc(cost, clicks) -> str:
    if not clicks:
        return "$0.00"
    return f"${cost / clicks:.2f}"


def sort_days_chrono(days: list[str]) -> list[str]:
    return sorted([d for d in days if d], key=lambda d: DAY_ORDER.index(d) if d in DAY_ORDER else 99)


def sort_times_chrono(hours: list[int]) -> list[str]:
    return [hour_to_range(h) for h in sorted(hours)]


def comma_int(v) -> str:
    try:
        return f"{int(round(float(v))):,}"
    except (TypeError, ValueError):
        return "0"
