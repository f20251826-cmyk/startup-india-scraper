"""
Startup India Scraper — Terminal CLI
=====================================
Run the entire scraper backend from the terminal with live progress,
configurable options, and automatic CSV export.

No cookies or browser needed — the API is open.

Usage:  python cli.py
"""

import os
import sys
import time
import shutil
import threading
from datetime import datetime

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.prompt import Prompt, IntPrompt, Confirm
    from rich.live import Live
except ImportError:
    print(
        "ERROR: 'rich' is not installed.\n"
        "   Run:  pip install rich>=13.0.0"
    )
    sys.exit(1)

from scraper import StartupIndiaScraper, CSV_FILE
from data_manager import load_data

console = Console()


# ══════════════════════════════════════════════════════════════════════════════
#  Banner
# ══════════════════════════════════════════════════════════════════════════════

BANNER = r"""
[bold cyan]
 ____  _             _               ___           _ _
/ ___|| |_ __ _ _ __| |_ _   _ _ __|_ _|_ __   __| (_) __ _
\___ \| __/ _` | '__| __| | | | '_ \| || '_ \ / _` | |/ _` |
 ___) | || (_| | |  | |_| |_| | |_) | || | | | (_| | | (_| |
|____/ \__\__,_|_|   \__|\__,_| .__/___|_| |_|\__,_|_|\__,_|
                               |_|
[/bold cyan]
[dim]Terminal Scraper · No Login Required · CSV Export[/dim]
"""


def _print_banner():
    console.print(Panel(BANNER, border_style="bright_blue", expand=False))


# ══════════════════════════════════════════════════════════════════════════════
#  Scraper Configuration
# ══════════════════════════════════════════════════════════════════════════════

