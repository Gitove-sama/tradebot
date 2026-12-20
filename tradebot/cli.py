"""Research and trading commands."""

import argparse
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import ccxt

from .backtest import report
from .config import STRATEGIES, load
from .data import history
from .strategies import strategy


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["backtest", "compare", "scan", "run", "status", "report"]
    )
    parser.add_argument("--strategy", choices=STRATEGIES)
    parser.add_argument(
        "--demo", action="store_true", help="Use synthetic prices offline"
    )
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO,
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler(
                "tradebot.log", maxBytes=1000000, backupCount=3, encoding="utf8"
            ),
        ],
    )
    try:
        cfg = load()
    except Exception:
        parser.error("Check config.yaml and .env")
    if args.command in ("run", "status", "report"):
        from .runner import SafetyError, run, ledger_report

        if args.once and args.command != "run":
            parser.error("--once requires run")
        if args.strategy:
            parser.error("Set the strategy in config.yaml")
        try:
            if args.command == "report":
                ledger_report(cfg, args.demo, args.live)
            else:
                run(
                    cfg,
                    args.command == "status",
                    args.demo,
                    args.live,
                    loop=args.command == "run" and not args.once,
                )
        except KeyboardInterrupt:
            print("Stopped")
        except SafetyError as exc:
            parser.error(str(exc))
        except Exception as exc:
            parser.error(
                f"{type(exc).__name__}: check connectivity, balances and pending orders"
            )
        return
    name = args.strategy or cfg.strategy
    source = "synthetic" if args.demo else cfg.exchange
    print(source, cfg.timeframe, "read-only")
    try:
        data = history(cfg, args.demo)
    except ccxt.BaseError as exc:
        parser.error(
            f"{cfg.exchange} public data unavailable ({type(exc).__name__}). Try --demo"
        )
    if args.command == "scan":
        for coin, df in data.items():
            print(
                coin,
                df.index[-1],
                "entry weight",
                strategy(name).prepare(df).entry.iloc[-1],
            )
        return
    names = list(STRATEGIES) if args.command == "compare" else [name]
    out = (
        Path("reports")
        / f"{source}_{cfg.timeframe}_{args.command if len(names) > 1 else name}"
    )
    table = report(data, names, cfg, out)
    print("Variants tried:", len(names), "Reports:", out)
    print(table.to_string(index=False))
