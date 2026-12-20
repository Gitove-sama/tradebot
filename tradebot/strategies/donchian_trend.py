"""Breakout votes scale entry size. Exits close the entire position."""
import pandas as pd
from ..indicators import atr, donchian, sma


class Donchian:
    def __init__(self, ensemble: bool = False):
        self.windows = (20, 50, 100) if ensemble else (20,)

    def prepare(self, df: pd.DataFrame) -> pd.DataFrame:
        trend = df.close > sma(df.close, 200)
        votes = [(df.close > donchian(df, n)[0]) & trend for n in self.windows]
        return df.assign(entry=sum(votes)/len(votes), distance=3*atr(df),
                         floor_price=donchian(df, 10)[1])

    def exit(self, row: pd.Series, peak: float) -> bool:
        return row.close < row.floor_price or row.close <= peak-row.distance
