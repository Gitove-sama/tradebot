"""Trade changes in moving average ordering."""
import pandas as pd
from ..indicators import atr, sma


class Cross:
    def prepare(self, df: pd.DataFrame) -> pd.DataFrame:
        spread = sma(df.close, 10)-sma(df.close, 50)
        return df.assign(entry=(spread > 0) & (spread.shift() <= 0),
                         leave=(spread < 0) & (spread.shift() >= 0), distance=3*atr(df))

    def exit(self, row: pd.Series, peak: float) -> bool:
        return bool(row.leave)
