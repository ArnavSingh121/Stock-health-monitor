"""Technical indicators implemented on pandas Series of closing prices."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app.models import IndicatorSnapshot


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window=window, min_periods=window).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's Relative Strength Index (0-100)."""
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss
    out = 100 - 100 / (1 + rs)  # avg_loss == 0 -> rs = inf -> 100
    flat = (avg_gain == 0) & (avg_loss == 0)
    return out.where(~flat, 50.0)


def macd(
    series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Returns (macd_line, signal_line, histogram)."""
    macd_line = ema(series, fast) - ema(series, slow)
    signal_line = ema(macd_line, signal)
    return macd_line, signal_line, macd_line - signal_line


def zscore(series: pd.Series, window: int = 20) -> pd.Series:
    """Distance of price from its rolling mean in standard deviations (Bollinger position)."""
    mean = series.rolling(window, min_periods=window).mean()
    std = series.rolling(window, min_periods=window).std(ddof=0)
    return (series - mean) / std.replace(0, np.nan)


def annualized_volatility(series: pd.Series, window: int = 30, bars_per_year: int = 252) -> float:
    log_returns = np.log(series / series.shift(1)).dropna().tail(window)
    if len(log_returns) < 2:
        return 0.0
    return float(log_returns.std(ddof=1) * math.sqrt(bars_per_year))


def current_drawdown(series: pd.Series, window: int = 252) -> float:
    """Fractional drop of the last price from the highest price in the window (>= 0)."""
    recent = series.tail(window)
    peak = recent.max()
    return float(max(0.0, 1.0 - recent.iloc[-1] / peak)) if peak > 0 else 0.0


def _last(series: pd.Series, default: float = 0.0) -> float:
    value = series.iloc[-1]
    return default if pd.isna(value) else float(value)


def compute_snapshot(
    closes: pd.Series, *, short_window: int, long_window: int, bars_per_year: int
) -> IndicatorSnapshot:
    macd_line, signal_line, hist = macd(closes)
    return IndicatorSnapshot(
        sma_short=round(_last(sma(closes, short_window), closes.iloc[-1]), 4),
        sma_long=round(_last(sma(closes, long_window), closes.iloc[-1]), 4),
        rsi=round(_last(rsi(closes), 50.0), 2),
        macd=round(_last(macd_line), 4),
        macd_signal=round(_last(signal_line), 4),
        macd_histogram=round(_last(hist), 4),
        volatility_annualized=round(
            annualized_volatility(closes, bars_per_year=bars_per_year), 4
        ),
        drawdown_pct=round(current_drawdown(closes) * 100, 2),
        bollinger_z=round(_last(zscore(closes), 0.0), 3),
    )
