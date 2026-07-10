"""
Conversion-slot naming and canonical campaign names, driven by the
conversion_mapping block in the client config.

The DATA position is fixed (slot 01 -> Conv_01, etc.); this module only
resolves the human-readable NAME each slot carries for a given campaign,
and the canonical display name used in TTD_Output column A / slide titles.
"""
from __future__ import annotations


def canonical_name(raw_campaign: str, mapping: dict) -> str:
    """Return the clean display name for a raw TTD campaign name."""
    low = raw_campaign.lower()
    for entry in mapping.get("canonical_names", []):
        if entry["match"].lower() in low:
            return entry["name"]
    # strip year prefixes / Targeting-Retargeting suffixes as a fallback
    import re
    cleaned = re.sub(r"^\d{4}(-\d{4})?\s+", "", raw_campaign)
    cleaned = re.sub(r"\s*-\s*(Re)?[Tt]argeting$", "", cleaned)
    return cleaned.strip()


def slot_names_for(raw_campaign: str, mapping: dict) -> dict:
    """Return {Conv_01: label, ...} for the campaign, using overrides or default."""
    low = raw_campaign.lower()
    for ov in mapping.get("overrides", []):
        if ov["match"].lower() in low:
            return dict(ov["slots"])
    return dict(mapping["default"])
