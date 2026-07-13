"""
Builder for Prompt 1 Part B: Geography_Top_Cities.

For each campaign, for each relevant conversion slot independently, rank
cities by that slot's total descending and take top 2 (value > 0). Group
campaigns into Grad / APEX & Transfer / Summer sections.
"""
from __future__ import annotations

from ..transforms.aggregate import aggregate_by, apply_campaign_merges, _num
from ..transforms.conversions import canonical_name, slot_names_for

# which geo slots each campaign group uses (per the document)
DEFAULT_SLOTS = ["01", "02", "03", "04"]
OTD_SLOTS = ["01", "02", "03"]
BIOMED_SLOTS = ["01", "02", "03", "04"]
SUMMER_SLOTS = ["01"]


def _slots_for(raw: str) -> list[str]:
    low = raw.lower()
    if "occupational therapy" in low:
        return OTD_SLOTS
    if "biomedical" in low:
        return BIOMED_SLOTS
    if "summer" in low:
        return SUMMER_SLOTS
    return DEFAULT_SLOTS


def _section_for(raw: str) -> str:
    low = raw.lower()
    if "summer" in low:
        return "Summer Programs"
    if "apex" in low or "transfer" in low:
        return "APEX & Transfer"
    return "Grad Campaigns"


def _is_blank_place(v) -> bool:
    """True for missing/empty geo place values, including the literal 'N/A'
    token TTD emits for unknown geography. Exact token match (trimmed,
    case-insensitive) — never a substring, so real names like 'Cincinnati OH'
    pass through untouched."""
    if v is None:
        return True
    s = str(v).strip()
    return s == "" or s.upper() == "N/A"


def _geo_place_key(rows, config) -> str:
    """The place dimension key: the configured geo_dimension when present in
    the rows, else whichever of metro/city the adapter emitted (the xlsx
    adapter always emits 'city')."""
    preferred = config.get("geo_dimension", "city")
    if not rows:
        return preferred
    dims = rows[0]["dimensions"]
    for k in (preferred, "metro", "city"):
        if k in dims:
            return k
    return preferred


def build_geography(adapter, config, ttd_output_order: list[str]) -> dict:
    merges = config.get("campaign_merges", {})
    conv_map = config["conversion_mapping"]
    geo = apply_campaign_merges(adapter.get_geo_data(), merges)
    place_key = _geo_place_key(geo, config)

    sections: dict[str, list] = {"Grad Campaigns": [], "APEX & Transfer": [], "Summer Programs": []}

    # preserve TTD_Output ordering
    seen = {}
    for r in geo:
        seen.setdefault(r["dimensions"]["campaign"], True)

    ordered_campaigns = [c for c in _order_by(geo, ttd_output_order)]

    for raw in ordered_campaigns:
        rows = [r for r in geo if r["dimensions"]["campaign"] == raw]
        slots = _slots_for(raw)
        slot_labels = slot_names_for(raw, conv_map)
        entry = {"Campaign": canonical_name(raw, conv_map), "pairs": []}
        for slot in slots:
            # Fix 2: an unmapped slot (no label for this campaign) contributes
            # no column at all — never render the raw "Conv_XX" key.
            label = slot_labels.get(f"Conv_{slot}")
            if not label:
                continue
            metric_key = _geo_metric_key(rows, slot)
            # Fix 1: drop rows whose place is blank or the literal "N/A" so it
            # can never be ranked into a top-2 metro slot.
            agg = aggregate_by(rows, [place_key], [metric_key]) if metric_key else []
            agg = [a for a in agg
                   if _num(a["metrics"].get(metric_key)) > 0
                   and not _is_blank_place(a["dimensions"].get(place_key))]
            agg.sort(key=lambda a: _num(a["metrics"].get(metric_key)), reverse=True)
            top2 = [a["dimensions"][place_key] for a in agg[:2]]
            entry["pairs"].append({
                "label": label,
                "city_1": top2[0] if len(top2) > 0 else "—",
                "city_2": top2[1] if len(top2) > 1 else "—",
            })
        sections[_section_for(raw)].append(entry)

    return sections


def _geo_metric_key(rows, slot):
    if not rows:
        return None
    for k in rows[0]["metrics"]:
        if str(slot) in str(k):
            return k
    return None


def _order_by(geo, ttd_order):
    present = []
    for name in ttd_order:
        for r in geo:
            if r["dimensions"]["campaign"] not in present and \
               name.lower() in str(r["dimensions"]["campaign"]).lower():
                present.append(r["dimensions"]["campaign"])
    # append any not covered by the TTD order
    for r in geo:
        if r["dimensions"]["campaign"] not in present:
            present.append(r["dimensions"]["campaign"])
    return present
