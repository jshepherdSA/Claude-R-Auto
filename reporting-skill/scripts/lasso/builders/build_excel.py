"""
Consolidated Lasso workbook: two tabs (Display_Output, Google_Output). No
geography tab. Reuses Xavier's Excel styling + number-format helpers; totals
are live SUM/ratio formulas.
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from xavier.builders.build_excel import (
    HEADER_FILL, HEADER_FONT, TOTAL_FILL, TOTAL_FONT, CENTER, LEFT,
    COMMA, PCT, MONEY, _pct_to_num, _money_to_num, _style_header, _widths,
)

_DISPLAY_COLS = [
    ("Community", "Community", None, 24),
    ("State", "State", None, 14),
    ("Impressions", "Impressions", COMMA, 13),
    ("Clicks", "Clicks", COMMA, 10),
    ("CTR", "CTR", PCT, 9),
    ("CPC", "CPC", MONEY, 10),
    ("Top Site 1", "Top_Site_1", None, 14),
    ("Top Site 2", "Top_Site_2", None, 14),
    ("Top Site 3", "Top_Site_3", None, 14),
    ("Top Site 4", "Top_Site_4", None, 14),
    ("Top Site 5", "Top_Site_5", None, 14),
    ("Top Creative 1", "Top_Creative_1", None, 22),
    ("Top Creative 2", "Top_Creative_2", None, 22),
    ("Top Time 1", "Top_Time_1", None, 18),
    ("Top Time 2", "Top_Time_2", None, 18),
    ("Top Day 1", "Top_Day_1", None, 12),
    ("Top Day 2", "Top_Day_2", None, 12),
]
_G_COLS = [
    ("Community", "Community", None, 24),
    ("Google Campaign", "Campaign", None, 28),
    ("Impressions", "Impressions", COMMA, 13),
    ("Clicks", "Clicks", COMMA, 10),
    ("CTR", "CTR", PCT, 9),
    ("CPC", "CPC", MONEY, 10),
    ("Top Day 1", "Top_Day_1", None, 12),
    ("Top Day 2", "Top_Day_2", None, 12),
    ("Top Time 1", "Top_Time_1", None, 18),
    ("Top Time 2", "Top_Time_2", None, 18),
    ("Keyword 1", "Keyword_1", None, 24),
    ("Keyword 2", "Keyword_2", None, 24),
    ("Keyword 3", "Keyword_3", None, 24),
    ("Keyword 4", "Keyword_4", None, 24),
    ("Top of Page %", "Top_of_Page", PCT, 13),
]


def _write_sheet(ws, cols, rows, numeric_keys, ctr_key=None):
    for c, (head, *_) in enumerate(cols, 1):
        ws.cell(row=1, column=c, value=head)
    _style_header(ws, len(cols))
    _widths(ws, [w for *_, w in cols])

    r = 2
    first = r
    for row in rows:
        for c, (head, key, fmt, _) in enumerate(cols, 1):
            cell = ws.cell(row=r, column=c)
            if key == "CTR" or key == "Top_of_Page":
                val = _pct_to_num(row.get(key))
            elif key == "CPC":
                val = _money_to_num(row.get(key))
            else:
                val = row.get(key)
            cell.value = val
            if fmt and val is not None:
                cell.number_format = fmt
            cell.alignment = LEFT if c == 1 else CENTER
        r += 1
    last = r - 1

    tot = r
    ws.cell(row=tot, column=1, value="TOTAL")
    col_of = {key: c for c, (_, key, _, _) in enumerate(cols, 1)}
    if last >= first:
        for key in numeric_keys:
            L = get_column_letter(col_of[key])
            cell = ws.cell(row=tot, column=col_of[key], value=f"=SUM({L}{first}:{L}{last})")
            cell.number_format = COMMA
        if ctr_key:
            imp_L = get_column_letter(col_of["Impressions"])
            clk_L = get_column_letter(col_of["Clicks"])
            cc = ws.cell(row=tot, column=col_of[ctr_key],
                         value=f'=IF({imp_L}{tot}=0,0,{clk_L}{tot}/{imp_L}{tot})')
            cc.number_format = PCT
    for c in range(1, len(cols) + 1):
        ws.cell(row=tot, column=c).fill = TOTAL_FILL
        ws.cell(row=tot, column=c).font = TOTAL_FONT
        ws.cell(row=tot, column=c).alignment = LEFT if c == 1 else CENTER


def build_excel(display_rows, google_rows, month_label, out_path):
    wb = Workbook()
    _write_sheet(wb.active, _DISPLAY_COLS, display_rows, ["Impressions", "Clicks"], ctr_key="CTR")
    wb.active.title = "Display_Output"
    _write_sheet(wb.create_sheet("Google_Output"), _G_COLS, google_rows,
                 ["Impressions", "Clicks"], ctr_key="CTR")
    wb.save(out_path)
    return out_path
