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

    # --- TTD conversion metrics ---------------------------------------------
    # Source 725979 does NOT expose pre-summed "Total Click + View Conversions"
    # fields. Each conversion slot is split into two component metrics that must
    # be fetched separately and summed:
    #
    #     conv_0N = 0N_click_conversion + 0N_view_through_conversion
    #
    # "All Last Click + View Conversions" (used for ranking creatives, days,
    # hours, browsers, device, sites) is the sum of every
    # NN_click_conversion + NN_view_through_conversion across all slots.
    # The NN_conversion_touch and *_revenue metric families are unused.
    CONV_SLOTS = ["01", "02", "03", "04", "07"]

    @classmethod
    def _conv_components(cls):
        return [f"{slot}_{kind}" for slot in cls.CONV_SLOTS
                for kind in ("click_conversion", "view_through_conversion")]

    @staticmethod
    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0

    def _sum_conv_components(self, rows, into_all=False):
        """Pop the raw click/view component metrics off each row and replace
        them with summed keys: per-slot conv_0N, or (into_all=True) a single
        all_conversions total. Components must be removed, not just added to —
        downstream helpers match any key containing "conv"."""
        for r in rows:
            m = r["metrics"]
            total = 0.0
            for slot in self.CONV_SLOTS:
                v = (self._num(m.pop(f"{slot}_click_conversion", 0)) +
                     self._num(m.pop(f"{slot}_view_through_conversion", 0)))
                total += v
                if not into_all:
                    m[f"conv_{slot}"] = v
            if into_all:
                m["all_conversions"] = total
        return rows

    def _ttd_all_conv(self, tab_key, extra_metrics=()):
        rows = self._ttd(tab_key, list(extra_metrics) + self._conv_components())
        return self._sum_conv_components(rows, into_all=True)

    def get_campaign_data(self):
        rows = self._ttd("campaign_data", ["impressions", "clicks", "cost"] + self._conv_components())
        return self._sum_conv_components(rows)

    def get_creatives_data(self):
        return self._ttd_all_conv("creatives_data")

    def get_day_data(self):
        return self._ttd_all_conv("day_data")

    def get_hour_data(self):
        return self._ttd_all_conv("hour_data")

    def get_browser_data(self):
        return self._ttd_all_conv("browser_data")

    def get_device_data(self):
        return self._ttd_all_conv("device_data")

    def get_inventory_data(self):
        return self._ttd_all_conv("inventory_data", ["clicks", "impressions"])

    def get_geo_data(self):
        # Geography ranks places per slot, so keep per-slot conv_0N keys here.
        # The place dimension (city vs metro) comes from geo_dimension in the
        # client config — metro while city-level generation is broken upstream.
        m = self.report_map["geo_data"]
        geo_dim = self.config.get("geo_dimension", "city")
        dims = [d for d in m["dimensions"] if d not in ("city", "metro")] + [geo_dim]
        rows = self._fetch(self.ttd_source, m["report_type"], dims, self._conv_components())
        return self._sum_conv_components(rows)

    # Google Ads — via source 725978, or override with the CSV adapter.
    # Field external_ids confirmed against the live source: day/hour are
    # segments.day_of_week (values like "TUESDAY") and segments.hour (int
    # 0-23); keyword text is ad_group_criterion.keyword.text; top-of-page is
    # metrics.top_impression_percentage on the campaign report (the metric is
    # not fetchable with a URL dimension on this source).
    def get_google_performance(self):
        return self._fetch(self.gads_source, "campaign",
                           ["campaign.name", "segments.day_of_week", "segments.hour"],
                           ["metrics.impressions", "metrics.clicks", "metrics.average_cpc", "metrics.conversions"])

    def get_google_keywords(self):
        return self._fetch(self.gads_source, "keyword_view",
                           ["campaign.name", "ad_group_criterion.keyword.text"],
                           ["metrics.clicks", "metrics.conversions", "metrics.impressions"])

    def get_google_top_of_page(self):
        return self._fetch(self.gads_source, "campaign",
                           ["campaign.name"],
                           ["metrics.top_impression_percentage"])