def _get_config() -> dict:
    """Prompt user for scraping parameters."""
    console.print("\n[bold magenta]⚙  Scraper Configuration[/bold magenta]\n")

    start_page = IntPrompt.ask(
        "  Start page (0-indexed)", default=0
    )
    max_pages = IntPrompt.ask(
        "  Max pages to scrape (0 = unlimited)", default=0
    )
    cooldown = float(
        Prompt.ask("  Cooldown between pages (seconds)", default="3.0")
    )

    return {
        "start_page": start_page,
        "max_pages": max_pages if max_pages > 0 else None,
        "cooldown": cooldown,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Live Scraping with Progress
# ══════════════════════════════════════════════════════════════════════════════

def _run_scraper(config: dict):
    """Run the scraper with a live-updating terminal display."""

    scraper = StartupIndiaScraper(cooldown_seconds=config["cooldown"])

    # Shared mutable state for the background thread
    stop_event = threading.Event()
    page_counter = [config["start_page"]]
    total_counter = [0]
    cooldown_ref = [config["cooldown"]]
    status_ref = ["Starting…"]
    total_pages_ref = [0]

    start_time = datetime.now()

    # ── Build the live display ────────────────────────────────────────────
    def _build_display() -> Table:
        elapsed = datetime.now() - start_time
        elapsed_str = str(elapsed).split(".")[0]  # drop microseconds

        table = Table(
            title="[bold cyan]🚀 Scraper Progress[/bold cyan]",
            border_style="bright_blue",
            show_header=False,
            expand=False,
            min_width=55,
        )
        table.add_column("Key", style="bold", width=22)
        table.add_column("Value", width=35)

        table.add_row("📄 Current Page", str(page_counter[0]))
        tp = total_pages_ref[0]
        table.add_row(
            "📑 Total Pages",
            str(tp) if tp > 0 else "detecting…",
        )
        table.add_row("📊 Records Scraped", f"[green]{total_counter[0]:,}[/green]")
        table.add_row("⏱️  Cooldown", f"{cooldown_ref[0]:.1f}s")
        table.add_row("⏳ Elapsed", elapsed_str)
        table.add_row("📁 Output File", f"[cyan]{CSV_FILE}[/cyan]")

        # Status with colour
        status = status_ref[0]
        if "error" in status.lower() or "❌" in status:
            style = "red"
        elif "finished" in status.lower() or "✅" in status:
            style = "green"
        elif "stop" in status.lower() or "🛑" in status:
            style = "yellow"
        else:
            style = "white"
        table.add_row("💬 Status", f"[{style}]{status}[/{style}]")

        return table

    # ── Background scraping thread ────────────────────────────────────────
    def _scrape_worker():
        import random

        page = config["start_page"]
        pages_done = 0

        while not stop_event.is_set():
            # Check max pages limit
            if config["max_pages"] and pages_done >= config["max_pages"]:
                status_ref[0] = (
                    f"✅ Reached max pages limit ({config['max_pages']}). Done!"
                )
                break

            try:
                status_ref[0] = f"Scraping page {page}…"
                count, total_pages = scraper.scrape_page(page)
                page_counter[0] = page
                total_counter[0] += count
                total_pages_ref[0] = total_pages
                pages_done += 1

                if page >= total_pages - 1:
                    status_ref[0] = (
                        f"✅ Finished — all {total_pages} pages scraped."
                    )
                    break

                page += 1

                # Anti-ban cooldown with jitter
                sleep_time = cooldown_ref[0] + random.uniform(0.5, 1.5)
                status_ref[0] = f"Sleeping {sleep_time:.1f}s before page {page}…"

                slept = 0.0
                while slept < sleep_time and not stop_event.is_set():
                    time.sleep(0.25)
                    slept += 0.25

            except Exception as exc:
                status_ref[0] = f"❌ Error on page {page}: {exc}"
                # Back off and retry
                time.sleep(cooldown_ref[0] * 2)

        if stop_event.is_set():
            status_ref[0] = "🛑 Stopped by user."

    # ── Launch thread and live display ────────────────────────────────────
    thread = threading.Thread(target=_scrape_worker, daemon=True)
    thread.start()

    console.print(
        "\n[dim]Press [bold]Ctrl+C[/bold] to stop the scraper gracefully.[/dim]\n"
    )

    try:
        with Live(_build_display(), console=console, refresh_per_second=2) as live:
            while thread.is_alive():
                live.update(_build_display())
                time.sleep(0.5)
            # One final update after thread finishes
            live.update(_build_display())
    except KeyboardInterrupt:
        console.print("\n[yellow]⏸  Stopping scraper…[/yellow]")
        stop_event.set()
        thread.join(timeout=10)
        console.print("[yellow]🛑 Scraper stopped.[/yellow]")


# ══════════════════════════════════════════════════════════════════════════════
#  Post-Scrape Summary & CSV Export
# ══════════════════════════════════════════════════════════════════════════════

def _show_summary():
    """Display post-scrape summary and offer CSV rename/copy."""
    console.print("\n")

    df = load_data()
    if df.empty:
        console.print("[yellow]No data was scraped.[/yellow]")
        return

    # Summary stats
    summary = Table(
        title="[bold green]📊 Scrape Summary[/bold green]",
        border_style="green",
        show_header=False,
        expand=False,
        min_width=45,
    )
    summary.add_column("Metric", style="bold", width=22)
    summary.add_column("Value", width=25)

    summary.add_row("Total Records", f"[bold]{len(df):,}[/bold]")
    summary.add_row("Unique Industries", str(df["industry"].nunique()))
    summary.add_row("Unique Sectors", str(df["sector"].nunique()))
    summary.add_row("Unique States", str(df["state"].nunique()))
    summary.add_row("Unique Cities", str(df["city"].nunique()))

    console.print(summary)

    # CSV file info
    csv_path = os.path.abspath(CSV_FILE)
    csv_size = os.path.getsize(csv_path)
    size_str = (
        f"{csv_size / 1024 / 1024:.2f} MB"
        if csv_size > 1024 * 1024
        else f"{csv_size / 1024:.1f} KB"
    )

    console.print(f"\n[bold]📁 CSV file:[/bold] [cyan]{csv_path}[/cyan]")
    console.print(f"[dim]   Size: {size_str}  ·  Records: {len(df):,}[/dim]")

    # Offer to save a copy with a custom name
    if Confirm.ask(
        "\n[bold]Save a copy with a custom filename?[/bold]", default=False
    ):
        custom_name = Prompt.ask(
            "  Enter filename (e.g. startups_feb2026.csv)",
            default=f"startups_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        )
        if not custom_name.endswith(".csv"):
            custom_name += ".csv"

        dest = os.path.join(os.path.dirname(csv_path), custom_name)
        shutil.copy2(csv_path, dest)
        console.print(f"[green]✅ Copy saved to:[/green] [cyan]{dest}[/cyan]")


# ══════════════════════════════════════════════════════════════════════════════
#  Main Entry Point
# ══════════════════════════════════════════════════════════════════════════════

def main():
    _print_banner()

    # Step 1 — Configuration
    config = _get_config()

    # Step 2 — Confirm & go
    console.print("\n[bold]Ready to scrape![/bold]")
    console.print(
        f"  Pages: {config['start_page']} → "
        f"{'∞' if not config['max_pages'] else config['start_page'] + config['max_pages'] - 1}"
    )
    console.print(f"  Cooldown: {config['cooldown']}s")
    console.print(f"  Output: [cyan]{CSV_FILE}[/cyan]")
    console.print(f"  [dim]No cookies needed — API is open[/dim]\n")

    if not Confirm.ask("[bold]Start scraping?[/bold]", default=True):
        console.print("[dim]Cancelled.[/dim]")
        return

    # Step 3 — Scrape
    _run_scraper(config)

    # Step 4 — Summary
    _show_summary()

    console.print(
        "\n[bold bright_blue]Thanks for using the Startup India Scraper! 🚀[/bold bright_blue]\n"
    )


if __name__ == "__main__":
    main()
