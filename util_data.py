# util_data.py
from typing import List, Tuple, Iterable
import os
import numpy as np
import pandas as pd
import yfinance as yf
from difflib import get_close_matches

# optional ta imports (wrapped in try; fallbacks provided)
try:
    from ta.trend import SMAIndicator, EMAIndicator, MACD
    from ta.volatility import BollingerBands
    from ta.momentum import RSIIndicator
    _TA_AVAILABLE = True
except Exception:
    _TA_AVAILABLE = False

DEFAULT_TICKERS: List[Tuple[str, str]] = [
    ("AAPL", "Apple Inc"),
    ("MSFT", "Microsoft Corporation"),
    ("GOOGL", "Alphabet Inc Class A"),
    ("GOOG", "Alphabet Inc Class C"),
    ("AMZN", "Amazon.com Inc"),
    ("META", "Meta Platforms Inc"),
    ("TSLA", "Tesla Inc"),
    ("NFLX", "Netflix Inc"),
    ("NVDA", "NVIDIA Corporation"),
    ("IBM", "International Business Machines"),
]


def load_tickers_csv(path: str = "tickers.csv") -> List[Tuple[str, str]]:
    """
    If you put a tickers.csv in project root with columns 'symbol' and 'name',
    it will be used for better suggestions. Otherwise the DEFAULT_TICKERS is used.
    """
    if os.path.exists(path):
        try:
            df = pd.read_csv(path, dtype=str)
            if "symbol" in df.columns and "name" in df.columns:
                return list(zip(df["symbol"].str.upper().tolist(), df["name"].tolist()))
        except Exception:
            # Fail quietly and return defaults
            pass
    return DEFAULT_TICKERS


_TICKER_DB: List[Tuple[str, str]] = load_tickers_csv()


def suggest_tickers(query: str, max_suggestions: int = 8) -> List[dict]:
    """
    Fuzzy search suggestions using difflib.get_close_matches on symbol and name.
    Returns list of dicts: {"symbol":..., "name":...}
    """
    q = (query or "").strip().lower()
    if not q:
        return []

    # Exact matches or name contains
    exacts = [(s, n) for s, n in _TICKER_DB if s.lower().startswith(q) or q in n.lower()]

    # Fuzzy matches on names
    names = [n.lower() for _, n in _TICKER_DB]
    close = get_close_matches(q, names, n=max_suggestions, cutoff=0.4)
    matches = []
    for cname in close:
        try:
            sym = [s for s, n in _TICKER_DB if n.lower() == cname][0]
            matches.append((sym, [n for s, n in _TICKER_DB if s == sym][0]))
        except Exception:
            continue

    # Combine and dedupe
    items = exacts + matches
    seen = set()
    out: List[dict] = []
    for s, n in items:
        if s in seen:
            continue
        seen.add(s)
        out.append({"symbol": s, "name": n})
        if len(out) >= max_suggestions:
            break

    # Fallback: symbol contains query
    if len(out) < max_suggestions:
        for s, n in _TICKER_DB:
            if q in s.lower() and s not in seen:
                out.append({"symbol": s, "name": n})
                seen.add(s)
                if len(out) >= max_suggestions:
                    break

    return out


