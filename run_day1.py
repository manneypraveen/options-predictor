"""
Day 1 — Master Data Collection Script

Run this after:
1. pip install -r requirements.txt
2. cp .env.example .env  (and fill in your Kite API keys)
3. python run_day1.py

This will:
- Initialize DuckDB
- Download 2 years of NSE F&O bhav copies (~500 files, ~45 min)
- Fetch global data via yfinance (~2 min)
- Fetch FII/DII data from NSE (~30 min)
- Print summary stats
"""

import sys
from pathlib import Path
from loguru import logger

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

logger.add("logs/day1.log", rotation="10 MB")


def main():
    print("=" * 60)
    print("  OPTIONS PREDICTOR — Day 1 Data Collection")
    print("  Instruments: Nifty 50 | Bank Nifty | Sensex | Crude Oil")
    print("  Range: Feb 2024 — Feb 2026")
    print("=" * 60)
    print()

    # Step 1: Init DB
    print("📦 Step 1/5: Initializing DuckDB...")
    from db.init_db import init_db
    init_db()
    print()

    # Step 2: Show current checkpoint status
    print("📋 Step 2/5: Checking data checkpoints...")
    from db.checkpoint import print_checkpoints
    print_checkpoints()
    print()

    # Step 3: Download NSE bhav copies
    print("📥 Step 3/5: Downloading NSE F&O bhav copies...")
    print("   Already downloaded files will be skipped.")
    print()
    from data.downloader import download_all_bhav_copies, load_bhav_copies_to_db
    from config.settings import HIST_START, HIST_END
    download_all_bhav_copies(HIST_START, HIST_END)
    print()
    print("   Parsing new bhav copies into DuckDB...")
    load_bhav_copies_to_db()
    print()

    # Step 4: Global data
    print("🌍 Step 4/5: Fetching global data (yfinance)...")
    print("   Only new dates will be fetched.")
    from data.global_fetcher import main as fetch_global
    fetch_global()
    print()

    # Step 5: FII/DII
    print("🏦 Step 5/5: Fetching FII/DII data from NSE...")
    print("   Only new dates will be fetched.")
    from data.fii_dii_fetcher import main as fetch_fii_dii
    fetch_fii_dii()
    print()

    # Summary
    print("=" * 60)
    print("  ✅ DAY 1 DATA COLLECTION COMPLETE")
    print("=" * 60)
    print()
    print_summary()


def print_summary():
    """Print data summary from DuckDB."""
    import duckdb
    from config.settings import DB_PATH

    con = duckdb.connect(str(DB_PATH))

    print("📊 Database Summary:")
    print("-" * 40)

    tables = [
        ("raw_bhav_copy", "SELECT COUNT(*), COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date) FROM raw_bhav_copy"),
        ("daily_ohlcv", "SELECT COUNT(*), COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date) FROM daily_ohlcv"),
        ("india_vix", "SELECT COUNT(*), COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date) FROM india_vix"),
        ("global_data", "SELECT COUNT(*), COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date) FROM global_data"),
        ("fii_dii_activity", "SELECT COUNT(*), COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date) FROM fii_dii_activity"),
        ("daily_fii_dii_summary", "SELECT COUNT(*), COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date) FROM daily_fii_dii_summary"),
    ]

    for table_name, query in tables:
        try:
            result = con.execute(query).fetchone()
            rows, days, min_d, max_d = result
            print(f"  {table_name:30s} | {rows:>8,} rows | {days:>4} days | {min_d} → {max_d}")
        except Exception:
            print(f"  {table_name:30s} | empty")

    # Bhav copy breakdown by symbol
    print()
    print("  Bhav copy by symbol (options only):")
    try:
        stats = con.execute("""
            SELECT symbol, COUNT(DISTINCT trade_date) as days, COUNT(*) as contracts
            FROM raw_bhav_copy
            WHERE option_type IN ('CE', 'PE')
            GROUP BY symbol ORDER BY symbol
        """).fetchall()
        for symbol, days, contracts in stats:
            print(f"    {symbol:15s} | {days:>4} days | {contracts:>8,} contracts")
    except Exception:
        print("    No option data yet")

    con.close()

    print()
    print("📋 Data Checkpoints:")
    from db.checkpoint import print_checkpoints
    print_checkpoints()

    print()
    print("💡 Next: Run feature engineering (Day 2)")
    print("   python -m features.builder")


if __name__ == "__main__":
    main()
