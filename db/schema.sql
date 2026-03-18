-- ============================================================
-- Options Predictor — DuckDB Schema
-- Indian Markets: Nifty 50, Bank Nifty, Sensex, MCX Crude Oil
-- ============================================================

-- ─── Raw Bhav Copy Data (one row per contract per day) ───
CREATE TABLE IF NOT EXISTS raw_bhav_copy (
    trade_date       DATE NOT NULL,
    instrument       VARCHAR NOT NULL,     -- FUTIDX, FUTSTK, OPTIDX, OPTSTK
    symbol           VARCHAR NOT NULL,     -- NIFTY, BANKNIFTY, etc.
    expiry_date      DATE NOT NULL,
    strike_price     DOUBLE,
    option_type      VARCHAR,              -- CE, PE, or XX for futures
    open             DOUBLE,
    high             DOUBLE,
    low              DOUBLE,
    close            DOUBLE,
    settle_price     DOUBLE,
    contracts        BIGINT,
    value_lakhs      DOUBLE,
    open_interest    BIGINT,
    change_in_oi     BIGINT,
    source           VARCHAR DEFAULT 'NSE' -- NSE or MCX
);

-- ─── Daily OHLCV (index/commodity level, one row per day) ───
CREATE TABLE IF NOT EXISTS daily_ohlcv (
    trade_date       DATE NOT NULL,
    symbol           VARCHAR NOT NULL,     -- NIFTY, BANKNIFTY, SENSEX, CRUDEOIL
    open             DOUBLE,
    high             DOUBLE,
    low              DOUBLE,
    close            DOUBLE,
    volume           BIGINT,
    prev_close       DOUBLE,
    change_pct       DOUBLE,
    PRIMARY KEY (trade_date, symbol)
);

-- ─── India VIX Daily ───
CREATE TABLE IF NOT EXISTS india_vix (
    trade_date       DATE PRIMARY KEY,
    open             DOUBLE,
    high             DOUBLE,
    low              DOUBLE,
    close            DOUBLE,
    change_pct       DOUBLE
);

-- ─── FII / DII Daily Activity ───
CREATE TABLE IF NOT EXISTS fii_dii_activity (
    trade_date       DATE NOT NULL,
    participant      VARCHAR NOT NULL,     -- FII or DII
    segment          VARCHAR NOT NULL,     -- INDEX_FUTURES, INDEX_OPTIONS, STOCK_FUTURES, STOCK_OPTIONS
    buy_contracts    BIGINT,
    buy_value_cr     DOUBLE,
    sell_contracts   BIGINT,
    sell_value_cr    DOUBLE,
    net_value_cr     DOUBLE,              -- buy - sell
    oi_at_eod        BIGINT,              -- open interest at end of day
    PRIMARY KEY (trade_date, participant, segment)
);

-- ─── Global Market Data (daily) ───
CREATE TABLE IF NOT EXISTS global_data (
    trade_date       DATE NOT NULL,
    ticker           VARCHAR NOT NULL,     -- BRENT, WTI, DXY, USDINR, SP500, etc.
    open             DOUBLE,
    high             DOUBLE,
    low              DOUBLE,
    close            DOUBLE,
    change_pct       DOUBLE,
    PRIMARY KEY (trade_date, ticker)
);

-- ─── Derived: Daily Option Chain Summary ───
-- Computed from raw_bhav_copy, one row per instrument per day
CREATE TABLE IF NOT EXISTS daily_option_chain_summary (
    trade_date           DATE NOT NULL,
    symbol               VARCHAR NOT NULL,   -- NIFTY, BANKNIFTY, SENSEX, CRUDEOIL
    expiry_date          DATE NOT NULL,      -- nearest expiry used

    -- PCR
    pcr_oi               DOUBLE,             -- total put OI / total call OI
    pcr_volume           DOUBLE,             -- total put vol / total call vol

    -- Max Pain
    max_pain_strike      DOUBLE,
    spot_distance_to_max_pain_pct  DOUBLE,   -- (spot - max_pain) / spot * 100

    -- ATM OI Analysis
    atm_strike           DOUBLE,
    atm_call_oi          BIGINT,
    atm_put_oi           BIGINT,
    atm_call_oi_change   BIGINT,
    atm_put_oi_change    BIGINT,

    -- OI at key strikes (ATM ± 2 strikes)
    total_call_oi_near_atm   BIGINT,         -- sum of call OI at ATM, ATM+1, ATM+2
    total_put_oi_near_atm    BIGINT,

    -- IV
    atm_iv               DOUBLE,             -- implied vol at ATM strike
    iv_percentile        DOUBLE,             -- vs last 252 days

    -- Totals
    total_call_oi        BIGINT,
    total_put_oi         BIGINT,
    total_call_volume    BIGINT,
    total_put_volume     BIGINT,

    PRIMARY KEY (trade_date, symbol, expiry_date)
);

