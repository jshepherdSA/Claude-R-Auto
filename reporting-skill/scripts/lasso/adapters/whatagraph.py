"""
Whatagraph adapter for the Lasso pipeline. Same fetch/retry mechanics as the
Xavier adapter, but no conversion metrics — TTD tabs pull impressions/clicks
(+cost on the ad-group tab) grouped by ad_group, since each behavioral ad
group is one community.

When running inside claude.ai chat, route fetches through the MCP fetch-data
tool instead; this class isolates that choice so the rest of the pipeline
never needs to know which path was used.
"""
from __future__ import annotations
import os
import time

import requests

BASE_URL = "https://api.whatagraph.com/v1"


class LassoWhatagraphAdapter:
    def __init__(self, config: dict, date_from: str, date_till: str):
        self.config = config
        self.date_from = date_from
        self.date_till = date_till
        self.api_key = os.environ.get("WHATAGRAPH_API_KEY")
        if not self.api_key:
            raise RuntimeError("Set WHATAGRAPH_API_KEY in the environment.")
        self.ttd_source = config["sources"]["trade_desk"]["source_id"]
        self.gads_source = config["sources"]["google_ads"]["source_id"]
        self.report_map = config["ttd_report_map"]

    # cost metric id on TTD (renamed to "cost" in returned rows)
    COST_METRIC = "advertiser_cost_adv_currency"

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
            if err.get("category") not in ("data_not_ready",):
                raise RuntimeError(f"fetch-data failed ({report_type}): {err}")
        raise RuntimeError(f"'{report_type}' not ready after retries on source {source_id}")

    def _ttd(self, tab_key, metrics):
        m = self.report_map[tab_key]
        rows = self._fetch(self.ttd_source, m["report_type"], m["dimensions"], metrics)
        return self._rename(rows, {self.COST_METRIC: "cost", "app": "app_name"})

    @staticmethod
    def _rename(rows, mapping):
        for r in rows:
            for src, dst in mapping.items():
                if src in r["metrics"]:
                    r["metrics"][dst] = r["metrics"].pop(src)
                if src in r["dimensions"]:
                    r["dimensions"][dst] = r["dimensions"].pop(src)
        return rows

    # --- TTD tabs (grouped by ad_group) -------------------------------------
    def get_adgroup_data(self):
        return self._ttd("adgroup_data", ["impressions", "clicks", self.COST_METRIC])

    def get_creatives_data(self):
        return self._ttd("creatives_data", ["impressions", "clicks"])

    def get_day_data(self):
        return self._ttd("day_data", ["impressions", "clicks"])

    def get_hour_data(self):
        return self._ttd("hour_data", ["impressions", "clicks"])

    def get_site_data(self):
        return self._ttd("site_data", ["impressions", "clicks"])

    # --- Google Ads ---------------------------------------------------------
    def get_google_performance(self):
        return self._fetch(self.gads_source, "campaign",
                           ["campaign.name", "segments.day_of_week", "segments.hour"],
                           ["metrics.impressions", "metrics.clicks", "metrics.average_cpc"])

    def get_google_keywords(self):
        return self._fetch(self.gads_source, "keyword_view",
                           ["campaign.name", "ad_group_criterion.keyword.text"],
                           ["metrics.clicks", "metrics.impressions"])

    def get_google_top_of_page(self):
        return self._fetch(self.gads_source, "campaign",
                           ["campaign.name"],
                           ["metrics.top_impression_percentage"])
