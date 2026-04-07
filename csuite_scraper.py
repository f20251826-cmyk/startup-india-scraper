"""
C-Suite LinkedIn Scraper
========================
Takes the startups from startup_india_data.csv and searches Google for their C-Suite
employees (CEO, CTO, COO, Founder) on LinkedIn, extracting their names and roles.

Usage: python csuite_scraper.py
"""

import csv
import os
import random
import time
from datetime import datetime

import pandas as pd
from googlesearch import search


INPUT_CSV = "startup_india_data.csv"
OUTPUT_CSV = "csuite_data.csv"
OUTPUT_FIELDS = [
    "startup_name",
    "startup_industry",
    "startup_city",
    "employee_name",
    "employee_role",
    "linkedin_url"
]

def _parse_linkedin_title(title: str):
    """
    Parses a typical LinkedIn search result title.
    e.g. "John Doe - Chief Executive Officer - ENRGX ADVANCED" -> ("John Doe", "Chief Executive Officer")
    """
    parts = title.split(" - ")
    if len(parts) >= 2:
        return parts[0].strip(), parts[1].strip()
    
    parts_pipe = title.split(" | ")
    if len(parts_pipe) >= 2:
        names = parts_pipe[0].split("-")
        if len(names) >= 2:
            return names[0].strip(), names[1].strip()
        
    return title.strip(), "Unknown Role"


def main():
    print("=" * 60)
    print("  C-Suite LinkedIn Scraper")
    print("=" * 60)

    if not os.path.exists(INPUT_CSV):
        print(f"❌ Input file '{INPUT_CSV}' not found!")
        return

    df = pd.read_csv(INPUT_CSV, dtype=str).fillna("")
    unique_names = df.drop_duplicates(subset=["name"])
    startups = unique_names.to_dict("records")
    print(f"📊 Loaded {len(startups)} unique startups.\n")

    # Limit for testing unless changed
    max_companies = 0
    try:
        user_input = input("Max companies to process (0 = all) [10]: ").strip()
        max_companies = int(user_input) if user_input else 10
    except ValueError:
        max_companies = 10

    if max_companies > 0:
        startups = startups[:max_companies]

    print(f"🚀 Processing {len(startups)} companies...\n")

    # Initialize CSV
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()

    stats = {"processed": 0, "found": 0, "not_found": 0, "errors": 0}

    for i, startup in enumerate(startups):
        name = startup.get("name", "").strip()
        if not name:
            continue

        stats["processed"] += 1
        print(f"[{i + 1}/{len(startups)}] 🔍 {name}")

        query = f'site:linkedin.com/in ("ceo" OR "founder" OR "cto" OR "coo" OR "chief") "{name}"'
        
        found_any = False
        try:
            # We use advanced=True to get title and url
            results = list(search(query, num_results=3, advanced=True, sleep_interval=random.uniform(2, 4)))
            
            for res in results:
                title = res.title
                url = res.url
                
                # Check if it actually looks like a linkedin profile
                if "linkedin.com/in/" in url:
                    emp_name, emp_role = _parse_linkedin_title(title)
                    print(f"    ✓ Found: {emp_name} ({emp_role})")
                    
                    # Write to CSV
                    with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
                        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
                        writer.writerow({
                            "startup_name": name,
                            "startup_industry": startup.get("industry", ""),
                            "startup_city": startup.get("city", ""),
                            "employee_name": emp_name,
                            "employee_role": emp_role,
                            "linkedin_url": url
                        })
                    found_any = True
                    stats["found"] += 1
                    
            if not found_any:
                print("    ⚠ No C-Suite LinkedIn profiles found in top results")
                stats["not_found"] += 1

        except Exception as e:
            # e.g. HTTPError 429 Too Many Requests
            print(f"    ✗ Error: {e}")
            stats["errors"] += 1
            if "429" in str(e):
                print("    ⚠ Google Rate Limit Hit. Sleeping for 30s...")
                time.sleep(30)
                
        # Anti-ban sleep
        time.sleep(random.uniform(3, 6))

    print("\n" + "=" * 60)
    print("📊 Scrape Summary")
    print(f"  Processed: {stats['processed']}")
    print(f"  C-Suite Found: {stats['found']}")
    print(f"  Not Found: {stats['not_found']}")
    print(f"  Errors: {stats['errors']}")
    print(f"\n📁 Results saved to: {os.path.abspath(OUTPUT_CSV)}")
    print("🎉 Done!\n")

if __name__ == "__main__":
    main()
