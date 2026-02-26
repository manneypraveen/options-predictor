"""
Fetch global market data via yfinance.
Brent Crude, WTI, DXY, USDINR, S&P 500, India VIX, etc.

Also fetches historical OHLCV for Nifty, Bank Nifty, Sensex
(since Kite API has limits on how far back you can go).

Usage:
    python -m data.global_fetcher
"""

import duckdb
import yfinance as yf
import pandas as pd
from loguru import logger
from config.settings import (
    DB_PATH, HIST_START, HIST_END, GLOBAL_TICKERS, INSTRUMENTS
)


def fetch_global_data():
    """Fetch all global tickers and store in DuckDB."""
    logger.info(f"Fetching global data: {HIST_START} to {HIST_END}")

    con = duckdb.connect(str(DB_PATH))
    con.execute("DELETE FROM global_data")

    all_rows = []
    for name, ticker in GLOBAL_TICKERS.items():
        try:
            df = yf.download(ticker, start=str(HIST_START), end=str(HIST_END), progress=False)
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
        con.execute("INSERT INTO global_data SELECT * FROM combined")
        count = con.execute("SELECT COUNT(*) FROM global_data").fetchone()[0]
        logger.info(f"✅ Loaded {count:,} rows into global_data")

    con.close()


def fetch_index_ohlcv():
    """Fetch Nifty, Bank Nifty, Sensex OHLCV via yfinance."""
    logger.info("Fetching index OHLCV via yfinance")

    con = duckdb.connect(str(DB_PATH))
    con.execute("DELETE FROM daily_ohlcv")

    for symbol, cfg in INSTRUMENTS.items():
        yf_ticker = cfg["yfinance_symbol"]
        try:
            df = yf.download(yf_ticker, start=str(HIST_START), end=str(HIST_END), progress=False)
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

            con.execute("INSERT INTO daily_ohlcv SELECT * FROM df")
            logger.info(f"  ✅ {symbol}: {len(df)} days")

        except Exception as e:
            logger.error(f"  ❌ {symbol}: {e}")

    # India VIX
    try:
        vix = yf.download("^INDIAVIX", start=str(HIST_START), end=str(HIST_END), progress=False)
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

            con.execute("DELETE FROM india_vix")
            con.execute("INSERT INTO india_vix SELECT * FROM vix")
            logger.info(f"  ✅ India VIX: {len(vix)} days")

    except Exception as e:
        logger.error(f"  ❌ India VIX: {e}")

    con.close()


def main():
    fetch_global_data()
    fetch_index_ohlcv()
    logger.info("🎯 Global data fetch complete")


if __name__ == "__main__":
    main()
