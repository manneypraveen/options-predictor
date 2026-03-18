"""
Fetch global market data via yfinance.
Brent Crude, WTI, DXY, USDINR, S&P 500, India VIX, etc.

Also fetches historical OHLCV for Nifty, Bank Nifty, Sensex
(since Kite API has limits on how far back you can go).

Usage:
    python -m data.global_fetcher
"""

from datetime import timedelta

import duckdb
import yfinance as yf
import pandas as pd
from loguru import logger
from config.settings import (
    DB_PATH, HIST_START, HIST_END, GLOBAL_TICKERS, INSTRUMENTS
)
from db.checkpoint import get_checkpoint, set_checkpoint


def fetch_global_data():
    """Fetch all global tickers and store in DuckDB (incremental)."""
    last_loaded = get_checkpoint("global_data")
    if last_loaded:
        fetch_start = last_loaded + timedelta(days=1)
        if fetch_start > HIST_END:
            logger.info(f"Global data already up to date (through {last_loaded})")
            return
        logger.info(f"Fetching global data incrementally: {fetch_start} to {HIST_END}")
    else:
        fetch_start = HIST_START
        logger.info(f"Fetching global data (full): {fetch_start} to {HIST_END}")

    con = duckdb.connect(str(DB_PATH))

    all_rows = []
    for name, ticker in GLOBAL_TICKERS.items():
        try:
            df = yf.download(ticker, start=str(fetch_start), end=str(HIST_END), progress=False)
            if df.empty:
                logger.warning(f"No data for {name} ({ticker})")
                continue

            # Flatten multi-index columns if present
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)

            df = df.reset_index()
            df["ticker"] = name
            df["trade_date"] = pd.to_datetime(df["Date"]).dt.date
            df["change_pct"] = df["Close"].pct_change() * 100

            df = df.rename(columns={
                "Open": "open", "High": "high", "Low": "low", "Close": "close"
            })

            df = df[["trade_date", "ticker", "open", "high", "low", "close", "change_pct"]]
            df = df.dropna(subset=["close"])
            all_rows.append(df)

            logger.info(f"  ✅ {name}: {len(df)} days")

        except Exception as e:
            logger.error(f"  ❌ {name} ({ticker}): {e}")

    if all_rows:
        combined = pd.concat(all_rows, ignore_index=True)
        # Delete any overlapping dates to avoid duplicates
        min_new = combined['trade_date'].min()
        con.execute("DELETE FROM global_data WHERE trade_date >= ?", [min_new])
        con.execute("INSERT INTO global_data SELECT * FROM combined")
        total = con.execute("SELECT COUNT(*) FROM global_data").fetchone()[0]
        max_date = combined['trade_date'].max()
        set_checkpoint("global_data", max_date, total)
        logger.info(f"✅ Loaded {len(combined):,} new rows into global_data (total: {total:,})")

    con.close()


def fetch_index_ohlcv():
    """Fetch Nifty, Bank Nifty, Sensex OHLCV via yfinance (incremental)."""
    last_loaded = get_checkpoint("index_ohlcv")
    if last_loaded:
        fetch_start = last_loaded + timedelta(days=1)
        if fetch_start > HIST_END:
            logger.info(f"Index OHLCV already up to date (through {last_loaded})")
            return
        logger.info(f"Fetching index OHLCV incrementally: {fetch_start} to {HIST_END}")
    else:
        fetch_start = HIST_START
        logger.info("Fetching index OHLCV (full)")

    con = duckdb.connect(str(DB_PATH))
    max_date = None

    for symbol, cfg in INSTRUMENTS.items():
        yf_ticker = cfg["yfinance_symbol"]
        try:
            df = yf.download(yf_ticker, start=str(fetch_start), end=str(HIST_END), progress=False)
            if df.empty:
                logger.warning(f"No OHLCV for {symbol} ({yf_ticker})")
                continue

            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)

            df = df.reset_index()
            df["symbol"] = symbol
            df["trade_date"] = pd.to_datetime(df["Date"]).dt.date
            df["prev_close"] = df["Close"].shift(1)
            df["change_pct"] = ((df["Close"] - df["prev_close"]) / df["prev_close"] * 100)

            df = df.rename(columns={
                "Open": "open", "High": "high", "Low": "low",
                "Close": "close", "Volume": "volume"
            })

            df = df[["trade_date", "symbol", "open", "high", "low", "close", "volume", "prev_close", "change_pct"]]
            df = df.dropna(subset=["close"])

            # Delete overlapping dates for this symbol
            min_new = df['trade_date'].min()
            con.execute("DELETE FROM daily_ohlcv WHERE symbol = ? AND trade_date >= ?", [symbol, min_new])
            con.execute("INSERT INTO daily_ohlcv SELECT * FROM df")
            logger.info(f"  ✅ {symbol}: {len(df)} days")

            df_max = df['trade_date'].max()
            if max_date is None or df_max > max_date:
                max_date = df_max

        except Exception as e:
            logger.error(f"  ❌ {symbol}: {e}")

    # India VIX
    last_vix = get_checkpoint("india_vix")
    vix_start = (last_vix + timedelta(days=1)) if last_vix else HIST_START
    if vix_start <= HIST_END:
        try:
            vix = yf.download("^INDIAVIX", start=str(vix_start), end=str(HIST_END), progress=False)
            if not vix.empty:
                if isinstance(vix.columns, pd.MultiIndex):
                    vix.columns = vix.columns.get_level_values(0)
                vix = vix.reset_index()
                vix["trade_date"] = pd.to_datetime(vix["Date"]).dt.date
                vix["change_pct"] = vix["Close"].pct_change() * 100
                vix = vix.rename(columns={
                    "Open": "open", "High": "high", "Low": "low", "Close": "close"
                })
                vix = vix[["trade_date", "open", "high", "low", "close", "change_pct"]]
                vix = vix.dropna(subset=["close"])

                min_vix = vix['trade_date'].min()
                con.execute("DELETE FROM india_vix WHERE trade_date >= ?", [min_vix])
                con.execute("INSERT INTO india_vix SELECT * FROM vix")
                vix_total = con.execute("SELECT COUNT(*) FROM india_vix").fetchone()[0]
                set_checkpoint("india_vix", vix['trade_date'].max(), vix_total)
                logger.info(f"  ✅ India VIX: {len(vix)} new days")
            else:
                logger.info(f"  India VIX already up to date (through {last_vix})")
        except Exception as e:
            logger.error(f"  ❌ India VIX: {e}")
    else:
        logger.info(f"  India VIX already up to date (through {last_vix})")

    if max_date:
        total = con.execute("SELECT COUNT(*) FROM daily_ohlcv").fetchone()[0]
        set_checkpoint("index_ohlcv", max_date, total)

    con.close()


def main():
    fetch_global_data()
    fetch_index_ohlcv()
    logger.info("🎯 Global data fetch complete")


if __name__ == "__main__":
    main()
