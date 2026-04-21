"""
Tofler Director/Founder Scraper
================================
Reads startup names from the Startup India CSV, searches each on Tofler.in
using Selenium, then extracts director/founder names from the company page
using requests + BeautifulSoup.

Usage:  python tofler_scraper.py
"""

import csv
import os
import re
import sys
import time
import random
from datetime import datetime

import requests
import pandas as pd
from bs4 import BeautifulSoup

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options

try:
    from webdriver_manager.chrome import ChromeDriverManager
except ImportError:
    print("ERROR: 'webdriver-manager' not installed.\n   Run: pip install webdriver-manager")
    sys.exit(1)

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.prompt import Prompt, IntPrompt, Confirm
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False

# ── Config ────────────────────────────────────────────────────────────────────
INPUT_CSV = "startup_india_data.csv"
OUTPUT_CSV = "founders_data.csv"
COOLDOWN_MIN = 3          # min seconds between Tofler requests
COOLDOWN_MAX = 6          # max seconds between Tofler requests
TOFLER_BASE = "https://www.tofler.in"

OUTPUT_FIELDS = [
    "startup_name",
    "startup_industry",
    "startup_sector",
    "startup_city",
    "startup_state",
    "tofler_matched_name",
    "tofler_url",
    "director_name",
    "director_din",
    "director_profile_url",
]

console = Console() if RICH_AVAILABLE else None


# ══════════════════════════════════════════════════════════════════════════════
#  Selenium — Browser Setup
# ══════════════════════════════════════════════════════════════════════════════

def init_driver(headless: bool = True) -> webdriver.Chrome:
    """Launch a Chrome browser (headless by default)."""
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    # Suppress annoying logs
    opts.add_argument("--log-level=3")
    opts.add_experimental_option("excludeSwitches", ["enable-logging"])

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=opts)
    driver.implicitly_wait(5)
    return driver


# ══════════════════════════════════════════════════════════════════════════════
#  Selenium — Search Tofler
# ══════════════════════════════════════════════════════════════════════════════

def _clean_name(name: str) -> str:
    """Strip common suffixes for better search results."""
    suffixes = [
        "private limited", "pvt ltd", "pvt. ltd.", "pvt. ltd",
        "limited", "ltd", "ltd.", "llp", "l.l.p.",
        "india", "technologies", "solutions",
    ]
    cleaned = name.strip()
    lower = cleaned.lower()
    for suffix in suffixes:
        if lower.endswith(suffix):
            cleaned = cleaned[: len(cleaned) - len(suffix)].strip()
            lower = cleaned.lower()
    # Remove trailing punctuation
    cleaned = cleaned.rstrip(".,- ")
    return cleaned if cleaned else name.strip()


def search_tofler(driver: webdriver.Chrome, company_name: str) -> tuple[str | None, str | None]:
    """
    Search Tofler for a company by name.
    Returns (company_page_url, matched_name) or (None, None).
    """
    search_name = _clean_name(company_name)

    try:
        driver.get(TOFLER_BASE)
        time.sleep(2)

        # Find the search input on the homepage
        search_box = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='text'], input[type='search'], input.search-input"))
        )
        search_box.clear()
        time.sleep(0.5)

        # Type slowly to trigger autocomplete
        for char in search_name:
            search_box.send_keys(char)
            time.sleep(random.uniform(0.05, 0.15))

        # Wait for suggestions to load
        time.sleep(3)

        # Try multiple selectors for autocomplete suggestions
        suggestion_selectors = [
            "a[href*='/company/']",          # Links containing /company/
            ".suggestion-item a",
            ".search-suggestion a",
            ".suggestions a",
            ".autocomplete-suggestion a",
            ".dropdown-item a",
            "ul.suggestions li a",
            "div.suggestions a",
        ]

        for selector in suggestion_selectors:
            try:
                suggestions = driver.find_elements(By.CSS_SELECTOR, selector)
                # Filter to links that look like company pages
                company_links = []
                for s in suggestions:
                    href = s.get_attribute("href") or ""
                    if "/company/" in href and TOFLER_BASE in href:
                        company_links.append(s)

                if company_links:
                    url = company_links[0].get_attribute("href")
                    name = company_links[0].text.strip()
                    if url:
                        return url, name if name else company_name
            except Exception:
                continue

        # Fallback: try pressing Enter and see if we land on a company page
        search_box.send_keys(Keys.RETURN)
        time.sleep(3)

        current_url = driver.current_url
        if "/company/" in current_url:
            # Landed on a company page
            title = driver.title.split("|")[0].strip() if driver.title else company_name
            return current_url, title

        # Second fallback: look for company links on the search results page
        try:
            links = driver.find_elements(By.CSS_SELECTOR, "a[href*='/company/']")
            for link in links:
                href = link.get_attribute("href") or ""
                if "/company/" in href:
                    name = link.text.strip()
                    return href, name if name else company_name
        except Exception:
            pass

        return None, None

    except Exception as e:
        _log(f"    Search error: {e}", "red")
        return None, None


