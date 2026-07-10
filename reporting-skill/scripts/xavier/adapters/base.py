"""
Data adapter interface. The transform/build layers depend ONLY on this
interface, never on Whatagraph directly — so swapping to a different API or
MCP later means writing one new adapter, not touching any logic.

Each method returns a list of dict rows: {"dimensions": {...}, "metrics": {...}}
mirroring Whatagraph's fetch-data shape, so downstream code is uniform.
"""
from __future__ import annotations
from abc import ABC, abstractmethod


class DataAdapter(ABC):
    def __init__(self, config: dict, date_from: str, date_till: str):
        self.config = config
        self.date_from = date_from
        self.date_till = date_till

    # --- TTD (Trade Desk) tabs -------------------------------------------
    @abstractmethod
    def get_campaign_data(self) -> list[dict]:
        """Campaign + Ad Group level: impressions, clicks, cost, Conv_01..07."""

    @abstractmethod
    def get_creatives_data(self) -> list[dict]:
        """Campaign + Creative: conversions."""

    @abstractmethod
    def get_day_data(self) -> list[dict]:
        """Campaign + Day of Week: conversions."""

    @abstractmethod
    def get_hour_data(self) -> list[dict]:
        """Campaign + Hour of Day: conversions."""

    @abstractmethod
    def get_browser_data(self) -> list[dict]:
        """Campaign + Browser: conversions."""

    @abstractmethod
    def get_device_data(self) -> list[dict]:
        """Campaign + Device Type: conversions."""

    @abstractmethod
    def get_inventory_data(self) -> list[dict]:
        """Campaign + Site + App Name: conversions, clicks, impressions."""

    @abstractmethod
    def get_geo_data(self) -> list[dict]:
        """Campaign + City: conversion slots 01..05."""

    # --- Google Ads -------------------------------------------------------
    @abstractmethod
    def get_google_performance(self) -> list[dict]:
        """Campaign + Day + Hour: impressions, clicks, CPC, conversions."""

    @abstractmethod
    def get_google_keywords(self) -> list[dict]:
        """Campaign + Keyword: clicks, conversions, impressions."""

    @abstractmethod
    def get_google_top_of_page(self) -> list[dict]:
        """Campaign + Display URL domain: top-of-page rate."""
