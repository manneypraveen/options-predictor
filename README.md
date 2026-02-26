# 🎯 AI Options Predictor — Indian Markets

**Instruments:** Nifty 50 · Bank Nifty · Sensex · MCX Crude Oil  
**Setup:** MacBook Pro + NVIDIA Brev  
**Strategy:** 1 lot/day, day trade only, buy options only

---

## Quick Start

```bash
# 1. Clone/copy this project
cd options-predictor

# 2. Create virtual env
python3 -m venv venv
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Set up credentials
cp .env.example .env
# Edit .env — add your Kite API key, API secret, Brev endpoint

# 5. Run Day 1 data collection
python run_day1.py
```

## 3-Week Plan

| Week | What | Script |
|------|------|--------|
| **1** | Download 2 years data, compute features | `run_day1.py` → `features/builder.py` |
| **2** | Train XGBoost model, set up Brev LLM | `model/train.py` → `llm/sentiment.py` |
| **3** | Build daily pipeline, Telegram alerts, go live | `pipeline/daily_runner.py` |

## Project Structure

```
options-predictor/
├── config/settings.py        # All configuration
├── data/
│   ├── downloader.py         # NSE bhav copy downloader (2 years)
│   ├── global_fetcher.py     # Brent, DXY, USDINR, VIX via yfinance
│   └── fii_dii_fetcher.py    # FII/DII from NSE archives
├── features/
│   ├── option_chain.py       # PCR, max pain, OI from bhav copies
│   ├── technicals.py         # RSI, MACD, VWAP, Supertrend
│   └── builder.py            # Combines all into feature table
├── model/
│   ├── labeler.py            # PUT/CALL/HOLD labels
│   ├── train.py              # XGBoost training
│   └── predict.py            # Daily prediction
├── llm/
│   └── sentiment.py          # Brev NIM for news sentiment
├── pipeline/
│   └── daily_runner.py       # Pre-market orchestrator
├── db/
│   ├── schema.sql            # DuckDB table definitions
│   └── init_db.py            # DB setup
├── run_day1.py               # Master Day 1 script
└── requirements.txt
```

## Data Sources

| Data | Source | Cost |
|------|--------|------|
| F&O option chain (historical) | NSE bhav copy archives | Free |
| Index OHLCV | yfinance | Free |
| MCX Crude OHLCV | Kite API / yfinance | Free |
| India VIX | yfinance | Free |
| FII/DII activity | NSE participant OI data | Free |
| Global cues (Brent, DXY, etc.) | yfinance | Free |
| News sentiment | Brev LLM (Llama 3.1 8B) | ~$10-30/mo |

## Notes

- **Kite access token** expires daily at 6 AM. The daily pipeline handles re-auth.
- **NSE rate limits**: The bhav copy downloader has built-in delays (1.5s between requests).
  If you get 403 errors, wait 30 min and restart — it skips already downloaded files.
- **MCX crude oil** bhav copies need separate download from mcxindia.com.
  For V1, we use WTI (yfinance) as a proxy for crude technicals.
- **Sensex F&O** is on BSE/BFO exchange. Bhav copies are separate from NSE.
  We handle BSE bhav copies separately if needed. For V1, Sensex OHLCV comes from yfinance.
