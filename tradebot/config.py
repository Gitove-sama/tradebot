"""Local settings. Credentials stay in the process environment."""
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

COINS = "BTC ETH BNB SOL XRP DOGE ADA TRX".split()
STRATEGIES = ("donchian_trend", "ensemble", "ma_cross")


@dataclass(frozen=True)
class Config:
    mode: str = "paper"
    exchange: str = "gate"
    timeframe: str = "1d"
    strategy: str = STRATEGIES[0]
    balance: float = 10000
    fee: float = .001
    slippage: float = .0005
    risk: float = .01
    position_cap: float = .25
    max_positions: int = 4
    exposure: float = .8
    drawdown: float = .15

    def __post_init__(self) -> None:
        if self.mode not in ("paper", "testnet", "live") or self.exchange not in ("gate", "binance"):
            raise ValueError("Invalid mode or exchange")
        if self.strategy not in STRATEGIES or not re.fullmatch(r"[1-9]\d*[mhd]", self.timeframe):
            raise ValueError("Invalid strategy or timeframe")
        if type(self.max_positions) is not int or self.max_positions < 1:
            raise ValueError("Invalid position count")
        for key in ("balance", "fee", "slippage", "risk", "position_cap", "exposure", "drawdown"):
            value = getattr(self, key)
            if type(value) not in (float, int) or not 0 <= value < float("inf"):
                raise ValueError(key)
            if key in ("fee", "slippage"):
                if value >= 1:
                    raise ValueError(key)
            elif not value or (key != "balance" and value > 1):
                raise ValueError(key)


def load() -> Config:
    """Load files from the repository root."""
    try:
        if subprocess.run(["git", "ls-files", "--error-unmatch", ".env"],
                          capture_output=True).returncode == 0:
            logging.warning("WARNING: Git tracks .env! Remove it and rotate exposed keys.")
    except FileNotFoundError:
        logging.warning("Git unavailable for .env check")
    load_dotenv(".env")
    return Config(**yaml.safe_load(Path("config.yaml").read_text(encoding="utf8")))
