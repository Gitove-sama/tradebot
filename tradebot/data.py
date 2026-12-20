"""Public spot candles indexed by UTC opening time."""
import logging
from pathlib import Path

import ccxt
import numpy as np
import pandas as pd

from .config import COINS, Config

COLUMNS = ["open", "high", "low", "close", "volume"]


def synthetic(index: pd.DatetimeIndex, seed: int = 1) -> pd.DataFrame:
    """Deterministic random walk for offline demos."""
    rng = np.random.default_rng(seed)
    prices = 100*np.exp(rng.normal(.0005, .03, len(index)+1).cumsum())
    o, c = prices[:-1], prices[1:]
    return pd.DataFrame(dict(open=o, high=np.maximum(o,c)*1.01,
                             low=np.minimum(o,c)*.99, close=c, volume=100), index=index)


def download(api: ccxt.Exchange, symbol: str, tf: str, start: int,
             end: int, path: Path) -> pd.DataFrame:
    """Fetch [start, end) in milliseconds, resuming a contiguous cache."""
    step = ccxt.Exchange.parse_timeframe(tf)*1000
    cursor = start
    rows = {}
    if path.exists():
        rows = {int(t): values for t, *values in pd.read_csv(path).itertuples(index=False, name=None)
                if start <= t <= end-step}
    while cursor+step <= end:
        if cursor in rows:
            cursor += step
            continue
        batch = api.fetch_ohlcv(symbol, tf, cursor, max(2, min(500, (end-cursor)//step)))
        rows.update({t: values for t, *values in batch if cursor <= t <= end-step})
        if cursor not in rows:
            raise ValueError(f"Missing candle for {symbol} at {pd.to_datetime(cursor, unit='ms', utc=True)}")
    frame = pd.DataFrame.from_dict(rows, orient="index", columns=COLUMNS).sort_index()
    if frame.empty or frame.isna().any().any() or (frame[COLUMNS[:4]] <= 0).any().any():
        raise ValueError(f"Invalid candles for {symbol}")
    path.parent.mkdir(exist_ok=True, parents=True)
    frame.to_csv(path, index_label="timestamp")
    frame.index = pd.to_datetime(frame.index, unit="ms", utc=True)
    return frame


def history(cfg: Config, demo: bool = False) -> dict[str, pd.DataFrame]:
    """Four years plus indicator warm-up. Never silently substitute demo prices."""
    tf = cfg.timeframe
    step = ccxt.Exchange.parse_timeframe(tf)*1000
    end = ccxt.Exchange.milliseconds()//step*step
    start = end-(1461*86400000//step + 200)*step
    if demo:
        index = pd.to_datetime(range(start, end, step), unit="ms", utc=True)
        return {coin: synthetic(index, i) for i, coin in enumerate(COINS)}
    api = getattr(ccxt, cfg.exchange)({"options": {"defaultType": "spot",
                                                    "fetchMarkets": {"types": ["spot"]}}})
    if tf not in api.timeframes:
        raise ValueError("Unsupported exchange timeframe")
    markets = api.load_markets()
    data = {}
    for coin in COINS:
        symbol = coin+"/USDT"
        market = markets.get(symbol)
        if not market or not market["spot"] or market["active"] is False:
            logging.warning("Skipping unavailable spot pair %s", symbol)
            continue
        path = Path("cache")/f"{cfg.exchange}_{coin}_{tf}.csv"
        data[coin] = download(api, symbol, tf, start, end, path)
    if not data:
        raise ValueError("No listed pairs")
    return data
