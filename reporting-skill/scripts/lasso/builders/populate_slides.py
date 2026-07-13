r"""
Lasso slide population + deck assembly.

Reuses Xavier's low-level XML splicing helpers (marker lookup, run-text swap,
OPC repack) and adds Lasso-template-specific fills:
  - stats table: 4 value cells carry placeholder runs (0 / 0 / 0.0% / $0.00),
    replaced by POSITION (reverse-order) since the two "0"s are identical.
  - sites/keywords table: one cell, N paragraphs with unique placeholders
    ("site 1".."site 5" / "keyword 1".."keyword 4").
  - combined Times/Days box: two identical "0:00 am - 0:00 am" placeholders
    (position-based) + unique "day 1"/"day 2".
  - creatives box: unique "creative 1"/"creative 2".
  - google Insights: same 3-run "…00.00%…" structure as Xavier.

Deck order: for each state in state_order that has communities, the state's
divider slide, then each community's Display slide (clicks desc) followed by
its Google slide when that community has Google data. Unmapped communities go
in a bucket at the end; the aggregated Retargeting Display slide is last.
"""
from __future__ import annotations

import re
import tempfile
from collections import defaultdict
from pathlib import Path

from xavier.builders.populate_ttd_slides import (
    esc, sp_span_by_text, replace_span, set_run_text, load_parts,
    ordered_slide_parts, slide_rels_name, repack, slide_by_marker,
)
from xavier.builders.populate_google_slides import generate_donut_png


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


# --- table / box fills ------------------------------------------------------

def set_cell_values(table_block: str, values: list) -> str:
    """Replace the run text of the value row's cells by position (reverse-order
    splice, since e.g. Impressions and Clicks both start as '0')."""
    trs = [m.start() for m in re.finditer(r"<a:tr\b", table_block)]
    vstart = trs[-1]
    head, vrow = table_block[:vstart], table_block[vstart:]
    cells = [(m.start(), vrow.index("</a:tc>", m.start()) + len("</a:tc>"))
             for m in re.finditer(r"<a:tc>", vrow)]
    if len(cells) != len(values):
        raise ValueError(f"stats table: {len(cells)} cells vs {len(values)} values")
    for (cs, ce), val in list(zip(cells, values))[::-1]:
        cell = vrow[cs:ce]
        new = re.sub(r"<a:t>[^<]*</a:t>", f"<a:t>{esc(val)}</a:t>", cell, count=1)
        vrow = vrow[:cs] + new + vrow[ce:]
    return head + vrow


def fill_list_cell(table_block: str, prefix: str, values: list, count: int) -> str:
    """Fill 'site 1'..'site N' (or 'keyword 1'..) placeholders; missing -> em-dash."""
    for k in range(1, count + 1):
        val = values[k - 1] if k - 1 < len(values) and values[k - 1] not in ("", None) else "—"
        table_block = set_run_text(table_block, f"{prefix} {k}", val)
    return table_block


_TIME_PH = "<a:t>0:00 am - 0:00 am</a:t>"


def fill_times_days(box: str, times: list, days: list) -> str:
    positions = [m.start() for m in re.finditer(re.escape(_TIME_PH), box)]
    for idx in sorted(range(len(positions)), reverse=True):   # reverse: keep offsets valid
        val = times[idx] if idx < len(times) and times[idx] not in ("", None) else "—"
        p = positions[idx]
        box = box[:p] + f"<a:t>{esc(val)}</a:t>" + box[p + len(_TIME_PH):]
    box = set_run_text(box, "day 1", days[0] if len(days) > 0 and days[0] not in ("", None) else "—")
    box = set_run_text(box, "day 2", days[1] if len(days) > 1 and days[1] not in ("", None) else "—")
    return box


def fill_creatives(box: str, creatives: list) -> str:
    box = set_run_text(box, "creative 1", creatives[0] if len(creatives) > 0 and creatives[0] not in ("", None) else "—")
    box = set_run_text(box, "creative 2", creatives[1] if len(creatives) > 1 and creatives[1] not in ("", None) else "—")
    return box


def _fill_stats(xml: str, values: list) -> str:
    i = xml.index("<a:t>Impressions</a:t>")
    ts = xml.rfind("<p:graphicFrame>", 0, i)
    te = xml.index("</p:graphicFrame>", i) + len("</p:graphicFrame>")
    return xml[:ts] + set_cell_values(xml[ts:te], values) + xml[te:]


def _fill_list_table(xml: str, header: str, prefix: str, values: list, count: int) -> str:
    i = xml.index(header)
    ts = xml.rfind("<p:graphicFrame>", 0, i)
    te = xml.index("</p:graphicFrame>", i) + len("</p:graphicFrame>")
    return xml[:ts] + fill_list_cell(xml[ts:te], prefix, values, count) + xml[te:]


# --- slide populators -------------------------------------------------------

