from .base import Strategy
from .donchian_trend import Donchian
from .ma_cross import Cross


def strategy(name: str) -> Strategy:
    return {"donchian_trend": Donchian(), "ensemble": Donchian(True),
            "ma_cross": Cross()}[name]
