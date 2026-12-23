import numpy as np

from app.services.indicators import (
    annualized_volatility,
    current_drawdown,
    ema,
    macd,
    rsi,
    sma,
    zscore,
)
from tests.conftest import make_series


def test_sma_matches_manual_average():
    s = make_series([1, 2, 3, 4, 5])
    assert sma(s, 3).iloc[-1] == 4.0
    assert np.isnan(sma(s, 3).iloc[1])


def test_ema_reacts_faster_than_sma():
    s = make_series([10] * 20 + [20] * 5)
    assert ema(s, 5).iloc[-1] > sma(s, 5).iloc[-5]


def test_rsi_extremes():
    assert rsi(make_series(np.arange(1, 60))).iloc[-1] == 100.0
    assert rsi(make_series(np.arange(60, 1, -1))).iloc[-1] < 1.0
    assert rsi(make_series(np.full(60, 50.0))).iloc[-1] == 50.0


def test_rsi_bounded(uptrend):
    out = rsi(uptrend).dropna()
    assert ((out >= 0) & (out <= 100)).all()


def test_macd_positive_in_uptrend(uptrend):
    line, signal, hist = macd(uptrend)
    assert line.iloc[-1] > 0
    assert np.isclose(hist.iloc[-1], line.iloc[-1] - signal.iloc[-1])


def test_volatility_zero_for_constant_prices(flat):
    assert annualized_volatility(flat) == 0.0


def test_volatility_scales_with_noise():
    rng = np.random.default_rng(0)
    calm = make_series(100 * np.exp(np.cumsum(rng.normal(0, 0.005, 100))))
    wild = make_series(100 * np.exp(np.cumsum(rng.normal(0, 0.03, 100))))
    assert annualized_volatility(wild) > annualized_volatility(calm)


def test_drawdown():
    s = make_series([100, 120, 90])
    assert np.isclose(current_drawdown(s), 0.25)
    assert current_drawdown(make_series([1, 2, 3])) == 0.0


def test_zscore_of_spike_is_large():
    s = make_series([100.0] * 19 + [100.5] + [110.0])
    assert zscore(s).iloc[-1] > 2
