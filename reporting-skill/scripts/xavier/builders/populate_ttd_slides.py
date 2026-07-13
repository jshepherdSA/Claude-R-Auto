r"""
Builder for Prompt 2: populate TTD Display Ads slides.

This module does the deck assembly and the precise XML splicing against the
confirmed shape inventory of Xavier_Template_2_0.pptx (see the Phase 1
mapping). Shapes are located by TEXT MARKERS (e.g. the <p:sp> containing
"Campaign Name"), never by the v3.0 document's shape numbers — the template's
Canva-assigned names do not match the document (its "TextBox 13/22/15" are
this template's TextBox 18/27/20), and marker-based lookup survives
re-exports that renumber shapes.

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
   valid char refs used as bullet characters. Only escape bare & inside text
   content (esc() below touches only the inserted value, never the
   surrounding XML).
6. TEXTBOX BODY TAG: in <p:sp> shapes the body tag is <p:txBody>, not
   <a:txBody>. Search/replace <p:txBody>...</p:txBody> when rebuilding.
7. TABLE CELLS: all value cells center-aligned (algn="ctr"). Never modify
   tcPr (borders/fills) — preserve template's w="0" borders, 0C2340 header
   fill, E7E9EC value fill.
8. CANVA HEADER-INDENT BUG: header paragraphs can inherit left-margin
   indentation from a preceding bulleted list item. Fix by explicitly setting
   marL="0" indent="0" and adding <a:buNone/> to every header paragraph we
   rebuild (we fill runs into existing paragraphs wherever possible, which
   sidesteps the bug entirely).
9. Campaign-name box (doc's "TextBox 13", this template's TextBox 18):
   widen so long names fit one line — x="400000" cx="6972400".
10. CONVERSION vs GEOGRAPHY twin tables: byte-identical XML. Identify by
    parsed y-offset relative to the "Conversions" and "Geography" label
    boxes and ASSERT the geometry (invert-proof) — never assume by name
    or document order.
===========================================================================
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from ..transforms.conversions import slot_names_for
from ..transforms import formatting as fmt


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


# ===========================================================================
# Low-level XML splicing helpers (shared with populate_google_slides)
# ===========================================================================

def esc(text) -> str:
    """Escape a value being written into <a:t>. Rule 5: only ever applied to
    the inserted text itself, never to surrounding XML."""
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def make_run(text, sz, font, color="000000", bold=False) -> str:
    b = ' b="true"' if bold else ""
    return (f'<a:r><a:rPr lang="en-US" sz="{sz}"{b}>'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="{font}"/><a:ea typeface="{font}"/>'
            f'<a:cs typeface="{font}"/><a:sym typeface="{font}"/></a:rPr>'
            f'<a:t>{esc(text)}</a:t></a:r>')


def sp_span_by_text(xml: str, marker: str, tag: str = "p:sp") -> tuple[int, int]:
    """Span of the <tag> element whose text contains `marker`."""
    i = xml.find(f">{marker}<")
    if i < 0:
        i = xml.find(marker)
    if i < 0:
        raise KeyError(f"marker {marker!r} not found in slide XML")
    start = xml.rfind(f"<{tag}>", 0, i)
    end = xml.find(f"</{tag}>", i)
    if start < 0 or end < 0:
        raise KeyError(f"no <{tag}> around marker {marker!r}")
    return start, end + len(f"</{tag}>")


def replace_span(xml: str, span: tuple[int, int], new: str) -> str:
    return xml[:span[0]] + new + xml[span[1]:]


def set_run_text(block: str, old: str, new, required: bool = True) -> str:
    """Swap the text of one existing run (rule 2: keep its rPr untouched)."""
    needle = f"<a:t>{old}</a:t>"
    if needle not in block:
        if required:
            raise KeyError(f"run text {old!r} not found")
        return block
    return block.replace(needle, f"<a:t>{esc(new)}</a:t>", 1)


def widen_shape(block: str, x: int = 400000, cx: int = 6972400) -> str:
    """Rule 9: widen the campaign-name box (keeps y/cy, first xfrm only)."""
    return re.sub(r'<a:off x="-?\d+" y="(-?\d+)"/><a:ext cx="\d+" cy="(\d+)"/>',
                  f'<a:off x="{x}" y="\\1"/><a:ext cx="{cx}" cy="\\2"/>',
                  block, count=1)


# --- tables ----------------------------------------------------------------

# The identical empty value cell paragraph (rule 3). lnSpc varies per table.
EMPTY_CELL_RE = re.compile(
    r'<a:p><a:pPr algn="l"><a:lnSpc><a:spcPts val="(\d+)"/></a:lnSpc>'
    r'<a:defRPr/></a:pPr><a:endParaRPr lang="en-US" sz="1100"/></a:p>')


def fill_value_cells(block: str, values: list, sz=923, font="Open Sauce",
                     color="000000", lnspc_override=None) -> str:
    """Fill the empty value-row cells of a table block, one value per cell,
    reverse-order splicing by regex offsets (rule 3). A value may be a
    list/tuple of lines -> one centered paragraph per line. Runs go before
    endParaRPr (rule 1); cells become algn="ctr" (rule 7). lnspc_override
    tightens line spacing for tall multi-line cells (geography metros)."""
    matches = list(EMPTY_CELL_RE.finditer(block))
    if len(matches) != len(values):
        raise ValueError(f"expected {len(values)} empty cells, found {len(matches)}")
    for m, val in list(zip(matches, values))[::-1]:
        lnspc = lnspc_override or m.group(1)
        lines = val if isinstance(val, (list, tuple)) else [val]
        paras = "".join(
            f'<a:p><a:pPr algn="ctr"><a:lnSpc><a:spcPts val="{lnspc}"/></a:lnSpc>'
            f'<a:defRPr/></a:pPr>{make_run(line, sz, font, color)}'
            f'<a:endParaRPr lang="en-US" sz="1100"/></a:p>'
            for line in lines)
        block = block[:m.start()] + paras + block[m.end():]
    return block


def trim_table_columns(block: str, keep: int, ncols: int = 4) -> str:
    """Remove the rightmost columns so `keep` remain: drop trailing gridCols
    (equalizing widths across the survivors) and the trailing <a:tc> of every
    row, spliced in reverse order (rule 3)."""
    if keep >= ncols:
        return block
    widths = [int(w) for w in re.findall(r'<a:gridCol w="(\d+)"/>', block)]
    total = sum(widths)
    per = total // keep
    grid = "".join(f'<a:gridCol w="{per if i < keep - 1 else total - per * (keep - 1)}"/>'
                   for i in range(keep))
    block = re.sub(r"<a:tblGrid>.*?</a:tblGrid>", f"<a:tblGrid>{grid}</a:tblGrid>",
                   block, count=1, flags=re.S)
    # rows: drop the last (ncols-keep) cells of each <a:tr>, last row first
    rows = [(m.start(), block.index("</a:tr>", m.start()) + len("</a:tr>"))
            for m in re.finditer(r"<a:tr [^>]*>", block)]
    for rs, re_ in rows[::-1]:
        row = block[rs:re_]
        cells = [(m.start(), row.index("</a:tc>", m.start()) + len("</a:tc>"))
                 for m in re.finditer(r"<a:tc>", row)]
        for cs, ce in cells[keep:][::-1]:
            row = row[:cs] + row[ce:]
        block = block[:rs] + row + block[re_:]
    return block


def table_y(block: str) -> int:
    m = re.search(r'<a:off x="-?\d+" y="(-?\d+)"/>', block)
    return int(m.group(1))


def find_twin_tables(xml: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """Return (conversion_span, geography_span) for the two byte-identical
    'Conversion 1..4' tables. Invert-proof (rule 10): order by parsed frame
    y-offset and assert each sits below its own section label."""
    spans = []
    pos = 0
    while True:
        i = xml.find("<a:t>Conversion 1</a:t>", pos)
        if i < 0:
            break
        start = xml.rfind("<p:graphicFrame>", 0, i)
        end = xml.index("</p:graphicFrame>", i) + len("</p:graphicFrame>")
        spans.append((start, end))
        pos = end
    if len(spans) != 2:
        raise ValueError(f"expected 2 conversion-style tables, found {len(spans)}")
    spans.sort(key=lambda s: table_y(xml[s[0]:s[1]]))
    upper, lower = spans

    def label_y(marker):
        s, e = sp_span_by_text(xml, marker)
        return int(re.search(r'y="(-?\d+)"', xml[s:e]).group(1))

    conv_y, geo_y = label_y("Conversions"), label_y("Geography")
    upper_y, lower_y = table_y(xml[upper[0]:upper[1]]), table_y(xml[lower[0]:lower[1]])
    if not (conv_y < upper_y < geo_y < lower_y):
        raise AssertionError(
            f"twin-table geometry unexpected: labels Conversions@{conv_y}, "
            f"Geography@{geo_y}; tables @{upper_y}, @{lower_y}")
    return upper, lower


CONV_HEADER_TEXTS = ["Conversion 1", "Conversion 2", "Conversion 3",
                     "Conversion 4"]


def populate_conv_style_table(block: str, columns: list, value_sz=923,
                              value_lnspc=None) -> str:
    """Set headers + values on a 'Conversion 1..4' table and trim to
    len(columns) columns. columns = [(header_label, value), ...]; a value may
    be a tuple of lines (geography place pairs)."""
    keep = len(columns)
    block = trim_table_columns(block, keep)
    if keep == 4:
        # the 4th header cell has a second "(if needed)" paragraph — drop it
        i = block.index("<a:t>(if needed)</a:t>")
        ps = block.rfind("<a:p>", 0, i)
        pe = block.index("</a:p>", i) + len("</a:p>")
        block = block[:ps] + block[pe:]
    for i, (label, _) in enumerate(columns):
        block = set_run_text(block, CONV_HEADER_TEXTS[i], label)
    block = fill_value_cells(block, [v for _, v in columns], sz=value_sz,
                             lnspc_override=value_lnspc)
    return block


# --- bullet boxes ----------------------------------------------------------

BULLET_EMPTY_RE = re.compile(
    r'<a:p><a:pPr algn="l" marL="\d+" indent="-\d+" lvl="\d+">'
    r'<a:lnSpc><a:spcPts val="\d+"/></a:lnSpc>'
    r'<a:buFont typeface="Arial"/><a:buChar char="⚬"/></a:pPr></a:p>')


def fill_bullet_paras(block: str, values: list, sz, font="Poppins") -> str:
    """Fill the empty bulleted paragraphs of a text box in document order.
    Missing/'—' values DELETE their paragraph (no orphan bullet chars).
    Runs are appended inside the existing <a:p> (rule 2: pPr untouched)."""
    matches = list(BULLET_EMPTY_RE.finditer(block))
    if len(matches) != len(values):
        raise ValueError(f"expected {len(values)} bullet slots, found {len(matches)}")
    for m, val in list(zip(matches, values))[::-1]:
        if val in ("", "—", None):
            block = block[:m.start()] + block[m.end():]
        else:
            para = m.group(0)
            filled = para[:-len("</a:p>")] + make_run(val, sz, font) + "</a:p>"
            block = block[:m.start()] + filled + block[m.end():]
    return block


# --- conversion column mapping ---------------------------------------------

_SLOT_ORDER = ["Conv_01", "Conv_02", "Conv_03", "Conv_04", "Conv_07"]


def conversion_columns(campaign: str, conv_map: dict, row: dict) -> list:
    """Map the document's header labels to conversion slots by word overlap
    with the campaign's slot names, falling back to the next unused slot
    positionally. Capped at 4 columns (the physical table width) — Broadway's
    6 documented columns keep their first four."""
    headers = conversion_headers(campaign, conv_map, row.get("Conv_07", 0))[:4]
    slots = slot_names_for(campaign, conv_map)
    used, cols = set(), []
    for label in headers:
        ltok = set(re.findall(r"[a-z0-9]+", label.lower()))
        best, best_score = None, 0
        for slot, name in slots.items():
            if slot in used:
                continue
            score = len(ltok & set(re.findall(r"[a-z0-9]+", str(name).lower())))
            if score > best_score:
                best, best_score = slot, score
        if best is None:  # positional fallback
            best = next((s for s in _SLOT_ORDER if s not in used), None)
        if best is None:
            break
        used.add(best)
        cols.append((label, fmt.comma_int(row.get(best, 0))))
    return cols


# ===========================================================================
# OPC package plumbing (zip in, zip out). python-pptx cannot duplicate
# slides or reach this template's raw run XML, so the package is rebuilt
# directly: slides renumbered 1..N, presentation.xml + rels + content types
# rewritten to match.
# ===========================================================================

SLIDE_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
SLIDE_CT = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"


def load_parts(path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def ordered_slide_parts(parts: dict) -> list:
    """Slide part names in presentation order (sldIdLst -> rels targets)."""
    pres = parts["ppt/presentation.xml"].decode()
    rels = parts["ppt/_rels/presentation.xml.rels"].decode()
    rid_to_target = {}
    for rel in re.findall(r"<Relationship\b[^>]*/>", rels):
        rid = re.search(r'Id="([^"]+)"', rel)
        tgt = re.search(r'Target="([^"]+)"', rel)
        if rid and tgt:
            rid_to_target[rid.group(1)] = tgt.group(1)
    out = []
    for rid in re.findall(r'<p:sldId id="\d+" r:id="([^"]+)"/>', pres):
        out.append("ppt/" + rid_to_target[rid].lstrip("./"))
    return out


def slide_rels_name(slide_part: str) -> str:
    return f"ppt/slides/_rels/{slide_part.rsplit('/', 1)[1]}.rels"


def repack(parts: dict, slide_seq: list, out_path, extra_media: dict | None = None):
    """Rebuild the package with exactly the slides in slide_seq [(xml, rels)],
    renumbered slide1..N. Rewrites presentation.xml, its rels, and
    [Content_Types].xml. The template's png/jpeg <Default> content types
    already cover any added media (donut PNGs)."""
    parts = {n: b for n, b in parts.items() if not n.startswith("ppt/slides/")}
    if extra_media:
        parts.update(extra_media)

    for k, (sxml, srels) in enumerate(slide_seq, 1):
        parts[f"ppt/slides/slide{k}.xml"] = sxml.encode()
        parts[f"ppt/slides/_rels/slide{k}.xml.rels"] = srels.encode()

    rels = parts["ppt/_rels/presentation.xml.rels"].decode()
    rels = re.sub(r'<Relationship\b[^>]*relationships/slide"[^>]*/>', "", rels)
    new_rels = "".join(
        f'<Relationship Id="rIdS{k}" Target="slides/slide{k}.xml" Type="{SLIDE_REL_TYPE}"/>'
        for k in range(1, len(slide_seq) + 1))
    rels = rels.replace("</Relationships>", new_rels + "</Relationships>")
    parts["ppt/_rels/presentation.xml.rels"] = rels.encode()

    pres = parts["ppt/presentation.xml"].decode()
    ids = "".join(f'<p:sldId id="{256 + k}" r:id="rIdS{k + 1}"/>'
                  for k in range(len(slide_seq)))
    pres = re.sub(r"<p:sldIdLst>.*?</p:sldIdLst>",
                  f"<p:sldIdLst>{ids}</p:sldIdLst>", pres, flags=re.S)
    parts["ppt/presentation.xml"] = pres.encode()

    ct = parts["[Content_Types].xml"].decode()
    ct = re.sub(r'<Override\b[^>]*presentationml\.slide\+xml"[^>]*/>', "", ct)
    overrides = "".join(
        f'<Override ContentType="{SLIDE_CT}" PartName="/ppt/slides/slide{k}.xml"/>'
        for k in range(1, len(slide_seq) + 1))
    ct = ct.replace("</Types>", overrides + "</Types>")
    parts["[Content_Types].xml"] = ct.encode()

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", parts.pop("[Content_Types].xml"))
        for name, data in parts.items():
            z.writestr(name, data)


def slide_by_marker(parts: dict, marker: str) -> str:
    for name in ordered_slide_parts(parts):
        if marker in parts[name].decode():
            return name
    raise KeyError(f"no slide contains {marker!r}")


# ===========================================================================
# Display slide population
# ===========================================================================

def populate_display_slide(xml: str, row: dict, geo_pairs: list, config: dict,
                           month_year: str) -> str:
    conv_map = config["conversion_mapping"]

    # 1. campaign name (widened, rule 9)
    span = sp_span_by_text(xml, "Campaign Name")
    block = xml[span[0]:span[1]]
    block = widen_shape(set_run_text(block, "Campaign Name", row["Campaign"]))
    xml = replace_span(xml, span, block)

    # 2. reporting period
    span = sp_span_by_text(xml, "Month Year")
    xml = replace_span(xml, span,
                       set_run_text(xml[span[0]:span[1]], "Month Year", month_year))

    # 3. stats table (Impressions | Clicks | CTR | CPC)
    i = xml.index("<a:t>Impressions</a:t>")
    ts = xml.rfind("<p:graphicFrame>", 0, i)
    te = xml.index("</p:graphicFrame>", i) + len("</p:graphicFrame>")
    stats = fill_value_cells(xml[ts:te],
                             [fmt.comma_int(row["Impressions"]),
                              fmt.comma_int(row["Clicks"]), row["CTR"], row["CPC"]])
    xml = xml[:ts] + stats + xml[te:]

    # 4/5. conversion + geography twin tables (invert-proofed, rule 10).
    # Populate the lower (geography) table first so the upper span's
    # offsets stay valid (rule 3 applied at whole-slide scale).
    conv_span, geo_span = find_twin_tables(xml)
    pairs = geo_pairs[:4]
    if pairs:
        geo_cols = [(p["label"], (p.get("city_1") or "—", p.get("city_2") or "—"))
                    for p in pairs]
        # smaller size + tighter line spacing: metro DMA names wrap to two
        # lines per place, and the table must clear the footer logos
        xml = replace_span(xml, geo_span,
                           populate_conv_style_table(xml[geo_span[0]:geo_span[1]],
                                                     geo_cols, value_sz=830,
                                                     value_lnspc=1150))
    cols = conversion_columns(row["Campaign"], conv_map, row)
    if cols:
        xml = replace_span(xml, conv_span,
                           populate_conv_style_table(xml[conv_span[0]:conv_span[1]], cols))
    # relabel the section header for metro-grain geography. Must happen AFTER
    # find_twin_tables, which anchors on the "Geography" marker text.
    if config.get("geo_dimension", "city") == "metro":
        xml = set_run_text(xml, "Geography", "Top 2 Metros by Conversion Type")

    # 6. top performing ads (creative names as new paragraphs under the label)
    creatives = [c for c in (row.get("Top_Creative_1"), row.get("Top_Creative_2")) if c]
    if creatives:
        span = sp_span_by_text(xml, "Top Performing Ads:")
        block = xml[span[0]:span[1]]
        empty_para = ('<a:p><a:pPr algn="l"><a:lnSpc><a:spcPts val="1230"/></a:lnSpc>'
                      '</a:pPr></a:p>')
        paras = "".join(
            f'<a:p><a:pPr algn="l"><a:lnSpc><a:spcPts val="1230"/></a:lnSpc></a:pPr>'
            f'{make_run(c, 1025, "Poppins")}</a:p>' for c in creatives)
        block = block.replace(empty_para, paras, 1)
        xml = replace_span(xml, span, block)

    # 7. days / times / browser bullets (2 slots per section)
    span = sp_span_by_text(xml, "Top Performing Days of the Week")
    block = fill_bullet_paras(xml[span[0]:span[1]],
                              [row.get("Top_Day_1"), row.get("Top_Day_2"),
                               row.get("Top_Time_1"), row.get("Top_Time_2"),
                               row.get("Top_Browser_1"), row.get("Top_Browser_2")],
                              sz=1025)
    xml = replace_span(xml, span, block)

    # 8. sites (em-dash fallback for missing ranks)
    span = sp_span_by_text(xml, "Top Performing Sites")
    block = xml[span[0]:span[1]]
    for n in range(1, 6):
        block = set_run_text(block, f"site {n}", row.get(f"Top_Site_{n}") or "—")
    xml = replace_span(xml, span, block)

    # 9. device performance ranks from Top_Device (e.g. "Mobile - #1")
    mobile_first = "mobile" in str(row.get("Top_Device", "")).lower()
    pc_rank, mob_rank = ("#2", "#1") if mobile_first else ("#1", "#2")
    span = sp_span_by_text(xml, "PC users")
    xml = replace_span(xml, span,
                       set_run_text(xml[span[0]:span[1]], "PC users", f"PC users - {pc_rank}"))
    span = sp_span_by_text(xml, "users")   # the Mobile box ("Mobile" / "users" paras)
    xml = replace_span(xml, span,
                       set_run_text(xml[span[0]:span[1]], "users", f"users - {mob_rank}"))
    return xml


def build_display_deck(template_path, ttd_output, geography, config, month_year, out_path):
    """Assemble the deck: any leading template slides (e.g. the 3.0 budget/
    divider at position 1), then one populated Display slide per active
    campaign in Grad -> APEX -> Transfer -> Summer order, then the blank
    Google slide, then the trailing template slides (LinkedIn, Meta). The
    original Display template slide is removed (its populated copies replace
    it); leading and trailing blanks pass through untouched. Returns a summary
    dict."""
    parts = load_parts(template_path)
    t = config.get("template", {})
    ordered = ordered_slide_parts(parts)
    display = slide_by_marker(parts, t.get("display_slide_marker", "DISPLAY ADS"))
    google = slide_by_marker(parts, t.get("google_slide_marker", "GOOGLE ADS"))
    disp_idx = ordered.index(display)
    leading = ordered[:disp_idx]                                  # budget/divider
    trailing = [n for n in ordered[disp_idx + 1:] if n != google]  # LinkedIn, Meta

    geo_pairs = {e["Campaign"]: e["pairs"]
                 for sec in geography.values() for e in sec}

    def pairs_for(campaign):
        """Geography pairs, or em-dash placeholders (labels from the slot
        mapping) when geo data is unavailable for the campaign. Unmapped slots
        contribute no column — never render a raw "Conv_XX" key."""
        pairs = geo_pairs.get(campaign)
        if pairs:
            return pairs
        from .build_geography import _slots_for
        labels = slot_names_for(campaign, config["conversion_mapping"])
        out = []
        for s in _slots_for(campaign):
            label = labels.get(f"Conv_{s}")
            if label:
                out.append({"label": label, "city_1": "—", "city_2": "—"})
        return out

    seq, populated = [], []
    for name in leading:                                        # budget/divider
        seq.append((parts[name].decode(), parts[slide_rels_name(name)].decode()))

    for row in order_campaigns(ttd_output, config.get("slide_order", [])):
        xml = populate_display_slide(parts[display].decode(), row,
                                     pairs_for(row["Campaign"]),
                                     config, month_year)
        seq.append((xml, parts[slide_rels_name(display)].decode()))
        populated.append(row["Campaign"])

    seq.append((parts[google].decode(), parts[slide_rels_name(google)].decode()))
    for name in trailing:                                       # LinkedIn, Meta
        seq.append((parts[name].decode(), parts[slide_rels_name(name)].decode()))

    repack(parts, seq, out_path)
    return {"slides": len(seq), "campaigns": populated}
