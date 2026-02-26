"""
Configuration for Options Predictor — Indian Markets
Instruments: Nifty 50, Bank Nifty, Sensex, MCX Crude Oil
"""

import os
from datetime import date, datetime
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ─── Paths ───
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data_store"
RAW_DIR = DATA_DIR / "raw"
BHAV_DIR = RAW_DIR / "bhav_copies"
MCX_DIR = RAW_DIR / "mcx_bhav"
PROCESSED_DIR = DATA_DIR / "processed"
DB_PATH = DATA_DIR / "options_predictor.duckdb"

# Create dirs
for d in [RAW_DIR, BHAV_DIR, MCX_DIR, PROCESSED_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ─── Date Range ───
HIST_START = date(2024, 2, 1)
HIST_END = date(2026, 2, 21)  # yesterday or last trading day

# ─── Kite Connect ───
KITE_API_KEY = os.getenv("KITE_API_KEY", "")
KITE_API_SECRET = os.getenv("KITE_API_SECRET", "")
KITE_ACCESS_TOKEN = os.getenv("KITE_ACCESS_TOKEN", "")

# ─── NVIDIA Brev ───
BREV_NIM_URL = os.getenv("BREV_NIM_URL", "")
BREV_API_KEY = os.getenv("BREV_API_KEY", "")

# ─── Instruments ───
# NSE F&O symbols as they appear in bhav copies
INSTRUMENTS = {
    "NIFTY": {
        "name": "Nifty 50",
        "exchange": "NFO",
        "bhav_symbol": "NIFTY",
        "yfinance_symbol": "^NSEI",
        "lot_size": 75,  # as of 2024-25, verify current
        "expiry_day": "Tuesday",  # weekly expiry
        "point_threshold": 50,  # min move for PUT/CALL label
    },
    "BANKNIFTY": {
        "name": "Bank Nifty",
        "exchange": "NFO",
        "bhav_symbol": "BANKNIFTY",
        "yfinance_symbol": "^NSEBANK",
        "lot_size": 30,  # verify current
        "expiry_day": "Wednesday",
        "point_threshold": 100,
    },
    "SENSEX": {
        "name": "Sensex",
        "exchange": "BFO",
        "bhav_symbol": "SENSEX",
        "yfinance_symbol": "^BSESN",
        "lot_size": 20,  # verify current
        "expiry_day": "Friday",
        "point_threshold": 150,
    },
    "CRUDEOIL": {
        "name": "Crude Oil",
        "exchange": "MCX",
        "bhav_symbol": "CRUDEOIL",
        "yfinance_symbol": "CL=F",  # WTI as proxy for yfinance
        "lot_size": 100,  # barrels
        "expiry_day": "19th of month",  # MCX crude expiry
        "point_threshold": 40,  # INR per barrel
    },
}

# Symbols we filter from bhav copies
NSE_FO_SYMBOLS = ["NIFTY", "BANKNIFTY"]
BSE_FO_SYMBOLS = ["SENSEX"]
MCX_SYMBOLS = ["CRUDEOIL"]

# ─── Global Cues (yfinance tickers) ───
GLOBAL_TICKERS = {
    "BRENT": "BZ=F",       # Brent Crude
    "WTI": "CL=F",         # WTI Crude
    "DXY": "DX-Y.NYB",     # Dollar Index
    "USDINR": "INR=X",     # USD/INR
    "SP500": "^GSPC",       # S&P 500
    "VIX": "^VIX",          # US VIX
    "INDIA_VIX": "^INDIAVIX",  # India VIX
    "NIKKEI": "^N225",      # Nikkei
    "HANGSENG": "^HSI",     # Hang Seng
    "SGX_NIFTY": "XINA50.SS",  # best available proxy
}

# ─── NSE Bhav Copy URL Pattern ───
# Format: https://archives.nseindia.com/content/historical/DERIVATIVES/2024/FEB/fo01FEB2024bhav.csv.zip
NSE_BHAV_URL_TEMPLATE = (
    "https://archives.nseindia.com/content/historical/DERIVATIVES/"
    "{year}/{month_upper}/fo{day}{month_upper}{year}bhav.csv.zip"
)

# NSE archives headers (needed to avoid 403)
NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Referer": "https://www.nseindia.com/",
}

# ─── Feature Engineering Config ───
TECHNICAL_PERIODS = {
    "rsi_period": 14,
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "supertrend_period": 10,
    "supertrend_multiplier": 3,
    "bollinger_period": 20,
    "bollinger_std": 2,
    "sma_short": 20,
    "sma_long": 50,
    "sma_very_long": 200,
}

# ─── Model Config ───
TRAIN_SPLIT_DATE = date(2025, 8, 1)  # 18 months train
VALIDATION_START = date(2025, 8, 1)   # 6 months validation
LABEL_CLASSES = ["PUT", "CALL", "HOLD"]

# ─── Scoring Weights (for instrument selection) ───
SCORING_WEIGHTS = {
    "global_cues": 0.20,
    "fii_dii": 0.20,
    "sentiment": 0.20,
    "option_chain": 0.25,
    "technicals": 0.15,
}

# ─── Trading Config ───
MAX_LOTS = 1
TRADE_TYPE = "BUY"  # we only buy options, no selling
SQUARE_OFF_TIME = "15:15"  # IST, before market close
