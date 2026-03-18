from __future__ import annotations

"""
NSE F&O Bhav Copy Downloader

Downloads historical F&O bhav copies from NSE archives.
Each file contains all F&O contracts for that trading day —
futures + options with strike prices, OI, volume, settlement price.

URL Pattern:
https://archives.nseindia.com/content/historical/DERIVATIVES/2024/FEB/fo01FEB2024bhav.csv.zip

Usage:
    python -m data.downloader                    # download full 2-year range
    python -m data.downloader --start 2025-01-01 # from specific date
    python -m data.downloader --reload           # re-parse all into DuckDB
"""

import io
import os
import csv
import time
import zipfile
import argparse
from datetime import date, timedelta, datetime
from pathlib import Path

import duckdb
import requests
import pandas as pd
from tqdm import tqdm
from loguru import logger

from config.settings import (
    BHAV_DIR, DB_PATH, HIST_START, HIST_END,
    NSE_HEADERS, NSE_FO_SYMBOLS, BSE_FO_SYMBOLS,
    NSE_BHAV_URL_TEMPLATE,
)
from db.checkpoint import get_checkpoint, set_checkpoint

# ─── NSE holidays (major ones — add more as needed) ───
# The downloader skips weekends automatically.
# For holidays, it just logs a 404 and moves on — no harm done.

logger.add("logs/downloader.log", rotation="10 MB")

# Session refresh configuration
MAX_CONSECUTIVE_ERRORS = 5   # refresh session after this many consecutive failures
MAX_SESSION_REFRESHES = 3    # max refreshes before giving up on refresh strategy
SESSION_REFRESH_WAIT = 5     # seconds to wait after creating a new session


def get_trading_days(start: date, end: date) -> list[date]:
    """Generate all weekdays (Mon-Fri) in the date range."""
    days = []
    current = start
    while current <= end:
        if current.weekday() < 5:  # Mon=0, Fri=4
            days.append(current)
        current += timedelta(days=1)
    return days


def build_bhav_url(d: date) -> str:
    """Build the NSE bhav copy download URL for a given date."""
    month_upper = d.strftime("%b").upper()  # JAN, FEB, etc.
    day = d.strftime("%d")
    year = d.strftime("%Y")
    return NSE_BHAV_URL_TEMPLATE.format(
        year=year, month_upper=month_upper, day=day
    )


def download_bhav_copy(d: date, session: requests.Session) -> Path | None:
    """
    Download a single day's bhav copy zip.
    Returns path to extracted CSV, or None if download failed.
    """
    zip_filename = f"fo{d.strftime('%d%b%Y').upper()}bhav.csv.zip"
    csv_filename = zip_filename.replace(".zip", "")
    csv_path = BHAV_DIR / csv_filename

    # Skip if already downloaded
    if csv_path.exists():
        return csv_path

    url = build_bhav_url(d)

    try:
        # First hit NSE homepage to get cookies (NSE blocks direct archive access)
        session.get("https://www.nseindia.com/", headers=NSE_HEADERS, timeout=10)
        time.sleep(0.5)

        resp = session.get(url, headers=NSE_HEADERS, timeout=30)

        if resp.status_code == 404:
            logger.debug(f"No data for {d} (holiday?) — 404")
            return None
        elif resp.status_code == 403:
            logger.warning(f"Blocked by NSE for {d} — 403. Waiting 30s...")
            time.sleep(30)
            return None
        elif resp.status_code != 200:
            logger.warning(f"HTTP {resp.status_code} for {d}")
            return None

        # Extract CSV from zip
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            # Bhav copy zip contains one CSV file
            names = zf.namelist()
            if not names:
                logger.warning(f"Empty zip for {d}")
                return None
            with zf.open(names[0]) as f:
                csv_path.write_bytes(f.read())

        logger.info(f"✅ Downloaded {d}")
        return csv_path

    except requests.exceptions.Timeout:
        logger.warning(f"Timeout for {d}")
        return None
    except Exception as e:
        logger.error(f"Error downloading {d}: {e}")
        return None