# ══════════════════════════════════════════════════════════════════════════════
#  Requests + BeautifulSoup — Extract Directors
# ══════════════════════════════════════════════════════════════════════════════

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}


def get_directors(company_url: str) -> list[dict]:
    """
    Fetch a Tofler company page and extract director names + DINs.
    Returns a list of dicts: [{"name": "...", "din": "...", "profile_url": "..."}]
    """
    try:
        resp = requests.get(company_url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        _log(f"    HTTP error fetching directors: {e}", "red")
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    directors = []

    # Director links follow the pattern: /name-slug/director/DIN_NUMBER
    for link in soup.find_all("a", href=True):
        href = link["href"]
        if "/director/" in href:
            parts = href.rstrip("/").split("/")
            din = parts[-1] if parts else ""
            name = link.get_text(strip=True)

            # Skip invalid entries
            if not name or not din or not din.isdigit():
                continue

            full_url = f"{TOFLER_BASE}{href}" if href.startswith("/") else href
            directors.append({
                "name": name,
                "din": din,
                "profile_url": full_url,
            })

    # Deduplicate by DIN
    seen = set()
    unique = []
    for d in directors:
        if d["din"] not in seen:
            seen.add(d["din"])
            unique.append(d)

    return unique


# ══════════════════════════════════════════════════════════════════════════════
#  CSV I/O
# ══════════════════════════════════════════════════════════════════════════════

def _init_output_csv():
    """Create the output CSV with headers (overwrites existing)."""
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()


def _append_row(row: dict):
    """Append a single row to the output CSV."""
    with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
        writer.writerow(row)


def _build_row(startup: dict, matched_name: str | None,
               tofler_url: str | None, director: dict | None) -> dict:
    """Build a flat output row from startup + match + director data."""
    return {
        "startup_name": startup.get("name", ""),
        "startup_industry": startup.get("industry", ""),
        "startup_sector": startup.get("sector", ""),
        "startup_city": startup.get("city", ""),
        "startup_state": startup.get("state", ""),
        "tofler_matched_name": matched_name or "",
        "tofler_url": tofler_url or "",
        "director_name": director["name"] if director else "",
        "director_din": director["din"] if director else "",
        "director_profile_url": director["profile_url"] if director else "",
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Logging
# ══════════════════════════════════════════════════════════════════════════════

def _log(msg: str, style: str = "white"):
    """Print to console (rich-aware)."""
    if console:
        console.print(f"[{style}]{msg}[/{style}]")
    else:
        print(msg)


# ══════════════════════════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════════════════════════

BANNER = r"""
[bold cyan]
 _____       __ _             ____
|_   _|__   / _| | ___ _ __  / ___|  ___ _ __ __ _ _ __   ___ _ __
  | |/ _ \ | |_| |/ _ \ '__| \___ \ / __| '__/ _` | '_ \ / _ \ '__|
  | | (_) ||  _| |  __/ |     ___) | (__| | | (_| | |_) |  __/ |
  |_|\___/ |_| |_|\___|_|    |____/ \___|_|  \__,_| .__/ \___|_|
                                                   |_|
[/bold cyan]
[dim]Startup India → Tofler Director Lookup[/dim]
"""


def main():
    if console:
        console.print(Panel(BANNER, border_style="bright_blue", expand=False))
    else:
        print("=" * 60)
        print("  Tofler Director Scraper")
        print("  Startup India → Tofler Director Lookup")
        print("=" * 60)

    # ── Load startup data ─────────────────────────────────────────────────
    if not os.path.exists(INPUT_CSV):
        _log(f"\n❌ Input file '{INPUT_CSV}' not found!", "red")
        _log("   Run the Startup India scraper first (python cli.py)", "dim")
        return

    df = pd.read_csv(INPUT_CSV, dtype=str).fillna("")
    # Deduplicate by name
    unique_names = df.drop_duplicates(subset=["name"])
    startups = unique_names.to_dict("records")

    _log(f"\n📊 Loaded {len(startups)} unique startups from {INPUT_CSV}", "green")

    # ── Configuration ─────────────────────────────────────────────────────
    if RICH_AVAILABLE:
        max_companies = IntPrompt.ask(
            "  Max companies to process (0 = all)", default=0
        )
        headless = Confirm.ask("  Run browser in headless mode?", default=True)
    else:
        try:
            max_companies = int(input("  Max companies to process (0 = all) [0]: ") or "0")
        except ValueError:
            max_companies = 0
        headless = True

    if max_companies > 0:
        startups = startups[:max_companies]

    _log(f"\n🚀 Processing {len(startups)} companies...\n", "bold cyan")

    # ── Init browser ──────────────────────────────────────────────────────
    _log("🌐 Starting Chrome browser...", "dim")
    driver = init_driver(headless=headless)
    _log("   ✓ Browser ready\n", "green")

    # ── Init output CSV ───────────────────────────────────────────────────
    _init_output_csv()

    # ── Stats ─────────────────────────────────────────────────────────────
    stats = {
        "processed": 0,
        "found": 0,
        "not_found": 0,
        "directors_total": 0,
        "errors": 0,
    }

    # ── Main loop ─────────────────────────────────────────────────────────
    start_time = datetime.now()

    for i, startup in enumerate(startups):
        name = startup.get("name", "").strip()
        if not name:
            continue

        stats["processed"] += 1
        _log(f"[{i + 1}/{len(startups)}] 🔍 {name}", "bold")

        try:
            # Step 1: Search on Tofler
            company_url, matched_name = search_tofler(driver, name)

            if not company_url:
                stats["not_found"] += 1
                _log("    ⚠  Not found on Tofler", "yellow")
                _append_row(_build_row(startup, None, None, None))
                _sleep()
                continue

            stats["found"] += 1
            _log(f"    ✓  Found: {matched_name}", "green")

            # Step 2: Extract directors (fast — uses requests, not Selenium)
            directors = get_directors(company_url)
            stats["directors_total"] += len(directors)

            if directors:
                _log(f"    👥 {len(directors)} director(s):", "cyan")
                for d in directors:
                    _log(f"       • {d['name']} (DIN: {d['din']})", "white")
                    _append_row(_build_row(startup, matched_name, company_url, d))
            else:
                _log("    ⚠  No directors found on page", "yellow")
                _append_row(_build_row(startup, matched_name, company_url, None))

        except Exception as e:
            stats["errors"] += 1
            _log(f"    ✗  Error: {e}", "red")
            _append_row(_build_row(startup, None, None, None))

        _sleep()

    # ── Cleanup ───────────────────────────────────────────────────────────
    driver.quit()
    elapsed = str(datetime.now() - start_time).split(".")[0]

    # ── Summary ───────────────────────────────────────────────────────────
    _log("\n" + "═" * 55, "bright_blue")

    if console:
        summary = Table(
            title="[bold green]📊 Scrape Summary[/bold green]",
            border_style="green",
            show_header=False,
            expand=False,
            min_width=45,
        )
        summary.add_column("Metric", style="bold", width=25)
        summary.add_column("Value", width=20)
        summary.add_row("Companies Processed", str(stats["processed"]))
        summary.add_row("Found on Tofler", f"[green]{stats['found']}[/green]")
        summary.add_row("Not Found", f"[yellow]{stats['not_found']}[/yellow]")
        summary.add_row("Directors Extracted", f"[cyan]{stats['directors_total']}[/cyan]")
        summary.add_row("Errors", f"[red]{stats['errors']}[/red]")
        summary.add_row("Time Elapsed", elapsed)
        summary.add_row("Output File", f"[cyan]{OUTPUT_CSV}[/cyan]")
        console.print(summary)
    else:
        print(f"\n  Companies Processed:  {stats['processed']}")
        print(f"  Found on Tofler:      {stats['found']}")
        print(f"  Not Found:            {stats['not_found']}")
        print(f"  Directors Extracted:   {stats['directors_total']}")
        print(f"  Errors:               {stats['errors']}")
        print(f"  Time Elapsed:         {elapsed}")
        print(f"  Output File:          {OUTPUT_CSV}")

    output_path = os.path.abspath(OUTPUT_CSV)
    _log(f"\n📁 Results saved to: {output_path}", "bold green")
    _log("\n🎉 Done!\n", "bold bright_blue")


def _sleep():
    """Anti-ban random delay between requests."""
    delay = random.uniform(COOLDOWN_MIN, COOLDOWN_MAX)
    _log(f"    💤 {delay:.1f}s cooldown...", "dim")
    time.sleep(delay)


if __name__ == "__main__":
    main()