def populate_display_slide(xml: str, row: dict, month_label: str) -> str:
    span = sp_span_by_text(xml, "Campaign/Community Name")
    xml = replace_span(xml, span, set_run_text(xml[span[0]:span[1]], "Campaign/Community Name", row["Community"]))
    span = sp_span_by_text(xml, "MONTH YEAR")
    xml = replace_span(xml, span, set_run_text(xml[span[0]:span[1]], "MONTH YEAR", month_label))

    xml = _fill_stats(xml, [_c(row["Impressions"]), _c(row["Clicks"]), row["CTR"], row["CPC"]])
    xml = _fill_list_table(xml, "Top Performing Sites", "site",
                           [row.get(f"Top_Site_{i}") for i in range(1, 6)], 5)

    span = sp_span_by_text(xml, "Top Performing Times of Day")
    block = fill_times_days(xml[span[0]:span[1]],
                            [row.get("Top_Time_1"), row.get("Top_Time_2")],
                            [row.get("Top_Day_1"), row.get("Top_Day_2")])
    xml = replace_span(xml, span, block)

    span = sp_span_by_text(xml, "Top Performing Creatives")   # label box adjoins creatives box
    # creatives live in their own box ("creative 1"/"creative 2")
    cspan = sp_span_by_text(xml, "creative 1")
    xml = replace_span(xml, cspan, fill_creatives(xml[cspan[0]:cspan[1]],
                                                  [row.get("Top_Creative_1"), row.get("Top_Creative_2")]))
    return xml


def populate_google_slide(xml: str, row: dict, month_label: str) -> str:
    span = sp_span_by_text(xml, "Campaign/Community Name")
    xml = replace_span(xml, span, set_run_text(xml[span[0]:span[1]], "Campaign/Community Name", row["Community"]))
    span = sp_span_by_text(xml, "MONTH YEAR")
    xml = replace_span(xml, span, set_run_text(xml[span[0]:span[1]], "MONTH YEAR", month_label))

    xml = _fill_stats(xml, [_c(row["Impressions"]), _c(row["Clicks"]), row["CTR"], row["CPC"]])
    xml = _fill_list_table(xml, "Top Performing Keywords", "keyword",
                           [row.get(f"Keyword_{i}") for i in range(1, 5)], 4)

    span = sp_span_by_text(xml, "Top Performing Times of Day")
    block = fill_times_days(xml[span[0]:span[1]],
                            [row.get("Top_Time_1"), row.get("Top_Time_2")],
                            [row.get("Top_Day_1"), row.get("Top_Day_2")])
    xml = replace_span(xml, span, block)

    # Insights: top-of-page % (same 3-run structure as Xavier). The Insights
    # box and the donut center both carry a "00.00%" placeholder — the Insights
    # one is scoped to its <p:sp> span; the remaining one (donut center,
    # TextBox 21 inside the donut group) is set afterward by a single global
    # replace. The donut RING itself is a static template graphic (a custGeom
    # vector, not a swappable image), so only the numeric label tracks the data.
    span = sp_span_by_text(xml, "Insights")
    block = xml[span[0]:span[1]]
    pct = str(row.get("Top_of_Page", "—"))
    has_pct = bool(re.search(r"\d", pct)) and pct not in ("None",)
    if not has_pct:
        block = set_run_text(block, "Sponsored ads showed up ",
                             "Not enough data to calculate top of page rate.")
        block = set_run_text(block, "00.00%", "")
        block = set_run_text(block, " at the top of the page.", "")
    else:
        block = set_run_text(block, "00.00%", pct)
    xml = replace_span(xml, span, block)

    # donut center label (the second "00.00%")
    xml = xml.replace("<a:t>00.00%</a:t>",
                      f"<a:t>{esc(pct if has_pct else '—')}</a:t>", 1)
    return xml


def _c(v):
    try:
        return f"{int(round(float(v))):,}"
    except (TypeError, ValueError):
        return str(v)


# --- deck assembly ----------------------------------------------------------

def _map_state_dividers(parts, leading, state_order):
    """state -> divider slide part. Text-match on the state name where the
    divider carries one; positional fallback for text-less dividers (the
    Eastern Pines divider names the state only via its background image)."""
    div_text = {n: _norm("".join(re.findall(r"<a:t>([^<]*)</a:t>", parts[n].decode())))
                for n in leading}
    mapping, used = {}, set()
    for i, state in enumerate(state_order):
        ns = _norm(state)
        found = next((n for n in leading if n not in used and ns and ns in div_text[n]), None)
        if found is None and i < len(leading) and leading[i] not in used:
            found = leading[i]                       # positional fallback
        if found is None:
            found = next((n for n in leading if n not in used), None)
        if found:
            mapping[state] = found
            used.add(found)
    return mapping


def _pct_frac(s):
    m = re.search(r"([\d.]+)\s*%", str(s or ""))
    return float(m.group(1)) / 100.0 if m else None


def _donut_pic_rid(xml: str):
    """rId of the square <p:pic> that is the donut (image19.png in this
    template) — located by square extent, robust to media renumbering."""
    for m in re.finditer(r"<p:pic>.*?</p:pic>", xml, re.S):
        seg = m.group(0)
        ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"/>', seg)
        blip = re.search(r'r:embed="([^"]+)"', seg)
        if ext and blip and ext.group(1) == ext.group(2):
            return blip.group(1)
    return None


