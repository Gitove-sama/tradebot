"""Strategies prepare causal columns and evaluate one closed candle."""
from typing import Protocol
import pandas as pd


class Strategy(Protocol):
    def prepare(self, df: pd.DataFrame) -> pd.DataFrame: ...
    def exit(self, row: pd.Series, peak: float) -> bool: ...
