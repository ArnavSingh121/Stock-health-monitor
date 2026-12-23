"""Turns a health assessment into a buy / hold / sell call.

Rules are evaluated top to bottom; the first match wins.

  STRONG_SELL  health <= 25, or (strong downtrend and health <= 40)
  SELL         health <= 40, or (downtrend and health < 55)
  HOLD         RSI >= 75 (overbought: never chase a buy)
  STRONG_BUY   health >= 75, uptrend, RSI < 70
  BUY          health >= 62, uptrend, RSI < 72
  HOLD         everything else
"""
from __future__ import annotations

from app.models import Action, HealthInfo, IndicatorSnapshot, SignalInfo, Trend, TrendInfo

OVERBOUGHT_RSI = 75.0


def generate_signal(
    health: HealthInfo, trend: TrendInfo, ind: IndicatorSnapshot
) -> SignalInfo:
    score = health.score
    down = trend.direction is Trend.DOWN
    up = trend.direction is Trend.UP
    reasons = [
        f"Health score {score:.0f}/100 ({health.grade.value})",
        f"Trend is {trend.direction.value} (strength {trend.strength:.2f})",
    ]

    if score <= 25 or (down and trend.strength >= 0.6 and score <= 40):
        action = Action.STRONG_SELL
        reasons.append("Very poor health combined with a downtrend")
    elif score <= 40 or (down and score < 55):
        action = Action.SELL
        reasons.append("Weak health and/or a confirmed downtrend")
    elif ind.rsi >= OVERBOUGHT_RSI:
        action = Action.HOLD
        reasons.append(f"RSI {ind.rsi:.0f} is overbought; avoid chasing the price")
    elif score >= 75 and up and ind.rsi < 70:
        action = Action.STRONG_BUY
        reasons.append("Excellent health in a clean uptrend with room to run")
    elif score >= 62 and up and ind.rsi < 72:
        action = Action.BUY
        reasons.append("Solid health in an uptrend")
    else:
        action = Action.HOLD
        reasons.append("No strong edge in either direction")

    if trend.crossover == "golden_cross":
        reasons.append("Short MA recently crossed above long MA (golden cross)")
    elif trend.crossover == "death_cross":
        reasons.append("Short MA recently crossed below long MA (death cross)")
    if ind.drawdown_pct >= 15:
        reasons.append(f"Trading {ind.drawdown_pct:.0f}% below its recent high")
    if ind.volatility_annualized >= 0.45:
        reasons.append(f"High volatility ({ind.volatility_annualized:.0%} annualized)")

    return SignalInfo(action=action, confidence=_confidence(action, score, trend), reasons=reasons)


def _confidence(action: Action, score: float, trend: TrendInfo) -> float:
    if action is Action.HOLD:
        # most confident when the score sits mid-range
        conf = 0.5 + 0.5 * (1 - min(1.0, abs(score - 55) / 25))
    else:
        margin = min(1.0, abs(score - 50) / 50)
        conf = 0.6 * margin + 0.4 * trend.strength
    return round(max(0.0, min(1.0, conf)), 2)