def _set_rel_target(rels: str, rid: str, target: str) -> str:
    return re.sub(rf'<Relationship\b[^>]*Id="{re.escape(rid)}"[^>]*/>',
                  lambda m: re.sub(r'Target="[^"]*"', f'Target="{target}"', m.group(0)),
                  rels, count=1)


def _make_donut_png(pct_str, part_name):
    """Per-slide donut PNG whose blue arc (from -90 clockwise) = the
    top-of-page %, grey = remainder; full grey when there's no value."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        generate_donut_png(_pct_frac(pct_str), tf.name, outer_r=168, inner_r=100, size=381)
        png = Path(tf.name).read_bytes()
    Path(tf.name).unlink()
    return png


def build_lasso_deck(template_path, display_rows, google_by_community, config,
                     month_label, out_path):
    """Assemble the full deck. Returns a summary dict."""
    parts = load_parts(template_path)
    t = config.get("template", {})
    ordered = ordered_slide_parts(parts)
    display_tpl = slide_by_marker(parts, t.get("display_slide_marker", "DISPLAY ADS"))
    google_tpl = slide_by_marker(parts, t.get("google_slide_marker", "GOOGLE ADS"))
    leading = ordered[:ordered.index(display_tpl)]          # the state dividers
    state_order = config.get("state_order", [])
    state_div = _map_state_dividers(parts, leading, state_order)

    d_xml, d_rels = parts[display_tpl].decode(), parts[slide_rels_name(display_tpl)].decode()
    g_xml, g_rels = parts[google_tpl].decode(), parts[slide_rels_name(google_tpl)].decode()
    donut_rid = _donut_pic_rid(g_xml)

    def divider(state):
        n = state_div.get(state)
        return (parts[n].decode(), parts[slide_rels_name(n)].decode()) if n else None

    behavioral = [r for r in display_rows if not r.get("_retargeting")]
    retargeting = [r for r in display_rows if r.get("_retargeting")]
    display_by_comm = {r["Community"]: r for r in behavioral if not r.get("_unmapped")}

    seq, layout, media = [], [], {}
    gcount = [0]

    def emit_display(row):
        seq.append((populate_display_slide(d_xml, row, month_label), d_rels))
        layout.append(("display", row["Community"]))

    def emit_google(grow):
        gcount[0] += 1
        xml = populate_google_slide(g_xml, grow, month_label)
        rels = g_rels
        if donut_rid:                       # per-slide donut whose arc tracks %
            part = f"ppt/media/donut_lasso_g{gcount[0]}.png"
            media[part] = _make_donut_png(grow.get("Top_of_Page"), part)
            rels = _set_rel_target(g_rels, donut_rid, f"../media/{part.rsplit('/', 1)[1]}")
        seq.append((xml, rels))
        layout.append(("google", grow["Community"]))

    # per-state entries: behavioral (Display) + Google-only communities (Muncie,
    # Thomasville) — no blank Display slide for the latter. Within a state,
    # ordered by clicks desc (display clicks for behavioral, Google clicks for
    # Google-only).
    entries = defaultdict(list)   # state -> [(community, display|None, google|None, clicks)]
    for comm, drow in display_by_comm.items():
        entries[drow["State"]].append((comm, drow, google_by_community.get(comm), drow["Clicks"]))
    for comm, grow in google_by_community.items():
        if comm not in display_by_comm:
            entries[grow.get("State")].append((comm, None, grow, grow.get("Clicks", 0)))

    def emit_entry(comm, drow, grow):
        if drow is not None:
            emit_display(drow)
        if grow is not None:
            emit_google(grow)

    for state in state_order:
        ents = sorted(entries.get(state, []), key=lambda e: e[3], reverse=True)
        if not ents:
            continue
        div = divider(state)
        if div:
            seq.append(div)
            layout.append(("divider", state))
        for comm, drow, grow, _ in ents:
            emit_entry(comm, drow, grow)

    # entries whose state isn't in state_order (config drift) -> flagged at end
    orphan = sorted([e for st, ents in entries.items() if st not in set(state_order)
                     for e in ents], key=lambda e: e[3], reverse=True)
    if orphan:
        layout.append(("divider", "Unmapped state (fix community_state_map/state_order)"))
        for comm, drow, grow, _ in orphan:
            emit_entry(comm, drow, grow)

    # unmapped behavioral communities (not in community_state_map) at the end
    unmapped = sorted([r for r in behavioral if r.get("_unmapped")],
                      key=lambda r: r["Clicks"], reverse=True)
    if unmapped:
        layout.append(("divider", "Unmapped (fix community_state_map)"))
        for row in unmapped:
            emit_display(row)
            g = google_by_community.get(row["Community"])
            if g:
                emit_google(g)

    # retargeting last (no divider, no google)
    for row in retargeting:
        emit_display(row)
        layout[-1] = ("display", "Retargeting")

    repack(parts, seq, out_path, extra_media=media)
    return {"slides": len(seq), "layout": layout,
            "google_communities": sorted(google_by_community)}