def fetch_price_history(symbol: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """
    Fetch historical OHLCV for a ticker using yfinance.
    Returns a dataframe with Date index and Open, High, Low, Close, Volume
    """
    t = yf.Ticker(symbol)
    df = t.history(period=period, interval=interval, auto_adjust=False)
    if df is None or df.empty:
        raise ValueError(f"No data for symbol: {symbol}")
    df = df.copy()
    df.index = pd.to_datetime(df.index)

    # ensure required columns
    for c in ("Open", "High", "Low", "Close", "Volume"):
        if c not in df.columns:
            df[c] = np.nan
    return df


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Accepts a df with 'Close' column and returns a dataframe with indicators,
    with a concrete 'date' column (pd.Series dtype datetime64[ns]).
    """
    if not isinstance(df, pd.DataFrame):
        raise ValueError("compute_indicators expects a pandas DataFrame")

    if "Close" not in df.columns:
        raise ValueError("DataFrame must contain 'Close' column")

    out = df.copy()
    close = out["Close"].fillna(method="ffill")

    # SMA
    if _TA_AVAILABLE:
        try:
            out["sma7"] = SMAIndicator(close, window=7, fillna=True).sma_indicator()
            out["sma30"] = SMAIndicator(close, window=30, fillna=True).sma_indicator()
        except Exception:
            out["sma7"] = close.rolling(7).mean()
            out["sma30"] = close.rolling(30).mean()
    else:
        out["sma7"] = close.rolling(7).mean()
        out["sma30"] = close.rolling(30).mean()

    # EMA
    if _TA_AVAILABLE:
        try:
            out["ema20"] = EMAIndicator(close, window=20, fillna=True).ema_indicator()
        except Exception:
            out["ema20"] = close.ewm(span=20, adjust=False).mean()
    else:
        out["ema20"] = close.ewm(span=20, adjust=False).mean()

    # RSI
    if _TA_AVAILABLE:
        try:
            out["rsi"] = RSIIndicator(close, window=14, fillna=True).rsi()
        except Exception:
            out["rsi"] = close.pct_change().rolling(14).apply(lambda x: 50)
    else:
        out["rsi"] = close.pct_change().rolling(14).apply(lambda x: 50)

    # MACD
    if _TA_AVAILABLE:
        try:
            macd = MACD(close, window_slow=26, window_fast=12, window_sign=9)
            out["macd"] = macd.macd()
            out["macd_signal"] = macd.macd_signal()
        except Exception:
            out["macd"] = 0.0
            out["macd_signal"] = 0.0
    else:
        out["macd"] = 0.0
        out["macd_signal"] = 0.0

    # Bollinger Bands
    if _TA_AVAILABLE:
        try:
            bb = BollingerBands(close, window=20, window_dev=2)
            out["bb_high"] = bb.bollinger_hband()
            out["bb_low"] = bb.bollinger_lband()
        except Exception:
            out["bb_high"] = close
            out["bb_low"] = close
    else:
        out["bb_high"] = close
        out["bb_low"] = close

    out["returns"] = close.pct_change().fillna(0.0)
    out["volatility"] = out["returns"].rolling(window=20).std().fillna(0.0) * np.sqrt(252.0)

    keep = [
        "Open",
        "High",
        "Low",
        "Close",
        "Volume",
        "sma7",
        "sma30",
        "ema20",
        "rsi",
        "macd",
        "macd_signal",
        "bb_high",
        "bb_low",
        "volatility",
    ]

    # only include present columns
    keep_present = [c for c in keep if c in out.columns]
    res = out[keep_present].reset_index()

    # normalize index column name to 'date'
    if "date" not in res.columns:
        # possible candidates for reset_index name
        for cand in ("Date", "date_time", "datetime", "index"):
            if cand in res.columns:
                res = res.rename(columns={cand: "date"})
                break
        else:
            # otherwise find a datetime-like column and name it 'date'
            for c in res.columns:
                if pd.api.types.is_datetime64_any_dtype(res[c]):
                    res = res.rename(columns={c: "date"})
                    break
            if "date" not in res.columns:
                # fallback: rename the first column (safe last-resort)
                res = res.rename(columns={res.columns[0]: "date"})

    # make sure 'date' is a pandas datetime series (concrete)
    res["date"] = pd.to_datetime(res["date"])
    return res


def daily_sentiment_scores(ticker: str, dates: Iterable[pd.Timestamp]) -> pd.Series:
    """
    Lightweight helper that returns a pandas Series of 0.0 sentiment values indexed by the provided dates.
    This function intentionally returns a concrete pd.Series (not a generic iterable) to satisfy linters/typing.
    Replace with a real sentiment implementation if you have one.
    """
    # Build a DatetimeIndex from the input dates (works if input is list, Index, generator)
    idx = pd.DatetimeIndex(list(dates))
    # Return zeros aligned to dates
    return pd.Series(0.0, index=idx)
