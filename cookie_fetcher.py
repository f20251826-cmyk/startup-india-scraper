"""
Cookie Fetcher — Automatic Cookie Extraction
=============================================
Uses undetected-chromedriver to open the Startup India website in a
real (visible) browser window, waits for Akamai Bot Manager cookies
to be set, and returns them for use by the scraper.

The key insight: the scraper hits api.startupindia.gov.in, but the
browser navigates to www.startupindia.gov.in.  The cookies we need
live on the API domain, so we use Chrome DevTools Protocol
(Network.getAllCookies) to read cookies across ALL domains, and we
also navigate directly to the API domain as a fallback.

Run standalone:  python cookie_fetcher.py
"""

import json
import os
import sys
import time

# Fix emoji / Unicode printing on Windows cp1252 consoles
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ── Constants ─────────────────────────────────────────────────────────────────
CONFIG_FILE = "config.json"
HOMEPAGE_URL = "https://www.startupindia.gov.in/"
SEARCH_URL = (
    "https://www.startupindia.gov.in/content/sih/en/search.html?roles=Startup"
)
API_BASE_URL = "https://api.startupindia.gov.in/"
REQUIRED_COOKIES = {"JSESSIONID", "_abck", "bm_sz"}
DEFAULT_TIMEOUT = 90  # seconds


def _get_all_cookies_cdp(driver) -> dict:
    """
    Use Chrome DevTools Protocol to get cookies from ALL domains,
    not just the current page domain.
    """
    try:
        cdp_cookies = driver.execute_cdp_cmd("Network.getAllCookies", {})
        return {c["name"]: c["value"] for c in cdp_cookies.get("cookies", [])}
    except Exception:
        # Fallback to standard method
        return {c["name"]: c["value"] for c in driver.get_cookies()}


def fetch_cookies(
    headless: bool = False,       # visible by default — headless gets blocked
    timeout: int = DEFAULT_TIMEOUT,
    save: bool = True,
    verbose: bool = True,
) -> dict:
    """
    Launch a stealth Chrome browser, navigate to Startup India,
    and extract the required session/Akamai cookies.

    Parameters
    ----------
    headless : bool
        Run Chrome without a visible window.  **Default is False** because
        Akamai Bot Manager reliably blocks headless browsers.
    timeout : int
        Max seconds to wait for all cookies to appear.
    save : bool
        If True, write the cookies to config.json.
    verbose : bool
        If True, print progress messages to stdout.

    Returns
    -------
    dict
        {"JSESSIONID": "...", "_abck": "...", "bm_sz": "..."}

    Raises
    ------
    TimeoutError
        If the required cookies are not found within the timeout.
    """

    def _log(msg: str):
        if verbose:
            print(msg)

    try:
        import undetected_chromedriver as uc
    except ImportError:
        raise ImportError(
            "undetected-chromedriver is not installed. "
            "Run:  pip install undetected-chromedriver>=3.5.0"
        )

    _log("🌐 Launching stealth browser (visible window)…")

    options = uc.ChromeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--disable-blink-features=AutomationControlled")

    driver = uc.Chrome(options=options)

    try:
        # ── Step 1: Visit homepage (triggers frontend Akamai cookies) ─────
        _log("🔗 Step 1/3 — Opening Startup India homepage…")
        driver.get(HOMEPAGE_URL)
        _log("   ⏳ Letting the page load and JS challenges run (10s)…")
        time.sleep(10)

        # ── Step 2: Navigate to search page (triggers API XHR calls) ──────
        _log("🔗 Step 2/3 — Navigating to startup search page…")
        driver.get(SEARCH_URL)
        _log("   ⏳ Letting the search page load and make API calls (10s)…")
        time.sleep(10)

        # Scroll to trigger lazy-loaded content and more XHR requests
        try:
            driver.execute_script("window.scrollTo(0, 500);")
            time.sleep(3)
        except Exception:
            pass

        # ── Step 3: Visit the API domain directly (for API cookies) ───────
        _log("🔗 Step 3/3 — Visiting API domain for server cookies…")
        driver.get(API_BASE_URL)
        _log("   ⏳ Waiting for API domain cookies (8s)…")
        time.sleep(8)

        # ── Poll for cookies using CDP (cross-domain) ─────────────────────
        _log(f"🔍 Polling for cookies across all domains (up to {timeout}s)…")
        start_time = time.time()
        prev_found_count = 0

        while time.time() - start_time < timeout:
            all_cookies = _get_all_cookies_cdp(driver)
            found = REQUIRED_COOKIES.intersection(all_cookies.keys())

            if len(found) != prev_found_count:
                prev_found_count = len(found)
                _log(
                    f"   🍪 Found {len(found)}/{len(REQUIRED_COOKIES)}: "
                    f"{', '.join(sorted(found))}"
                )

            if found == REQUIRED_COOKIES:
                _log("✅ All required cookies obtained!")
                result = {k: all_cookies[k] for k in REQUIRED_COOKIES}

                if save:
                    _save_config(result)
                    _log(f"💾 Cookies saved to {CONFIG_FILE}")

                return result

            # Try refreshing the API page to trigger more cookie setting
            try:
                driver.execute_script("location.reload();")
            except Exception:
                pass

            time.sleep(3)

        # Timed out — report what was found
        missing = REQUIRED_COOKIES - found
        all_cookie_names = sorted(all_cookies.keys())
        _log(f"   ℹ️  All browser cookies found: {all_cookie_names}")
        raise TimeoutError(
            f"Timed out after {timeout}s. Missing cookies: {', '.join(missing)}"
        )

    finally:
        try:
            driver.quit()
        except Exception:
            pass
        _log("🔒 Browser closed.")


def _save_config(cookies: dict):
    """Persist cookies to config.json."""
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cookies, f, indent=2)


def load_saved_cookies() -> dict | None:
    """
    Load cookies from config.json if the file exists and contains
    non-empty values for all required keys.

    Returns None if any cookie is missing or empty.
    """
    if not os.path.exists(CONFIG_FILE):
        return None
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if all(data.get(k) for k in REQUIRED_COOKIES):
            return {k: data[k] for k in REQUIRED_COOKIES}
    except Exception:
        pass
    return None


# ── Standalone entry point ────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("  Startup India — Cookie Auto-Fetcher")
    print("=" * 60)
    print()
    print("A Chrome window will open. Please don't close it.")
    print("The cookies will be captured automatically.\n")

    try:
        cookies = fetch_cookies(headless=False, verbose=True)
        print()
        print("Cookies obtained:")
        for k, v in cookies.items():
            preview = v[:40] + "…" if len(v) > 40 else v
            print(f"   {k}: {preview}")
    except TimeoutError as e:
        print(f"\nTimed out: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\nUnexpected error: {e}")
        sys.exit(1)
