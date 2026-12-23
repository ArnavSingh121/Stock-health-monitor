"""Upward / downward trend detection.

Three independent "votes" decide the direction:
  1. Short moving average above / below the long moving average
  2. Slope of a log-price regression over the long window
  3. MACD line (fast EMA minus slow EMA) positive / negative

Votes that are too small to matter (inside a noise band) count as 0, so a flat
market comes out as SIDEWAYS instead of flipping between UP and DOWN.

Note: the MACD *histogram* is deliberately not used here. It measures
acceleration, so it turns positive during the tail of a steady decline and
would contradict the real direction. It is used in the momentum score instead.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app.models import Trend, TrendInfo
from app.services.indicators import macd, sma

MA_GAP_EPS = 0.002       # MA gap must exceed 0.2% of the long MA to count
SLOPE_EPS = 0.0005       # regression slope must exceed 0.05% per bar to count
MACD_EPS = 0.0005        # MACD line must exceed 0.05% of price to count
STRONG_MOVE = 0.10       # a 10% move across the window counts as a "full strength" move
CROSS_LOOKBACK = 5       # bars to look back when searching for a recent MA crossover


def _vote(value: float, eps: float) -> int:
    if value > eps:
        return 1
    if value < -eps:
        return -1
    return 0


def detect_trend(closes: pd.Series, short_window: int, long_window: int) -> TrendInfo:
    short_ma = sma(closes, short_window)
    long_ma = sma(closes, long_window)
    macd_line, _, _ = macd(closes)
    price = float(closes.iloc[-1])

    # Log-price regression over the long window
    y = np.log(closes.iloc[-long_window:].to_numpy(dtype=float))
    x = np.arange(len(y), dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    fitted = slope * x + intercept
    ss_res = float(((y - fitted) ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 1e-12 else 0.0
    slope_pct = math.expm1(slope)
    window_move = math.expm1(slope * (len(y) - 1))

    ma_gap = (short_ma.iloc[-1] - long_ma.iloc[-1]) / long_ma.iloc[-1]
    votes = (
        _vote(float(ma_gap), MA_GAP_EPS)
        + _vote(slope_pct, SLOPE_EPS)
        + _vote(float(macd_line.iloc[-1]) / price, MACD_EPS)
    )
    if votes >= 2:
        direction = Trend.UP
    elif votes <= -2:
        direction = Trend.DOWN
    else:
        direction = Trend.SIDEWAYS

    strength = max(0.0, min(1.0, r_squared * min(1.0, abs(window_move) / STRONG_MOVE)))

    return TrendInfo(
        direction=direction,
        strength=round(strength, 3),
        slope_pct_per_bar=round(slope_pct * 100, 4),
        r_squared=round(max(0.0, r_squared), 3),
        crossover=_recent_crossover(short_ma, long_ma),
    )


def _recent_crossover(short_ma: pd.Series, long_ma: pd.Series) -> str | None:
    gap = (short_ma - long_ma).dropna().tail(CROSS_LOOKBACK + 1)
    if len(gap) < 2:
        return None
    first, last = gap.iloc[0], gap.iloc[-1]
    if first <= 0 < last:
        return "golden_cross"
    if first >= 0 > last:
        return "death_cross"
    return None
