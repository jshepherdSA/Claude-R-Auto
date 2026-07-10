"""
Whatagraph implementation of the DataAdapter interface.

Uses the report-type mapping in the client config (ttd_report_map) confirmed
against source 725979. Includes the "data not ready" retry/backoff behavior.

NOTE: The exact REST endpoint/auth shape should be confirmed against current
Whatagraph API docs. When running inside claude.ai chat you can instead route
these through the MCP fetch-data tool; this class isolates that choice so the
rest of the pipeline never needs to know which path was used.
"""
from __future__ import annotations
import os
import time

import requests

from .base import DataAdapter

BASE_URL = "https://api.whatagraph.com/v1"


class WhatagraphAdapter(DataAdapter):
    def __init__(self, config: dict, date_from: str, date_till: str):
        super().__init__(config, date_from, date_till)
        self.api_key = os.environ.get("WHATAGRAPH_API_KEY")
        if not self.api_key:
            raise RuntimeError("Set WHATAGRAPH_API_KEY in the environment.")
        self.ttd_source = config["sources"]["trade_desk"]["source_id"]
        self.gads_source = config["sources"]["google_ads"]["source_id"]
        self.report_map = config["ttd_report_map"]

    def _fetch(self, source_id, report_type, dimensions, metrics, max_retries=3):
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "source_id": source_id,
            "report_type": report_type,
            "dimensions": dimensions,
            "metrics": metrics,
            "from": self.date_from,
            "till": self.date_till,
            "limit": 1000,
        }
        for attempt, delay in enumerate([0, 10, 30, 60][: max_retries + 1]):
            if delay:
                time.sleep(delay)
            resp = requests.post(f"{BASE_URL}/fetch-data", json=payload, headers=headers)
            data = resp.json()
            if data.get("success"):
                return data.get("data", {}).get("rows", [])
            err = data.get("error", {})
            if err.get("category") != "data_not_ready":
                raise RuntimeError(f"fetch-data failed ({report_type}): {err}")
        raise RuntimeError(f"'{report_type}' not ready after retries on source {source_id}")

    def _ttd(self, tab_key, metrics):
        m = self.report_map[tab_key]
        return self._fetch(self.ttd_source, m["report_type"], m["dimensions"], metrics)

    # Conversion metric ids vary per TTD account; these are placeholders to be
    # confirmed via list_dimensions_and_metrics. Impressions/clicks confirmed.
    CONV_METRICS = ["conv_01", "conv_02", "conv_03", "conv_04", "conv_07"]

    def get_campaign_data(self):
        return self._ttd("campaign_data", ["impressions", "clicks", "cost"] + self.CONV_METRICS)

    def get_creatives_data(self):
        return self._ttd("creatives_data", ["all_conversions"])

    def get_day_data(self):
        return self._ttd("day_data", ["all_conversions"])

    def get_hour_data(self):
        return self._ttd("hour_data", ["all_conversions"])

    def get_browser_data(self):
        return self._ttd("browser_data", ["all_conversions"])

    def get_device_data(self):
        return self._ttd("device_data", ["all_conversions"])

    def get_inventory_data(self):
        return self._ttd("inventory_data", ["all_conversions", "clicks", "impressions"])

    def get_geo_data(self):
        return self._ttd("geo_data", ["conv_01", "conv_02", "conv_03", "conv_04", "conv_05"])

    # Google Ads — via source 725978, or override with the CSV adapter
    def get_google_performance(self):
        return self._fetch(self.gads_source, "campaign",
                           ["campaign.name", "day_of_week", "hour_of_day"],
                           ["metrics.impressions", "metrics.clicks", "metrics.average_cpc", "metrics.conversions"])

    def get_google_keywords(self):
        return self._fetch(self.gads_source, "keyword_view",
                           ["campaign.name", "keyword"],
                           ["metrics.clicks", "metrics.conversions", "metrics.impressions"])

    def get_google_top_of_page(self):
        return self._fetch(self.gads_source, "detail_placement_view",
                           ["campaign.name", "display_url"],
                           ["metrics.top_of_page_rate"])
