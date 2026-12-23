import numpy as np
import pytest

from app.errors import InsufficientDataError
from app.models import Action, Grade, Trend
from app.services.analysis import analyze_series
from app.services.health import WEIGHTS, score_health
from app.services.indicators import compute_snapshot
from app.services.signals import generate_signal
from app.services.trend import detect_trend
from tests.conftest import make_series

KW = dict(short_window=10, long_window=30)


def analyze(series):
    return analyze_series("TEST", series, **KW)


# ---- trend -----------------------------------------------------------------
def test_detects_uptrend(uptrend):
    t = detect_trend(uptrend, 10, 30)
    assert t.direction is Trend.UP
    assert t.strength > 0.5


def test_detects_downtrend(downtrend):
    t = detect_trend(downtrend, 10, 30)
    assert t.direction is Trend.DOWN
    assert t.strength > 0.5


def test_flat_market_is_sideways(flat):
    assert detect_trend(flat, 10, 30).direction is Trend.SIDEWAYS


def test_golden_cross_detected():
    # Long slump then a sharp rally: short MA crosses above long MA.
    prices = np.concatenate([np.linspace(120, 100, 60), np.linspace(100, 118, 8)])
    t = detect_trend(make_series(prices), 5, 20)
    assert t.crossover == "golden_cross"


def test_death_cross_detected():
    prices = np.concatenate([np.linspace(100, 120, 60), np.linspace(120, 102, 8)])
    t = detect_trend(make_series(prices), 5, 20)
    assert t.crossover == "death_cross"


# ---- health ----------------------------------------------------------------
def test_weights_sum_to_one():
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)


def test_health_bounded_and_ordered(uptrend, downtrend):
    up, down = analyze(uptrend), analyze(downtrend)
    for a in (up, down):
        assert 0 <= a.health.score <= 100
        assert a.health.score == pytest.approx(
            sum(c.contribution for c in a.health.components.values()), abs=0.1
        )
    assert up.health.score > down.health.score


def test_crashing_stock_is_distressed():
    rng = np.random.default_rng(3)
    crash = make_series(100 * np.exp(-0.02 * np.arange(100) + rng.normal(0, 0.02, 100)))
    a = analyze(crash)
    assert a.health.grade in (Grade.DISTRESSED, Grade.WEAK)


# ---- signals ---------------------------------------------------------------
def test_uptrend_never_gets_sell_signal(uptrend):
    a = analyze(uptrend)
    # Steady uptrends run hot on RSI, so a buy or an "overbought: hold" are both
    # reasonable, but never a sell.
    assert a.signal.action in (Action.STRONG_BUY, Action.BUY, Action.HOLD)


def test_downtrend_gets_sell_signal(downtrend):
    assert analyze(downtrend).signal.action in (Action.SELL, Action.STRONG_SELL)


def test_flat_gets_hold(flat):
    assert analyze(flat).signal.action is Action.HOLD


def test_signal_rules_directly(uptrend, downtrend):
    # Healthy uptrend with a cooled-off RSI -> buy
    ind = compute_snapshot(uptrend, **KW, bars_per_year=252).model_copy(update={"rsi": 55.0})
    trend = detect_trend(uptrend, 10, 30)
    health = score_health(trend, ind)
    assert generate_signal(health, trend, ind).action in (Action.BUY, Action.STRONG_BUY)

    # Same stock but overbought -> never a buy
    hot = ind.model_copy(update={"rsi": 82.0})
    assert generate_signal(score_health(trend, hot), trend, hot).action is Action.HOLD

    # Downtrend -> sell side
    d_ind = compute_snapshot(downtrend, **KW, bars_per_year=252)
    d_trend = detect_trend(downtrend, 10, 30)
    sig = generate_signal(score_health(d_trend, d_ind), d_trend, d_ind)
    assert sig.action in (Action.SELL, Action.STRONG_SELL)
    assert 0 <= sig.confidence <= 1
    assert sig.reasons


def test_insufficient_data_raises():
    with pytest.raises(InsufficientDataError):
        analyze(make_series(np.linspace(100, 110, 20)))
