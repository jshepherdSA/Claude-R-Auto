r"""
Builder for Prompt 4: populate Google Ads slides.

Pairs each Google campaign with its TTD Display slide (fuzzy match), inserts
the Google slide immediately after, and populates stats, Top Performing box
(TextBox 14), the donut chart, top-of-page % text, and the Insights box.

===========================================================================
CRITICAL RULES specific to the Google slide (in addition to the shared
PPTX rules in populate_ttd_slides.py)
===========================================================================
- DONUT IS NOT A <p:pic>. It's a <p:sp> with a custGeom and an <a:blipFill>
  referencing a 340x340 PNG, linked via rId8 in that slide's .rels (not rId4).
  Find it by scanning <p:sp> for a blipFill referencing a 340x340 PNG.
- Each Google slide needs its OWN donut PNG. Do not share files across slides;
  copy so each can be updated independently. Register new PNGs in
  [Content_Types].xml.
- TOP PERFORMING box: locate <p:txBody> that follows name="TextBox 14".
  Body tag is <p:txBody>, not <a:txBody>. Rebuild: Days header + 2 values
  (Mon->Sun), spacer, Times header + 2 values (earliest->latest), empty para,
  Keywords header + up to 4 values.
  Bullets: Days/Times use &#xFFED; (filled square) marL=493794 indent=-123448
  lvl=3 spcPts=1689; Keywords use &#x26AC; (medium circle) marL=284388
  indent=-94796 lvl=2 spcPts=1448. Headers sz=1206 spcPts=1689.
- INSIGHTS box: locate <p:txBody> after name="TextBox 15". Two paragraphs;
  para 2 has three runs — "Sponsored ads showed up " (regular) + "<pct>"
  (bold 78B3DC) + " at the top of the page." (regular). If —/None:
  "Not enough data to calculate top of page rate."
- STATS data row text color 000000 (black) on the light grey background.
- If no 340x340 blipFill exists, skip donut/%/insights for that slide and
  log a warning with the campaign name.
===========================================================================
"""
from __future__ import annotations

import math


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


def build_google_slides(template_path, google_output, deck_path, month_year, out_path):
    """Insert + populate Google slides. Requires the real (TTD-populated) deck
    and template; see module docstring for the XML rules."""
    raise NotImplementedError(
        "Wire this to python-pptx + the TTD-populated deck. Pairing, stats, "
        "donut generation (generate_donut_png is ready), and text content are "
        "specified; only the XML splicing against confirmed shape names remains."
    )
