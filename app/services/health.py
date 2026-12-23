"""Stock health score (0-100) built from five weighted components."""
from __future__ import annotations

from app.models import ComponentScore, Grade, HealthInfo, IndicatorSnapshot, Trend, TrendInfo

WEIGHTS: dict[str, float] = {
    "trend": 0.30,          # direction and cleanliness of the trend
    "momentum": 0.20,       # RSI + MACD histogram
    "volatility": 0.20,     # calmer is healthier
    "drawdown": 0.15,       # distance below the recent high
    "price_stretch": 0.15,  # how far price is from its 20-bar mean
}

# (minimum score, grade), checked top to bottom
GRADES = [(70, Grade.HEALTHY), (55, Grade.STABLE), (40, Grade.WEAK), (0, Grade.DISTRESSED)]


def _clip(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def _trend_score(trend: TrendInfo) -> float:
    if trend.direction is Trend.UP:
        return 60 + 40 * trend.strength
    if trend.direction is Trend.DOWN:
        return 40 - 40 * trend.strength
    return 50.0


def _rsi_score(rsi: float) -> float:
    if 45 <= rsi <= 65:
        return 100.0
    if rsi > 65:  # overbought risk
        return _clip(100 - (rsi - 65) * 4, 20)
    return _clip(100 - (45 - rsi) * 3, 20)  # weak momentum / oversold


def _momentum_score(ind: IndicatorSnapshot) -> float:
    if ind.macd_histogram > 0:
        macd_score = 100.0   # momentum accelerating upward
    elif ind.macd_histogram < 0:
        macd_score = 0.0     # momentum fading
    else:
        macd_score = 50.0
    return 0.7 * _rsi_score(ind.rsi) + 0.3 * macd_score


def _volatility_score(vol: float) -> float:
    # <=15% annualized is calm (100); >=60% is wild (0)
    return _clip(100 * (0.60 - vol) / 0.45)


def _drawdown_score(drawdown_pct: float) -> float:
    # 0% below the high is 100; >=30% below is 0
    return _clip(100 * (1 - drawdown_pct / 30.0))


def _stretch_score(z: float) -> float:
    # within 1 std-dev of the mean is fine; 3+ std-devs is extreme
    return 100.0 if abs(z) <= 1 else _clip(100 * (3 - abs(z)) / 2)


def score_health(trend: TrendInfo, ind: IndicatorSnapshot) -> HealthInfo:
    raw = {
        "trend": _trend_score(trend),
        "momentum": _momentum_score(ind),
        "volatility": _volatility_score(ind.volatility_annualized),
        "drawdown": _drawdown_score(ind.drawdown_pct),
        "price_stretch": _stretch_score(ind.bollinger_z),
    }
    components = {
        name: ComponentScore(
            score=round(score, 1),
            weight=WEIGHTS[name],
            contribution=round(score * WEIGHTS[name], 2),
        )
        for name, score in raw.items()
    }
    total = _clip(sum(score * WEIGHTS[name] for name, score in raw.items()))
    grade = next(g for minimum, g in GRADES if total >= minimum)
    return HealthInfo(score=round(total, 1), grade=grade, components=components)