def download_all_bhav_copies(start: date, end: date):
    """Download bhav copies for all trading days in range."""
    days = get_trading_days(start, end)
    logger.info(f"Downloading bhav copies: {start} to {end} ({len(days)} weekdays)")

    session = requests.Session()
    downloaded = 0
    skipped = 0
    failed = 0
    consecutive_errors = 0
    session_refreshes = 0

    i = 0
    pbar = tqdm(total=len(days), desc="Downloading bhav copies")

    while i < len(days):
        d = days[i]
        result = download_bhav_copy(d, session)

        if result:
            downloaded += 1
            consecutive_errors = 0  # reset on any success
        else:
            # Check if it was already downloaded
            csv_filename = f"fo{d.strftime('%d%b%Y').upper()}bhav.csv"
            if (BHAV_DIR / csv_filename).exists():
                skipped += 1
            else:
                failed += 1
                consecutive_errors += 1

            # Refresh session if too many consecutive errors
            if (consecutive_errors >= MAX_CONSECUTIVE_ERRORS
                    and session_refreshes < MAX_SESSION_REFRESHES):
                session_refreshes += 1
                logger.warning(
                    f"Session refresh #{session_refreshes}: "
                    f"{consecutive_errors} consecutive errors detected "
                    f"(last failed date: {d}). Creating new session."
                )
                session.close()
                session = requests.Session()
                consecutive_errors = 0

                # Undo the failed count — we will retry this date
                failed -= 1

                # Wait before retrying with fresh session
                time.sleep(SESSION_REFRESH_WAIT)
                logger.info(
                    f"Retrying from {d} with fresh session "
                    f"(refresh {session_refreshes}/{MAX_SESSION_REFRESHES})"
                )
                # Retry the same date — do not advance i
                continue

        i += 1
        pbar.update(1)

        # Rate limiting — be nice to NSE
        time.sleep(1.5)

    pbar.close()

    logger.info(
        f"Done. Downloaded: {downloaded}, "
        f"Already had: {skipped}, "
        f"Failed/holidays: {failed} | "
        f"Session refreshes: {session_refreshes}"
    )


def parse_bhav_csv(csv_path: Path, trade_date: date) -> pd.DataFrame | None:
    """
    Parse a single bhav copy CSV and filter for our instruments.

    NSE bhav copy columns (typical):
    INSTRUMENT, SYMBOL, EXPIRY_DT, STRIKE_PR, OPTION_TYP,
    OPEN, HIGH, LOW, CLOSE, SETTLE_PR,
    CONTRACTS, VAL_INLAKH, OPEN_INT, CHG_IN_OI, TIMESTAMP
    """
    try:
        df = pd.read_csv(csv_path)

        # Clean column names (sometimes have trailing spaces)
        df.columns = df.columns.str.strip()

        # Filter for our symbols — Nifty and Bank Nifty
        # Include both OPTIDX (index options) and FUTIDX (index futures)
        symbols_filter = NSE_FO_SYMBOLS + BSE_FO_SYMBOLS
        df = df[df["SYMBOL"].str.strip().isin(symbols_filter)]

        if df.empty:
            return None

        # Standardize
        df["trade_date"] = trade_date
        df = df.rename(columns={
            "INSTRUMENT": "instrument",
            "SYMBOL": "symbol",
            "EXPIRY_DT": "expiry_date",
            "STRIKE_PR": "strike_price",
            "OPTION_TYP": "option_type",
            "OPEN": "open",
            "HIGH": "high",
            "LOW": "low",
            "CLOSE": "close",
            "SETTLE_PR": "settle_price",
            "CONTRACTS": "contracts",
            "VAL_INLAKH": "value_lakhs",
            "OPEN_INT": "open_interest",
            "CHG_IN_OI": "change_in_oi",
        })

        # Clean values
        df["symbol"] = df["symbol"].str.strip()
        df["option_type"] = df["option_type"].str.strip()
        df["instrument"] = df["instrument"].str.strip()

        # Parse expiry date
        df["expiry_date"] = pd.to_datetime(
            df["expiry_date"].str.strip(), format="%d-%b-%Y"
        ).dt.date

        df["source"] = "NSE"

        # Select columns matching our schema
        cols = [
            "trade_date", "instrument", "symbol", "expiry_date",
            "strike_price", "option_type", "open", "high", "low",
            "close", "settle_price", "contracts", "value_lakhs",
            "open_interest", "change_in_oi", "source"
        ]
        return df[cols]

    except Exception as e:
        logger.error(f"Error parsing {csv_path}: {e}")
        return None


