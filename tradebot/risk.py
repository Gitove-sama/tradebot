"""Long-only portfolio limits."""

from .config import Config


def budget(
    cfg: Config,
    equity: float,
    cash: float,
    exposure: float,
    count: int,
    price: float,
    distance: float,
    weight: float = 1,
) -> float:
    """Quote budget before fees, with room for the estimated commission."""
    if count >= cfg.max_positions or not distance > 0 or not 0 < weight <= 1:
        return 0
    target = (
        min(equity * cfg.risk * price / distance, equity * cfg.position_cap) * weight
    )
    return max(0, min(target, cash / (1 + cfg.fee), equity * cfg.exposure - exposure))


def breached(cfg: Config, equity: float, peak: float) -> bool:
    return equity < peak * (1 - cfg.drawdown)
