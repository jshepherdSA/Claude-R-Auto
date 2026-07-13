r"""
Builder for Prompt 4: populate Google Ads slides.

Pairs each Google campaign with its TTD Display slide (fuzzy match), inserts
the Google slide immediately after, and populates stats, the Top Performing
box (days / times / keywords), the donut chart, top-of-page % text, and the
Insights box. The blank Google template slide is consumed (removed) once its
populated copies are in place; the blank LinkedIn/Meta slides stay at the end.

===========================================================================
CRITICAL RULES specific to the Google slide (in addition to the shared
PPTX rules in populate_ttd_slides.py)
===========================================================================
- DONUT IS NOT A <p:pic>. It's a <p:sp> with a custGeom and an <a:blipFill>
  referencing a 340x340 PNG (media/image9.png in Xavier_Template_2_0; linked
  via rId4 in THIS template — the v3.0 document's rId8 does not exist here).
  Located by scanning the slide rels for the 340x340 PNG's target, never by
  a hardcoded rId.
- Each Google slide needs its OWN donut PNG (media/donut_gN.png). Never
  share one PNG across slides; the per-slide rels' blip target is rewritten.
  The template's <Default Extension="png"> in [Content_Types].xml already
  covers the new parts.
- TOP PERFORMING box: the template box already carries the exact bullet
  paragraph formatting (Arial ⚬ bullets, lvl=2). Runs are filled into the
  existing empty bulleted paragraphs in document order — Days x2 (Mon->Sun),
  Times x2 (earliest->latest), Keywords x4 — and unused bullet paragraphs
  are deleted so no orphan bullet chars render.
- INSIGHTS box: paragraph 2 has three runs — "Sponsored ads showed up "
  (regular) + "00.00%" (bold 78B3DC) + " at the top of the page." (regular).
  Only run TEXT is swapped (rPr untouched). If the rate is —/None the three
  runs become "Not enough data to calculate top of page rate." / "" / "".
  The Insights box is edited BEFORE the donut % box: both contain the
  "00.00%" placeholder, so ordering by containing-shape span is what keeps
  the replacements from crossing (shared rule 3 at slide scale).
- STATS data row text color 000000 (black) on the light grey background.
- If no 340x340-PNG blipFill exists on the slide, skip donut/% for that
  slide and log a warning with the campaign name.
===========================================================================
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

from ..transforms import formatting as fmt
from .populate_ttd_slides import (
    esc, fill_bullet_paras, fill_value_cells, load_parts,
    ordered_slide_parts, repack, replace_span, set_run_text, slide_rels_name,
    sp_span_by_text, widen_shape,
)


def generate_donut_png(top_of_page_pct: float | None, out_path: str,
                       outer_r=150, inner_r=90, size=340, aa=4):
    """340x340 donut: blue (#78B3DC) = top-of-page %, grey (#D9D9D9) = rest.
    Blue arc starts at -90 clockwise. If pct is None -> full grey donut."""
    from PIL import Image, ImageDraw

    big = size * aa
    img = Image.new("RGBA", (big, big), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    cx = cy = big // 2
    o = outer_r * aa
    i = inner_r * aa

    blue = (0x78, 0xB3, 0xDC, 255)
    grey = (0xD9, 0xD9, 0xD9, 255)

    if top_of_page_pct is None:
        d.ellipse([cx - o, cy - o, cx + o, cy + o], fill=grey)
    else:
        frac = max(0.0, min(1.0, top_of_page_pct))
        blue_end = -90 + 360 * frac
        d.pieslice([cx - o, cy - o, cx + o, cy + o], -90, blue_end, fill=blue)
        d.pieslice([cx - o, cy - o, cx + o, cy + o], blue_end, 270, fill=grey)

    # punch the hole
    d.ellipse([cx - i, cy - i, cx + i, cy + i], fill=(255, 255, 255, 255))

    img = img.resize((size, size), Image.LANCZOS)
    img.save(out_path)
    return out_path


# ---------------------------------------------------------------------------

def _parse_pct(top_of_page: str) -> float | None:
    m = re.search(r"([\d.]+)\s*%", str(top_of_page or ""))
    return float(m.group(1)) / 100.0 if m else None


_TOKEN_ALIASES = {"macc": "accountancy", "admin": "administration",
                  "ed": "education", "edd": "education"}


def _norm_tokens(name: str) -> set:
    """Lowercased word set minus boilerplate: client/agency prefixes, degree
    suffixes (MA/MS/SA/EdD), and generic words. Plurals are stemmed and known
    abbreviations expanded so 'MACC' meets 'Accountancy (MS)' and
    'Addictions' meets 'Addiction'."""
    stop = {"xavier", "university", "xu", "the", "of", "and", "a", "in",
            "campaign", "campaigns", "display", "google", "ads", "search",
            "sa", "ma", "ms", "bs", "certificate", "degree"}
    toks = set(re.findall(r"[a-z@]+", str(name).lower())) - stop
    toks = {t[:-1] if len(t) > 3 and t.endswith("s") else t for t in toks}
    return {_TOKEN_ALIASES.get(t, t) for t in toks}


def match_display_slide(google_campaign: str, display_titles: list):
    """Index of the best fuzzy-matching display title, or None. Score =
    (shared tokens, coverage of the display title) so 'Theology' beats a
    same-count tie against a longer unrelated title."""
    gt = _norm_tokens(google_campaign)
    best, best_score = None, (0, 0.0)
    for i, title in enumerate(display_titles):
        dt = _norm_tokens(title)
        inter = len(gt & dt)
        score = (inter, inter / len(dt) if dt else 0.0)
        if score > best_score:
            best, best_score = i, score
    return best if best_score[0] > 0 else None


def _display_title(xml: str) -> str:
    """Title of a populated display slide = first run of the widened
    campaign-name box (x=400000 cx=6972400, shared rule 9). Entities decoded
    before comparing (shared rule 4)."""
    i = xml.find('cx="6972400"')
    if i < 0:
        return ""
    m = re.search(r"<a:t>([^<]*)</a:t>", xml[i:])
    raw = m.group(1) if m else ""
    return raw.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")


def _png_size(data: bytes):
    """(width, height) parsed from a PNG's IHDR chunk — no PIL needed."""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))
    return None


def _find_donut_media(parts: dict):
    """Basename of the 340x340 PNG that backs the donut, located by DIMENSIONS
    rather than a hardcoded name — the media file renumbers between template
    revisions (image9.png in 2.0, image10.png in 3.0)."""
    for name, data in parts.items():
        if name.startswith("ppt/media/") and name.lower().endswith(".png"):
            if _png_size(data) == (340, 340):
                return name.rsplit("/", 1)[1]
    return None


def _donut_target(rels: str, donut_media):
    """The rels Target string for the donut PNG, if this slide references it."""
    if not donut_media:
        return None
    target = f"../media/{donut_media}"
    return target if f'Target="{target}"' in rels else None


# ---------------------------------------------------------------------------

def populate_google_slide(xml: str, rels: str, row: dict, month_year: str,
                          donut_part_name: str, donut_media, warnings: list):
    """Return (slide_xml, rels_xml, donut_pct or 'skip') for one campaign."""
    # 1. campaign name (widened) + reporting period
    span = sp_span_by_text(xml, "Campaign Name")
    block = widen_shape(set_run_text(xml[span[0]:span[1]], "Campaign Name", row["Campaign"]))
    xml = replace_span(xml, span, block)
    span = sp_span_by_text(xml, "Month Year")
    xml = replace_span(xml, span,
                       set_run_text(xml[span[0]:span[1]], "Month Year", month_year))

    # 2. stats table (Impressions | Clicks | CPC), black values
    i = xml.index("<a:t>Impressions</a:t>")
    ts = xml.rfind("<p:graphicFrame>", 0, i)
    te = xml.index("</p:graphicFrame>", i) + len("</p:graphicFrame>")
    stats = fill_value_cells(xml[ts:te],
                             [fmt.comma_int(row["Impressions"]),
                              fmt.comma_int(row["Clicks"]), row["CPC"]])
    xml = xml[:ts] + stats + xml[te:]

    # 3. top performing box: 2 days, 2 times, 4 keywords into existing bullets
    span = sp_span_by_text(xml, "Top Performing Days of the Week")
    block = fill_bullet_paras(xml[span[0]:span[1]],
                              [row.get("Top_Day_1"), row.get("Top_Day_2"),
                               row.get("Top_Time_1"), row.get("Top_Time_2"),
                               row.get("Keyword_1"), row.get("Keyword_2"),
                               row.get("Keyword_3"), row.get("Keyword_4")],
                              sz=1203)
    xml = replace_span(xml, span, block)

    # 4. insights FIRST, then the donut % box — both hold "00.00%" (see rules)
    pct_str = str(row.get("Top_of_Page", "—"))
    pct = _parse_pct(pct_str)
    span = sp_span_by_text(xml, "Insights")
    block = xml[span[0]:span[1]]
    if pct is None:
        block = set_run_text(block, "Sponsored ads showed up ",
                             "Not enough data to calculate top of page rate.")
        block = set_run_text(block, "00.00%", "")
        block = set_run_text(block, " at the top of the page.", "")
    else:
        block = set_run_text(block, "00.00%", pct_str)
    xml = replace_span(xml, span, block)

    # 5. donut % label (the remaining 00.00%) + per-slide donut PNG via rels
    donut_target = _donut_target(rels, donut_media)
    if donut_target is None:
        warnings.append(f"{row['Campaign']}: no 340x340 donut blipFill on the "
                        f"google slide — donut/% skipped")
        return xml, rels, "skip"
    xml = xml.replace("<a:t>00.00%</a:t>",
                      f"<a:t>{esc(pct_str if pct is not None else '—')}</a:t>", 1)
    rels = rels.replace(f'Target="{donut_target}"',
                        f'Target="../media/{donut_part_name.rsplit("/", 1)[1]}"', 1)
    return xml, rels, pct


def build_google_slides(template_path, google_output, deck_path, month_year, out_path):
    """Insert + populate one Google slide per Google_Output campaign into the
    TTD-populated deck, each immediately after its fuzzy-matched Display
    slide. Campaigns with no matching Display slide are dropped (no slide).
    Returns a summary dict with the pairing, drops, and any warnings."""
    parts = load_parts(deck_path)
    ordered = ordered_slide_parts(parts)
    donut_media = _find_donut_media(parts)

    # Slides before the first Display slide (e.g. the 3.0 budget/divider at
    # position 1) are leading blanks that must stay at the front. Everything
    # after the Display block that isn't Display/blank-Google is trailing
    # (LinkedIn, Meta) — both groups pass through untouched.
    first_display = next((i for i, n in enumerate(ordered)
                          if "DISPLAY ADS" in parts[n].decode()), 0)
    leading = ordered[:first_display]

    display_parts, blank_google, trailing = [], None, []
    for name in ordered[first_display:]:
        xml = parts[name].decode()
        if "DISPLAY ADS" in xml:
            display_parts.append(name)
        elif "GOOGLE ADS" in xml and ">Campaign Name<" in xml:
            blank_google = name
        else:
            trailing.append(name)                # LinkedIn, Meta blanks
    if blank_google is None:
        raise ValueError("deck has no blank GOOGLE ADS template slide")

    titles = [_display_title(parts[n].decode()) for n in display_parts]
    g_xml = parts[blank_google].decode()
    g_rels = parts[slide_rels_name(blank_google)].decode()

    # populate one google slide per MATCHED campaign; campaigns with no TTD
    # Display counterpart produce NO slide (they're reported as dropped).
    inserts = {i: [] for i in range(len(display_parts))}
    dropped, media, warnings, pairing = [], {}, [], []
    for k, row in enumerate(google_output, 1):
        idx = match_display_slide(row["Campaign"], titles)
        if idx is None:
            dropped.append(row["Campaign"])
            pairing.append({"google": row["Campaign"], "after_display": None})
            continue
        donut_part = f"ppt/media/donut_g{k}.png"
        xml, rels, pct = populate_google_slide(g_xml, g_rels, row, month_year,
                                               donut_part, donut_media, warnings)
        if pct != "skip":
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                generate_donut_png(pct, tf.name)
                media[donut_part] = Path(tf.name).read_bytes()
            Path(tf.name).unlink()
        pairing.append({"google": row["Campaign"], "after_display": titles[idx]})
        inserts[idx].append((xml, rels))

    seq = [(parts[n].decode(), parts[slide_rels_name(n)].decode()) for n in leading]
    for i, name in enumerate(display_parts):
        seq.append((parts[name].decode(), parts[slide_rels_name(name)].decode()))
        seq.extend(inserts[i])
    for name in trailing:
        seq.append((parts[name].decode(), parts[slide_rels_name(name)].decode()))

    repack(parts, seq, out_path, extra_media=media)
    return {"slides": len(seq), "pairing": pairing, "warnings": warnings,
            "dropped": dropped}
