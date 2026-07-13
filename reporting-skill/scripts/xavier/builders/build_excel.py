"""
Consolidated Excel deliverable for the Xavier monthly report.

Produces one workbook, Xavier_Report_<month>.xlsx, with three tabs mirroring
the pipeline's JSON structures:
  - "TTD_Output"    columns A-W (Campaign..Top Device); inactive campaigns
                    kept as greyed rows; SUM/ratio totals via formulas.
  - "Geography"     one row per campaign, grouped by section header rows, with
                    per-conversion-type metro pairs (Metro 1 / Metro 2).
  - "Google_Output" columns A-M (Campaign..Top of Page %); SUM totals.

Built with openpyxl. Numeric columns carry real number formats (comma / % / $),
and every total is a live formula (SUM, and CTR = clicks/impressions) so the
workbook recalculates correctly rather than storing hardcoded sums.
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# --- brand styling ---------------------------------------------------------
HEADER_FILL = PatternFill("solid", fgColor="0C2340")   # Xavier navy
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
SECTION_FILL = PatternFill("solid", fgColor="D9E1EC")   # light navy tint
SECTION_FONT = Font(color="0C2340", bold=True, size=11)
TOTAL_FILL = PatternFill("solid", fgColor="E7E9EC")     # light grey
TOTAL_FONT = Font(bold=True)
INACTIVE_FONT = Font(color="8A8A8A", italic=True)
INACTIVE_FILL = PatternFill("solid", fgColor="F2F2F2")
CENTER = Alignment(horizontal="center", vertical="center")
LEFT = Alignment(horizontal="left", vertical="center")

COMMA = "#,##0"
PCT = "0.00%"
MONEY = '"$"#,##0.00'


def _pct_to_num(s):
    """'0.05%' -> 0.0005; '—'/''/None -> None (blank cell)."""
    t = str(s).strip().rstrip("%")
    try:
        return float(t) / 100.0
    except (TypeError, ValueError):
        return None


def _money_to_num(s):
    """'$7.50' -> 7.5; junk -> None."""
    t = str(s).replace("$", "").replace(",", "").strip()
    try:
        return float(t)
    except (TypeError, ValueError):
        return None


def _style_header(ws, ncols, row=1):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER
    ws.freeze_panes = ws.cell(row=row + 1, column=1).coordinate


def _widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


# ---------------------------------------------------------------------------
# TTD_Output  (columns A-W)
# ---------------------------------------------------------------------------
# (header, json-key, number-format, width). Conv_07 is intentionally absent —
# it drives slide conversion-table rules but is not a TTD_Output column.
_TTD_COLS = [
    ("Campaign", "Campaign", None, 30),
    ("Impressions", "Impressions", COMMA, 13),
    ("Clicks", "Clicks", COMMA, 10),
    ("CTR", "CTR", PCT, 9),
    ("CPC", "CPC", MONEY, 10),
    ("Conv_01", "Conv_01", COMMA, 9),
    ("Conv_02", "Conv_02", COMMA, 9),
    ("Conv_03", "Conv_03", COMMA, 9),
    ("Conv_04", "Conv_04", COMMA, 9),
    ("Top Creative 1", "Top_Creative_1", None, 26),
    ("Top Creative 2", "Top_Creative_2", None, 26),
    ("Top Day 1", "Top_Day_1", None, 12),
    ("Top Day 2", "Top_Day_2", None, 12),
    ("Top Time 1", "Top_Time_1", None, 18),
    ("Top Time 2", "Top_Time_2", None, 18),
    ("Top Browser 1", "Top_Browser_1", None, 14),
    ("Top Browser 2", "Top_Browser_2", None, 14),
    ("Top Site 1", "Top_Site_1", None, 14),
    ("Top Site 2", "Top_Site_2", None, 14),
    ("Top Site 3", "Top_Site_3", None, 14),
    ("Top Site 4", "Top_Site_4", None, 14),
    ("Top Site 5", "Top_Site_5", None, 14),
    ("Top Device", "Top_Device", None, 14),
]
_TTD_NUMERIC = {"Impressions", "Clicks", "Conv_01", "Conv_02", "Conv_03", "Conv_04"}


def _build_ttd_sheet(ws, ttd_output):
    ws.title = "TTD_Output"
    for c, (head, *_ ) in enumerate(_TTD_COLS, 1):
        ws.cell(row=1, column=c, value=head)
    _style_header(ws, len(_TTD_COLS))
    _widths(ws, [w for *_, w in _TTD_COLS])

    r = 2
    first_data = r
    for row in ttd_output:
        inactive = bool(row.get("_inactive"))
        for c, (head, key, fmt, _) in enumerate(_TTD_COLS, 1):
            cell = ws.cell(row=r, column=c)
            if inactive and key != "Campaign":
                val = None
            elif key == "CTR":
                val = _pct_to_num(row.get(key))
            elif key == "CPC":
                val = _money_to_num(row.get(key))
            elif key in _TTD_NUMERIC:
                val = row.get(key)
            else:
                val = row.get(key)
            cell.value = val
            if fmt and val is not None:
                cell.number_format = fmt
            cell.alignment = LEFT if c == 1 else CENTER
            if inactive:
                cell.font = INACTIVE_FONT
                cell.fill = INACTIVE_FILL
        r += 1
    last_data = r - 1

    # totals row: SUM formulas for summable columns; CTR as a live ratio
    tot = r
    ws.cell(row=tot, column=1, value="TOTAL")
    col_of = {key: c for c, (_, key, _, _) in enumerate(_TTD_COLS, 1)}
    if last_data >= first_data:
        for key in _TTD_NUMERIC:
            c = col_of[key]; L = get_column_letter(c)
            cell = ws.cell(row=tot, column=c, value=f"=SUM({L}{first_data}:{L}{last_data})")
            cell.number_format = COMMA
        imp_L = get_column_letter(col_of["Impressions"])
        clk_L = get_column_letter(col_of["Clicks"])
        ctr = ws.cell(row=tot, column=col_of["CTR"],
                      value=f'=IF({imp_L}{tot}=0,0,{clk_L}{tot}/{imp_L}{tot})')
        ctr.number_format = PCT
    for c in range(1, len(_TTD_COLS) + 1):
        ws.cell(row=tot, column=c).fill = TOTAL_FILL
        ws.cell(row=tot, column=c).font = TOTAL_FONT
        ws.cell(row=tot, column=c).alignment = LEFT if c == 1 else CENTER


# ---------------------------------------------------------------------------
# Geography  (section header rows + one row per campaign)
# ---------------------------------------------------------------------------
def _build_geo_sheet(ws, geography):
    ws.title = "Geography"
    max_pairs = max((len(e["pairs"]) for sec in geography.values() for e in sec),
                    default=0)
    max_pairs = max(max_pairs, 1)
    ncols = 1 + 3 * max_pairs

    headers = ["Campaign"]
    for _ in range(max_pairs):
        headers += ["Conversion Type", "Metro 1", "Metro 2"]
    for c, h in enumerate(headers, 1):
        ws.cell(row=1, column=c, value=h)
    _style_header(ws, ncols)

    widths = [30] + [16, 20, 20] * max_pairs
    _widths(ws, widths)

    r = 2
    for section, entries in geography.items():
        # section header row (merged, labeled) — matches Geography_Top_Cities layout
        ws.cell(row=r, column=1, value=section)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncols)
        sc = ws.cell(row=r, column=1)
        sc.fill = SECTION_FILL
        sc.font = SECTION_FONT
        sc.alignment = LEFT
        r += 1
        for e in entries:
            ws.cell(row=r, column=1, value=e["Campaign"]).alignment = LEFT
            c = 2
            for p in e["pairs"]:
                ws.cell(row=r, column=c, value=p.get("label")).alignment = CENTER
                ws.cell(row=r, column=c + 1, value=p.get("city_1") or "—").alignment = CENTER
                ws.cell(row=r, column=c + 2, value=p.get("city_2") or "—").alignment = CENTER
                c += 3
            r += 1


# ---------------------------------------------------------------------------
# Google_Output  (columns A-M)
# ---------------------------------------------------------------------------
_G_COLS = [
    ("Campaign", "Campaign", None, 34),
    ("Impressions", "Impressions", COMMA, 13),
    ("Clicks", "Clicks", COMMA, 10),
    ("CPC", "CPC", MONEY, 10),
    ("Top Day 1", "Top_Day_1", None, 12),
    ("Top Day 2", "Top_Day_2", None, 12),
    ("Top Time 1", "Top_Time_1", None, 18),
    ("Top Time 2", "Top_Time_2", None, 18),
    ("Keyword 1", "Keyword_1", None, 26),
    ("Keyword 2", "Keyword_2", None, 26),
    ("Keyword 3", "Keyword_3", None, 26),
    ("Keyword 4", "Keyword_4", None, 26),
    ("Top of Page %", "Top_of_Page", PCT, 13),
]
_G_NUMERIC = {"Impressions", "Clicks"}


def _build_google_sheet(ws, google_output):
    ws.title = "Google_Output"
    for c, (head, *_) in enumerate(_G_COLS, 1):
        ws.cell(row=1, column=c, value=head)
    _style_header(ws, len(_G_COLS))
    _widths(ws, [w for *_, w in _G_COLS])

    r = 2
    first_data = r
    for row in google_output:
        for c, (head, key, fmt, _) in enumerate(_G_COLS, 1):
            cell = ws.cell(row=r, column=c)
            if key == "CPC":
                val = _money_to_num(row.get(key))
            elif key == "Top_of_Page":
                val = _pct_to_num(row.get(key))
            else:
                val = row.get(key)
            cell.value = val
            if fmt and val is not None:
                cell.number_format = fmt
            cell.alignment = LEFT if c == 1 else CENTER
        r += 1
    last_data = r - 1

    tot = r
    ws.cell(row=tot, column=1, value="TOTAL")
    col_of = {key: c for c, (_, key, _, _) in enumerate(_G_COLS, 1)}
    if last_data >= first_data:
        for key in _G_NUMERIC:
            c = col_of[key]; L = get_column_letter(c)
            cell = ws.cell(row=tot, column=c, value=f"=SUM({L}{first_data}:{L}{last_data})")
            cell.number_format = COMMA
    for c in range(1, len(_G_COLS) + 1):
        ws.cell(row=tot, column=c).fill = TOTAL_FILL
        ws.cell(row=tot, column=c).font = TOTAL_FONT
        ws.cell(row=tot, column=c).alignment = LEFT if c == 1 else CENTER


def build_excel(ttd_output, geography, google_output, month_label, out_path):
    """Write the consolidated three-tab workbook. Returns out_path."""
    wb = Workbook()
    _build_ttd_sheet(wb.active, ttd_output)
    _build_geo_sheet(wb.create_sheet("Geography"), geography)
    _build_google_sheet(wb.create_sheet("Google_Output"), google_output)
    wb.save(out_path)
    return out_path