def load_bhav_copies_to_db():
    """Parse downloaded bhav copy CSVs and load into DuckDB (incremental)."""
    csv_files = sorted(BHAV_DIR.glob("fo*bhav.csv"))
    if not csv_files:
        logger.error("No bhav copy CSVs found. Run download first.")
        return

    # Check checkpoint — only parse files after the last loaded date
    last_loaded = get_checkpoint("bhav_copy")
    if last_loaded:
        logger.info(f"Checkpoint: bhav_copy data available up to {last_loaded}")

    con = duckdb.connect(str(DB_PATH))

    all_dfs = []
    skipped = 0
    for csv_path in tqdm(csv_files, desc="Parsing bhav copies"):
        # Extract date from filename: fo01FEB2024bhav.csv
        fname = csv_path.stem  # fo01FEB2024bhav
        date_str = fname[2:-4]  # 01FEB2024
        try:
            trade_date = datetime.strptime(date_str, "%d%b%Y").date()
        except ValueError:
            logger.warning(f"Can't parse date from {fname}, skipping")
            continue

        # Skip dates already loaded
        if last_loaded and trade_date <= last_loaded:
            skipped += 1
            continue

        df = parse_bhav_csv(csv_path, trade_date)
        if df is not None and not df.empty:
            all_dfs.append(df)

    if skipped:
        logger.info(f"Skipped {skipped} already-loaded files (up to {last_loaded})")

    if not all_dfs:
        count = con.execute("SELECT COUNT(*) FROM raw_bhav_copy").fetchone()[0]
        logger.info(f"No new bhav data to load. Total rows in DB: {count:,}")
        con.close()
        return

    combined = pd.concat(all_dfs, ignore_index=True)
    logger.info(
        f"New rows: {len(combined):,} | "
        f"Date range: {combined['trade_date'].min()} to {combined['trade_date'].max()} | "
        f"Symbols: {combined['symbol'].unique().tolist()}"
    )

    # Delete any existing data for these new dates (avoid duplicates on re-run)
    min_new = combined['trade_date'].min()
    con.execute("DELETE FROM raw_bhav_copy WHERE source = 'NSE' AND trade_date >= ?", [min_new])

    # Insert into DuckDB
    con.execute("INSERT INTO raw_bhav_copy SELECT * FROM combined")

    # Update checkpoint
    max_date = combined['trade_date'].max()
    total = con.execute("SELECT COUNT(*) FROM raw_bhav_copy").fetchone()[0]
    set_checkpoint("bhav_copy", max_date, total)
    logger.info(f"✅ Loaded {len(combined):,} new rows into raw_bhav_copy (total: {total:,})")

    # Quick stats
    stats = con.execute("""
        SELECT symbol,
               COUNT(DISTINCT trade_date) as trading_days,
               COUNT(*) as total_rows,
               MIN(trade_date) as first_date,
               MAX(trade_date) as last_date
        FROM raw_bhav_copy
        WHERE option_type IN ('CE', 'PE')
        GROUP BY symbol
    """).fetchdf()
    print("\n📊 Data Summary:")
    print(stats.to_string(index=False))

    con.close()


def main():
    parser = argparse.ArgumentParser(description="NSE F&O Bhav Copy Downloader")
    parser.add_argument("--start", type=str, help="Start date YYYY-MM-DD")
    parser.add_argument("--end", type=str, help="End date YYYY-MM-DD")
    parser.add_argument("--reload", action="store_true", help="Re-parse all CSVs into DB")
    parser.add_argument("--download-only", action="store_true", help="Only download, don't parse")
    parser.add_argument("--parse-only", action="store_true", help="Only parse existing CSVs")
    args = parser.parse_args()

    start = datetime.strptime(args.start, "%Y-%m-%d").date() if args.start else HIST_START
    end = datetime.strptime(args.end, "%Y-%m-%d").date() if args.end else HIST_END

    # Create logs dir
    Path("logs").mkdir(exist_ok=True)

    if args.parse_only or args.reload:
        load_bhav_copies_to_db()
    elif args.download_only:
        download_all_bhav_copies(start, end)
    else:
        # Default: download then parse
        download_all_bhav_copies(start, end)
        load_bhav_copies_to_db()


if __name__ == "__main__":
    main()
