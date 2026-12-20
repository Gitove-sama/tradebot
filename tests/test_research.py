"""Offline checks for the research workflow."""
from unittest.mock import Mock

import pandas as pd
import pytest

from tradebot.backtest import report, simulate
from tradebot.config import Config, STRATEGIES
from tradebot.data import download, synthetic
from tradebot.indicators import sma, ema, rsi, atr, donchian
from tradebot.strategies import strategy


def dates(n):
    return pd.date_range("2020-01-01", periods=n, tz="UTC")


def test_defaults():
    assert Config().mode == "paper"
    assert Config().timeframe == "1d"
    with pytest.raises(ValueError):
        Config(fee=-1)


def test_indicators():
    x = pd.Series([1., 2., 3., 2.])
    assert sma(x, 2).iloc[-1] == 2.5
    assert ema(x, 3).iloc[2] == 2.25
    assert rsi(x, 2).iloc[-1] == 50
    df = pd.DataFrame(dict(high=[3,6,4], low=[1,5,2], close=[2,5,3]))
    assert atr(df, 2).iloc[1] == 3
    assert [s.iloc[-1] for s in donchian(df, 2)] == [6,1]


@pytest.mark.parametrize("name", STRATEGIES)
def test_causality(name):
    df = synthetic(dates(500))
    model = strategy(name)
    before = model.prepare(df.iloc[:350])
    df.iloc[350:] *= 100
    pd.testing.assert_frame_equal(before, model.prepare(df).iloc[:350])


def test_breakout_and_votes():
    df = synthetic(dates(220))
    df.loc[:, ["open","high","low","close"]] = 100.
    df.iloc[-30,1] = 120
    df.iloc[-1, [1,3]] = 110
    assert strategy("donchian_trend").prepare(df).entry.iloc[-1] == 1
    assert strategy("ensemble").prepare(df).entry.iloc[-1] == pytest.approx(1/3)


def test_trailing_stop_keeps_entry_peak():
    df = pd.DataFrame(dict(open=[100.]*35, close=[100.,110.]+[105.]*32+[104.],
                           entry=[1]+[0]*34, distance=[6.]*35, floor_price=[80.]*35),
                      index=dates(35))
    df.iloc[-2,1] = 104
    _, pnl, _ = simulate({"BTC":df}, strategy("donchian_trend"), Config())
    assert len(pnl) == 1


def test_next_open_costs():
    df = pd.DataFrame(dict(open=[5.,100.,120.], close=[5.,110.,150.],
                           entry=[1,0,0], leave=[False,True,False], distance=[1.]*3),
                      index=dates(3))
    _, pnl, invested = simulate({"BTC":df}, strategy("ma_cross"), Config())
    assert pnl == pytest.approx([2500/100.05*120*.9995*.999-2500*1.001])
    assert invested == .5


def test_pages_cache_and_unfinished(tmp_path):
    api = Mock()
    day = 86400000
    rows = [[day*i,1,2,1,2,5] for i in range(4)]
    api.fetch_ohlcv.side_effect = [rows[:2], rows[2:]]
    args = api, "BTC/USDT", "1d", 0, 3*day+100, tmp_path/"bars.csv"
    assert len(download(*args)) == 3
    assert len(download(*args)) == 3
    assert api.fetch_ohlcv.call_count == 2


def test_reports(tmp_path):
    table = report({"BTC": synthetic(dates(900))}, ["ma_cross"], Config(), tmp_path)
    assert len(table) == 4
    curves = pd.read_csv(tmp_path/"equity.csv")
    assert curves.groupby("period").utc.nunique().to_dict() == {"TRAIN":335, "TEST":365}
    assert (tmp_path/"equity.png").read_bytes().startswith(b"\x89PNG")
