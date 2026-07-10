r"""
Builder for Prompt 2: populate TTD Display Ads slides.

This module orchestrates the deck build. The precise XML splicing is done via
python-pptx / direct XML editing and depends on the real template's shape
names, so it MUST be run after unpacking the template to confirm names. The
CRITICAL RULES below are non-negotiable and come from hard-won experience —
follow them exactly.

===========================================================================
CRITICAL PPTX XML RULES (apply everywhere)
===========================================================================
1. RUNS BEFORE endParaRPr: every <a:r> run must be inserted BEFORE
   <a:endParaRPr>, never after.
2. NEVER rebuild paragraph structure for fields that already have formatting.
   Clone the existing <a:rPr> or swap run text only.
3. IDENTICAL EMPTY CELLS: all empty value cells in a table row have identical
   XML. You CANNOT use str.replace() to target one — it hits all of them.
   Use regex match positions (start/end offsets) and splice by index, in
   REVERSE order (last cell first) so earlier offsets stay valid.
   Applies to: header text in multiple cells, value runs, column removal,
   and geography city cells (which start as identical empty XML).
4. XML ENTITY MATCHING: campaign names in slide XML may contain &amp; for &.
   Decode entities before comparing to spreadsheet names.
5. AMPERSAND ESCAPING: when writing text containing & into <a:t>, write
   &amp; — but do NOT blanket-escape the whole file, or you double-escape
   valid char refs like &#xFFED; and &#x26AC; used as bullet characters.
   Only escape bare & inside text content.
6. TEXTBOX BODY TAG: in <p:sp> shapes the body tag is <p:txBody>, not
   <a:txBody>. Search/replace <p:txBody>...</p:txBody> when rebuilding.
7. TABLE CELLS: all value cells center-aligned (algn="ctr"). Never modify
   tcPr (borders/fills) — preserve template's w="0" borders, 0C2340 header
   fill, E7E9EC value fill.
8. CANVA HEADER-INDENT BUG: header paragraphs can inherit left-margin
   indentation from a preceding bulleted list item. Fix by explicitly setting
   marL="0" indent="0" and adding <a:buNone/> to every header paragraph.
9. TextBox 13 (campaign name): widen so long names fit one line —
   x="400000" cx="6972400".
===========================================================================
"""
from __future__ import annotations

from ..transforms.conversions import slot_names_for


# Conversion table header rules per campaign type (from the document, Step 3)
def conversion_headers(raw_campaign: str, conv_map: dict, conv_07_value: float) -> list[str]:
    low = raw_campaign.lower()
    if "occupational therapy" in low:
        return ["OTD Admission", "OT Program Page", "Request Info"]          # always 3
    if "biomedical" in low:
        h = ["Program Page", "Osteopathic Medicine Page"]
        if conv_07_value > 0:
            h.append("Request Info")
        return h
    if "summer" in low:
        if "broadway" in low:
            return ["Program Specific Page", "Summer Programs Home Page",
                    "Age 13-15", "Age 4-6", "Age 7-9", "Age 10-12"]           # 6 cols
        return ["Program Page"]                                               # 1 col
    # default: 3 cols; drop Request Info if Conv_07 == 0
    h = ["App Completed", "Program Page"]
    if conv_07_value > 0:
        h.append("Request Info")
    return h


def order_campaigns(ttd_output: list[dict], slide_order: list[str]) -> list[dict]:
    """Grad -> APEX -> Transfer -> Summer, skipping INACTIVE rows and any
    Targeting/Retargeting remnants."""
    active = [r for r in ttd_output if not r.get("_inactive")]
    def bucket(name):
        low = name.lower()
        if "summer" in low: return 3
        if "transfer" in low: return 2
        if "apex" in low: return 1
        return 0
    def is_remnant(name):
        return "targeting" in name.lower() or "retargeting" in name.lower()
    filtered = [r for r in active if not is_remnant(r["Campaign"])]
    return sorted(filtered, key=lambda r: bucket(r["Campaign"]))


def build_display_deck(template_path, ttd_output, geography, config, month_year, out_path):
    """Full deck assembly. Requires the real template; see module docstring.

    Steps (from the document):
      1. Determine campaign list + slide order (order_campaigns)
      2. Duplicate the Display Ads template slide once per campaign;
         append blank Google/LinkedIn/Meta slides after; remove original.
      3. Populate each Display slide: campaign name (TextBox 13, widened),
         reporting period, stats table, conversion table (headers +
         values, adjust column count), geography table (city cells),
         device text boxes (TextBox 20/21), Top Performing days/times/
         browsers (TextBox 22), sites (TextBox 23), creatives (TextBox 15).
    """
    raise NotImplementedError(
        "Wire this to python-pptx + the real Xavier_Template_2_0.pptx. "
        "The ordering, headers, and data are ready; only the XML splicing "
        "against confirmed shape names remains. Follow the CRITICAL RULES above."
    )
