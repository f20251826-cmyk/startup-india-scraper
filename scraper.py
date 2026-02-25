"""
Startup India API Scraper
=========================
Hits the /sih/api/noauth/search/profiles endpoint, extracts startup data,
and appends results page-by-page to a CSV file.

No cookies are required — the API is behind AWS CloudFront and only
needs proper HTTP headers (Origin, Referer, Content-Type).
"""

import csv
import json
import os
import random
import time
import threading
from datetime import datetime

import requests


# ── CSV config ────────────────────────────────────────────────────────────────
CSV_FILE = "startup_india_data.csv"
CSV_FIELDS = [
    "name",
    "industry",
    "sector",
    "city",
    "state",
    "stage",
    "registered_on",
    "service_area",
]

API_URL = "https://api.startupindia.gov.in/sih/api/noauth/search/profiles"


class StartupIndiaScraper:
    """Scraper for the Startup India profiles search API."""

    def __init__(self, cooldown_seconds: float = 3.0, cookies: dict | None = None):
        """
        Parameters
        ----------
        cooldown_seconds : float
            Base delay between page requests (anti-ban).
        cookies : dict | None
            Optional cookies dict.  No longer required by the API, but
            kept for backward-compatibility with the Streamlit dashboard.
        """
        self.cooldown_seconds = cooldown_seconds

        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Linux; Android 13; Pixel 7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Mobile Safari/537.36"
            ),
            "Origin": "https://www.startupindia.gov.in",
            "Referer": "https://www.startupindia.gov.in/",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        self.session = requests.Session()
        self.session.headers.update(self.headers)
        if cookies:
            self.session.cookies.update(cookies)

        # Ensure CSV exists with a header row
        if not os.path.exists(CSV_FILE):
            with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
                writer.writeheader()

    # ── Payload builder ───────────────────────────────────────────────────────
    @staticmethod
    def _build_payload(page: int) -> dict:
        return {
            "query": "",
            "focusSector": False,
            "industries": [],
            "sectors": [],
            "states": [],
            "cities": [],
            "stages": [],
            "badges": [],
            "roles": ["Startup"],
            "page": page,
            "sort": {
                "orders": [
                    {"field": "registeredOn", "direction": "DESC"}
                ]
            },
            "dpiitRecogniseUser": True,
        }

    # ── Record extraction ─────────────────────────────────────────────────────
    @staticmethod
    def _extract_records(response_json: dict) -> list[dict]:
        """Flatten API response into a list of flat dicts.

        The API now returns items at the top level (not nested under
        'profile'), and fields like industries/sectors/stages are arrays.
        """
        records = []
        content = response_json.get("content", [])
        for item in content:
            if not isinstance(item, dict):
                continue

            # industries, sectors, stages are now arrays — join them
            industries = item.get("industries", []) or []
            sectors = item.get("sectors", []) or []
            stages = item.get("stages", []) or []

            records.append(
                {
                    "name": item.get("name", ""),
                    "industry": ", ".join(industries) if industries else "",
                    "sector": ", ".join(sectors) if sectors else "",
                    "city": item.get("city", ""),
                    "state": item.get("state", ""),
                    "stage": ", ".join(stages) if stages else "",
                    "registered_on": item.get("registeredOn", ""),
                    "service_area": item.get("country", ""),
                }
            )
        return records

    # ── Single-page scrape ────────────────────────────────────────────────────
    def scrape_page(self, page: int) -> tuple[int, int]:
        """
        Scrape a single page.
        Returns (records_scraped, total_pages).
        """
        payload = self._build_payload(page)
        response = self.session.post(API_URL, json=payload, timeout=30)
        response.raise_for_status()
        data = response.json()

        records = self._extract_records(data)

        # Append immediately to CSV (flush per page — crash-safe)
        with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writerows(records)

        total_pages = data.get("totalPages", 0)
        return len(records), total_pages

    # ── Main loop (for Streamlit dashboard) ───────────────────────────────────
    def run(
        self,
        start_page: int,
        stop_event: threading.Event,
        cooldown_ref: list,      # mutable container so UI slider updates propagate
        page_counter: list,      # [current_page]
        total_counter: list,     # [total_records_scraped]
        status_ref: list,        # [status_string]
    ):
        """
        Scraping loop designed to be run in a background thread.

        Parameters
        ----------
        start_page      : first page number (0-indexed)
        stop_event      : set this Event to request graceful stop
        cooldown_ref    : single-element list [float] — updated by the UI slider
        page_counter    : single-element list [int]   — current page
        total_counter   : single-element list [int]   — total records scraped
        status_ref      : single-element list [str]   — status message
        """
        page = start_page
        while not stop_event.is_set():
            try:
                status_ref[0] = f"Scraping page {page}…"
                count, total_pages = self.scrape_page(page)
                page_counter[0] = page
                total_counter[0] += count

                # If there are no more pages, stop
                if page >= total_pages - 1:
                    status_ref[0] = f"✅ Finished — all {total_pages} pages scraped."
                    break

                page += 1

                # Anti-ban: cooldown + jitter
                sleep_time = cooldown_ref[0] + random.uniform(0.5, 1.5)
                status_ref[0] = f"Sleeping {sleep_time:.1f}s before page {page}…"

                # Sleep in small increments so we can respond to stop_event quickly
                slept = 0.0
                while slept < sleep_time and not stop_event.is_set():
                    time.sleep(0.25)
                    slept += 0.25

            except requests.exceptions.RequestException as exc:
                status_ref[0] = f"⚠️ Request error on page {page}: {exc}"
                # Back off and retry
                time.sleep(cooldown_ref[0] * 2)
            except Exception as exc:
                status_ref[0] = f"❌ Fatal error on page {page}: {exc}"
                break

        if stop_event.is_set():
            status_ref[0] = "🛑 Stopped by user."
