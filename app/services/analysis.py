"""Full analysis pipeline: closes -> indicators -> trend -> health -> signal."""
from __future__ import annotations

import pandas as pd

from app.errors import InsufficientDataError
from app.models import StockAnalysis
from app.services.health import score_health
from app.services.indicators import compute_snapshot
from app.services.signals import generate_signal
from app.services.trend import detect_trend


def analyze_series(
    symbol: str,
    closes: pd.Series,
    *,
    short_window: int,
    long_window: int,
    bars_per_year: int = 252,
) -> StockAnalysis:
    needed = max(long_window, 35)
    if len(closes) < needed:
        raise InsufficientDataError(len(closes), needed)

    indicators = compute_snapshot(
        closes,
        short_window=short_window,
        long_window=long_window,
        bars_per_year=bars_per_year,
    )
    trend = detect_trend(closes, short_window, long_window)
    health = score_health(trend, indicators)
    signal = generate_signal(health, trend, indicators)

    return StockAnalysis(
        symbol=symbol,
        as_of=closes.index[-1].to_pydatetime(),
        price=round(float(closes.iloc[-1]), 4),
        bars=len(closes),
        trend=trend,
        health=health,
        signal=signal,
        indicators=indicators,
    )
