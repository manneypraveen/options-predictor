from __future__ import annotations

"""
FII/DII Daily Activity Fetcher

NSE publishes participant-wise OI and trading data daily.
This fetches historical FII/DII F&O activity.

Sources:
- NSE Participant-wise OI data:
  https://archives.nseindia.com/content/nsccl/fao_participant_oi_<date>.csv
- NSE FII/DII trading activity:
  https://archives.nseindia.com/content/fo/fii_stats_<date>.xls

Usage:
    python -m data.fii_dii_fetcher
"""

import io
import time
from datetime import date, timedelta, datetime

import duckdb
import requests
import pandas as pd
from tqdm import tqdm
from loguru import logger

from config.settings import DB_PATH, HIST_START, HIST_END, NSE_HEADERS


# NSE Participant-wise OI URL pattern
PARTICIPANT_OI_URL = (
    "https://archives.nseindia.com/content/nsccl/"
    "fao_participant_oi_{date}.csv"
)

# Alternative: FII stats
FII_STATS_URL = (
    "https://archives.nseindia.com/content/fo/"
    "fii_stats_{date}-{month}-{year}.xls"
)


def get_trading_days(start: date, end: date) -> list[date]:
    """Generate all weekdays in range."""
    days = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


def download_participant_oi(d: date, session: requests.Session) -> pd.DataFrame | None:
    """
    Download participant-wise OI for a given date.

    This CSV has columns like:
    Client Type, Future Index Long, Future Index Short,
    Option Index Call Long, Option Index Call Short,
    Option Index Put Long, Option Index Put Short, ...
    """
    date_str = d.strftime("%d%m%Y")
    url = PARTICIPANT_OI_URL.format(date=date_str)

    try:
        session.get("https://www.nseindia.com/", headers=NSE_HEADERS, timeout=10)
        time.sleep(0.3)

        resp = session.get(url, headers=NSE_HEADERS, timeout=15)
        if resp.status_code != 200:
            return None

        df = pd.read_csv(io.StringIO(resp.text))
        df.columns = df.columns.str.strip()

        # Filter for FII/FPI and DII rows
        fii_row = df[df["Client Type"].str.contains("FII|FPI", case=False, na=False)]
        dii_row = df[df["Client Type"].str.contains("DII", case=False, na=False)]

        rows = []
        for participant, row_data in [("FII", fii_row), ("DII", dii_row)]:
            if row_data.empty:
                continue
            r = row_data.iloc[0]

            # Index Futures
            rows.append({
                "trade_date": d,
                "participant": participant,
                "segment": "INDEX_FUTURES",
                "buy_contracts": int(r.get("Future Index Long", 0)),
                "buy_value_cr": 0,
                "sell_contracts": int(r.get("Future Index Short", 0)),
                "sell_value_cr": 0,
                "net_value_cr": 0,
                "oi_at_eod": int(r.get("Future Index Long", 0)) + int(r.get("Future Index Short", 0)),
            })

            # Index Options
            call_long = int(r.get("Option Index Call Long", 0))
            call_short = int(r.get("Option Index Call Short", 0))
            put_long = int(r.get("Option Index Put Long", 0))
            put_short = int(r.get("Option Index Put Short", 0))
            rows.append({
                "trade_date": d,
                "participant": participant,
                "segment": "INDEX_OPTIONS",
                "buy_contracts": call_long + put_long,
                "buy_value_cr": 0,
                "sell_contracts": call_short + put_short,
                "sell_value_cr": 0,
                "net_value_cr": 0,
                "oi_at_eod": call_long + call_short + put_long + put_short,
            })

        return pd.DataFrame(rows) if rows else None

    except Exception as e:
        logger.debug(f"FII/DII fetch failed for {d}: {e}")
        return None


def fetch_all_fii_dii():
    """Fetch FII/DII data for full historical range."""
    days = get_trading_days(HIST_START, HIST_END)
    logger.info(f"Fetching FII/DII data: {HIST_START} to {HIST_END}")

    session = requests.Session()
    con = duckdb.connect(str(DB_PATH))
    con.execute("DELETE FROM fii_dii_activity")

    all_dfs = []
    success = 0

    for d in tqdm(days, desc="Fetching FII/DII"):
        df = download_participant_oi(d, session)
        if df is not None:
            all_dfs.append(df)
            success += 1

        time.sleep(1.0)  # rate limit

    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        con.execute("INSERT INTO fii_dii_activity SELECT * FROM combined")
        logger.info(f"✅ Loaded FII/DII data: {success} days, {len(combined)} rows")
    else:
        logger.warning("No FII/DII data fetched!")

    con.close()


def build_fii_dii_summary():
    """Build simplified daily FII/DII summary for features."""
    con = duckdb.connect(str(DB_PATH))
    con.execute("DELETE FROM daily_fii_dii_summary")

    con.execute("""
        INSERT INTO daily_fii_dii_summary
        SELECT
            trade_date,
            SUM(CASE WHEN participant='FII' AND segment='INDEX_FUTURES'
                THEN buy_contracts - sell_contracts ELSE 0 END) as fii_index_futures_net_cr,
            SUM(CASE WHEN participant='FII' AND segment='INDEX_OPTIONS'
                THEN buy_contracts - sell_contracts ELSE 0 END) as fii_index_options_net_cr,
            SUM(CASE WHEN participant='FII'
                THEN buy_contracts - sell_contracts ELSE 0 END) as fii_total_net_cr,
            SUM(CASE WHEN participant='DII'
                THEN buy_contracts - sell_contracts ELSE 0 END) as dii_total_net_cr,
            SUM(CASE WHEN participant='FII' AND segment='INDEX_FUTURES'
                THEN oi_at_eod ELSE 0 END) as fii_index_futures_oi,
            CASE
                WHEN SUM(CASE WHEN participant='FII' AND segment='INDEX_FUTURES'
                    THEN sell_contracts ELSE 0 END) > 0
                THEN CAST(SUM(CASE WHEN participant='FII' AND segment='INDEX_FUTURES'
                    THEN buy_contracts ELSE 0 END) AS DOUBLE) /
                    SUM(CASE WHEN participant='FII' AND segment='INDEX_FUTURES'
                    THEN sell_contracts ELSE 0 END)
                ELSE NULL
            END as fii_long_short_ratio
        FROM fii_dii_activity
        GROUP BY trade_date
    """)

    count = con.execute("SELECT COUNT(*) FROM daily_fii_dii_summary").fetchone()[0]
    logger.info(f"✅ Built FII/DII summary: {count} days")
    con.close()


def main():
    fetch_all_fii_dii()
    build_fii_dii_summary()


if __name__ == "__main__":
    main()
