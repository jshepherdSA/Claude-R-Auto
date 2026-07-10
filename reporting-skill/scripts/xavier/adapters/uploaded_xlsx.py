"""
Fallback adapter: reads the single 8-tab TTD .xlsx export (the original
manual workflow) plus the Google Ads CSV folder. Same interface as the
Whatagraph adapter, so the logic layer doesn't care which is used.

Useful when a month's data comes as a manual export, or for validating the
API adapter's output against a known-good file.
"""
from __future__ import annotations
from pathlib import Path

import pandas as pd

from .base import DataAdapter


# maps the workbook's human column names to the canonical lowercase dimension
# keys the transform layer expects (same keys the Whatagraph adapter emits)
_DIM_ALIAS = {
    "Campaign": "campaign", "Ad Group": "ad_group", "Creative": "creative",
    "User Day Of Week": "day_of_week", "User Hour Of Day": "report_hour_utc",
    "Browser": "browser", "Device Type": "device_type",
    "Site": "site", "App Name": "app_name", "City": "city",
}


def _rows_from_df(df: pd.DataFrame, dim_cols: list[str], metric_cols: list[str]) -> list[dict]:
    out = []
    for _, r in df.iterrows():
        out.append({
            "dimensions": {_DIM_ALIAS.get(c, c): r[c] for c in dim_cols if c in df.columns},
            "metrics": {c: r[c] for c in metric_cols if c in df.columns},
        })
    return out


class UploadedXlsxAdapter(DataAdapter):
    def __init__(self, config, date_from, date_till, ttd_xlsx_path: str, gads_csv_dir: str | None = None):
        super().__init__(config, date_from, date_till)
        self.tabs = pd.read_excel(ttd_xlsx_path, sheet_name=None)
        self.gads_csv_dir = Path(gads_csv_dir) if gads_csv_dir else None

    def _tab(self, name):
        if name not in self.tabs:
            raise KeyError(f"Tab '{name}' not found in TTD workbook. Tabs: {list(self.tabs)}")
        return self.tabs[name]

    def get_campaign_data(self):
        df = self._tab("Campaign_data")
        return _rows_from_df(df, ["Campaign", "Ad Group"], [c for c in df.columns if c not in ("Campaign", "Ad Group")])

    def get_creatives_data(self):
        df = self._tab("Creatives_data")
        return _rows_from_df(df, ["Campaign", "Creative"], ["All Last Click + View Conversions"])

    def get_day_data(self):
        df = self._tab("Day_data")
        return _rows_from_df(df, ["Campaign", "User Day Of Week"], ["All Last Click + View Conversions"])

    def get_hour_data(self):
        df = self._tab("Hour_data")
        return _rows_from_df(df, ["Campaign", "User Hour Of Day"], ["All Last Click + View Conversions"])

    def get_browser_data(self):
        df = self._tab("Browser_data")
        return _rows_from_df(df, ["Campaign", "Browser"], ["All Last Click + View Conversions"])

    def get_device_data(self):
        df = self._tab("Device_data")
        return _rows_from_df(df, ["Campaign", "Device Type"], ["All Last Click + View Conversions"])

    def get_inventory_data(self):
        df = self._tab("Inventory_data")
        return _rows_from_df(df, ["Campaign", "Site", "App Name"],
                             ["All Last Click + View Conversions", "Clicks", "Impressions"])

    def get_geo_data(self):
        df = self._tab("Geo_data")
        conv_cols = [c for c in df.columns if "Total Click + View Conversions" in str(c)]
        return _rows_from_df(df, ["Campaign", "City"], conv_cols)

    # Google Ads CSVs (UTF-16 LE, tab-delimited, 3 header rows to skip)
    def _read_google_csv(self, filename_contains):
        if not self.gads_csv_dir:
            return []
        for path in self.gads_csv_dir.glob("*.csv"):
            if filename_contains.lower() in path.name.lower():
                df = pd.read_csv(path, sep="\t", encoding="utf-16-le", skiprows=3)
                return df
        return []

    def get_google_performance(self):
        df = self._read_google_csv("Standard_1")
        if len(df) == 0:
            return []
        return _rows_from_df(df, [c for c in df.columns if df[c].dtype == object],
                             [c for c in df.columns if df[c].dtype != object])

    def get_google_keywords(self):
        df = self._read_google_csv("Keywords")
        return [] if len(df) == 0 else _rows_from_df(df, list(df.columns[:2]), list(df.columns[2:]))

    def get_google_top_of_page(self):
        df = self._read_google_csv("ToP")
        return [] if len(df) == 0 else _rows_from_df(df, list(df.columns[:2]), list(df.columns[2:]))
