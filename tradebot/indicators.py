"""Causal indicators with full warm-up windows."""
import pandas as pd


def sma(x: pd.Series, n: int) -> pd.Series:
    return x.rolling(n).mean()


def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(x: pd.Series, n: int) -> pd.Series:
    """Seed Wilder smoothing with the first complete arithmetic mean."""
    seed = x.iloc[:n].mean()
    return pd.concat([x.iloc[n-1:n]*0 + seed, x.iloc[n:]]).ewm(
        alpha=1/n, adjust=False).mean().reindex(x.index)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df.close.shift()
    ranges = [df.high-df.low, (df.high-prev).abs(), (df.low-prev).abs()]
    return wilder(pd.concat(ranges, axis=1).max(axis=1), n)


def donchian(df: pd.DataFrame, n: int) -> tuple[pd.Series, pd.Series]:
    """Exclude today's candle from both channels."""
    return df.high.shift().rolling(n).max(), df.low.shift().rolling(n).min()


def rsi(x: pd.Series, n: int = 14) -> pd.Series:
    delta = x.diff().iloc[1:]
    up = wilder(delta.clip(lower=0), n)
    down = wilder(-delta.clip(upper=0), n)
    return (100*up/(up+down)).mask(up+down == 0, 50).reindex(x.index)
