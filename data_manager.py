"""
Data Manager
============
Pandas-based module for loading, enriching, and filtering the scraped CSV
without loading everything into the browser.
"""

import os
from datetime import datetime

import pandas as pd

CSV_FILE = "startup_india_data.csv"
CURRENT_YEAR = datetime.now().year


def load_data() -> pd.DataFrame:
    """
    Load startup_india_data.csv into a DataFrame.
    Adds a computed ``years_active`` column derived from ``registered_on``.
    Returns an empty DataFrame with the expected columns if the file is missing.
    """
    if not os.path.exists(CSV_FILE):
        return pd.DataFrame(
            columns=[
                "name", "industry", "sector", "city", "state",
                "stage", "registered_on", "service_area", "years_active",
            ]
        )

    df = pd.read_csv(CSV_FILE, dtype=str).fillna("")

    # Parse registered_on → year → years_active
    def _calc_years(val: str) -> int:
        if not val:
            return 0
        try:
            # The API may return epoch-millis or an ISO date string
            if val.isdigit():
                year = datetime.fromtimestamp(int(val) / 1000).year
            else:
                year = pd.to_datetime(val).year
            return max(CURRENT_YEAR - year, 0)
        except Exception:
            return 0

    df["years_active"] = df["registered_on"].apply(_calc_years)
    return df


def unique_values(df: pd.DataFrame, column: str) -> list[str]:
    """Return sorted unique non-empty values for a given column."""
    return sorted(df[column].loc[df[column] != ""].unique().tolist())


def filter_data(
    df: pd.DataFrame,
    *,
    sectors: list[str] | None = None,
    states: list[str] | None = None,
    stages: list[str] | None = None,
    industries: list[str] | None = None,
    cities: list[str] | None = None,
    service_areas: list[str] | None = None,
    min_years_active: int = 0,
) -> pd.DataFrame:
    """
    Apply multi-select filters and a numeric threshold to the DataFrame.
    Empty/None filter lists mean "include all".
    """
    filtered = df.copy()

    if sectors:
        filtered = filtered[filtered["sector"].isin(sectors)]
    if states:
        filtered = filtered[filtered["state"].isin(states)]
    if stages:
        filtered = filtered[filtered["stage"].isin(stages)]
    if industries:
        filtered = filtered[filtered["industry"].isin(industries)]
    if cities:
        filtered = filtered[filtered["city"].isin(cities)]
    if service_areas:
        filtered = filtered[filtered["service_area"].isin(service_areas)]
    if min_years_active > 0:
        filtered = filtered[filtered["years_active"] >= min_years_active]

    return filtered