-- ─── Derived: Technical Indicators ───
CREATE TABLE IF NOT EXISTS daily_technicals (
    trade_date           DATE NOT NULL,
    symbol               VARCHAR NOT NULL,

    rsi_14               DOUBLE,
    macd_line            DOUBLE,
    macd_signal          DOUBLE,
    macd_histogram       DOUBLE,
    supertrend           DOUBLE,
    supertrend_direction INTEGER,            -- 1 = bullish, -1 = bearish
    bollinger_upper      DOUBLE,
    bollinger_lower      DOUBLE,
    bollinger_pct_b      DOUBLE,
    sma_20               DOUBLE,
    sma_50               DOUBLE,
    sma_200              DOUBLE,
    distance_sma20_pct   DOUBLE,
    distance_sma50_pct   DOUBLE,
    distance_sma200_pct  DOUBLE,
    prev_day_range       DOUBLE,             -- high - low
    gap_pct              DOUBLE,             -- (today open - prev close) / prev close

    PRIMARY KEY (trade_date, symbol)
);

-- ─── Derived: FII/DII Summary (simplified for features) ───
CREATE TABLE IF NOT EXISTS daily_fii_dii_summary (
    trade_date              DATE PRIMARY KEY,
    fii_index_futures_net_cr    DOUBLE,
    fii_index_options_net_cr    DOUBLE,
    fii_total_net_cr            DOUBLE,
    dii_total_net_cr            DOUBLE,
    fii_index_futures_oi        BIGINT,
    fii_long_short_ratio        DOUBLE       -- FII long / FII short in index futures
);

-- ─── News Sentiment (from LLM) ───
CREATE TABLE IF NOT EXISTS daily_sentiment (
    trade_date           DATE NOT NULL,
    symbol               VARCHAR NOT NULL,   -- NIFTY, BANKNIFTY, SENSEX, CRUDEOIL, MARKET (general)
    avg_sentiment        DOUBLE,             -- -1 to +1
    bullish_count        INTEGER,
    bearish_count        INTEGER,
    neutral_count        INTEGER,
    top_event_type       VARCHAR,            -- earnings, rbi_policy, global_shock, etc.
    top_event_impact     VARCHAR,            -- bullish, bearish, neutral
    PRIMARY KEY (trade_date, symbol)
);

-- ─── Feature Table (final, ready for ML) ───
CREATE TABLE IF NOT EXISTS feature_table (
    trade_date           DATE NOT NULL,
    symbol               VARCHAR NOT NULL,

    -- Target
    label                VARCHAR,             -- PUT, CALL, HOLD
    actual_move_points   DOUBLE,              -- close - open for the day
    actual_move_pct      DOUBLE,

    -- Option chain features
    pcr_oi               DOUBLE,
    pcr_volume           DOUBLE,
    max_pain_distance_pct DOUBLE,
    atm_call_oi          BIGINT,
    atm_put_oi           BIGINT,
    atm_call_oi_change   BIGINT,
    atm_put_oi_change    BIGINT,
    near_atm_call_oi     BIGINT,
    near_atm_put_oi      BIGINT,
    atm_iv               DOUBLE,
    iv_percentile        DOUBLE,

    -- Technicals
    rsi_14               DOUBLE,
    macd_histogram       DOUBLE,
    supertrend_direction INTEGER,
    bollinger_pct_b      DOUBLE,
    distance_sma20_pct   DOUBLE,
    distance_sma50_pct   DOUBLE,
    gap_pct              DOUBLE,
    prev_day_range       DOUBLE,

    -- FII/DII
    fii_index_futures_net_cr    DOUBLE,
    fii_index_options_net_cr    DOUBLE,
    fii_long_short_ratio        DOUBLE,
    dii_total_net_cr            DOUBLE,

    -- Global cues
    brent_change_pct     DOUBLE,
    dxy_change_pct       DOUBLE,
    usdinr_change_pct    DOUBLE,
    sp500_change_pct     DOUBLE,
    india_vix            DOUBLE,
    india_vix_change_pct DOUBLE,

    -- Sentiment (from LLM)
    avg_sentiment        DOUBLE,
    top_event_type       VARCHAR,

    -- Time features
    day_of_week          INTEGER,             -- 0=Mon, 4=Fri
    is_expiry_day        BOOLEAN,
    days_to_expiry       INTEGER,
    is_monthly_expiry_week BOOLEAN,

    PRIMARY KEY (trade_date, symbol)
);

-- ─── Data Checkpoint (tracks last successful fetch per source) ───
CREATE TABLE IF NOT EXISTS data_checkpoint (
    source           VARCHAR PRIMARY KEY,    -- bhav_copy, global_data, index_ohlcv, india_vix, fii_dii
    last_date        DATE NOT NULL,          -- last date with data successfully loaded
    rows_loaded      BIGINT DEFAULT 0,
    updated_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ─── Trade Log (for live trading phase) ───
CREATE TABLE IF NOT EXISTS trade_log (
    trade_date           DATE NOT NULL,
    symbol               VARCHAR NOT NULL,
    signal               VARCHAR NOT NULL,    -- PUT, CALL, HOLD
    confidence_pct       DOUBLE,
    strike_selected      DOUBLE,
    entry_price          DOUBLE,
    exit_price           DOUBLE,
    pnl                  DOUBLE,
    lot_size             INTEGER,
    entry_time           TIMESTAMP,
    exit_time            TIMESTAMP,
    reason               TEXT,                -- LLM-generated explanation
    features_json        TEXT,                -- snapshot of features used
    PRIMARY KEY (trade_date, symbol)
);
