from __future__ import annotations

import os
from dataclasses import dataclass


def _csv(value: str) -> tuple[str, ...]:
    return tuple(s.strip().upper() for s in value.split(",") if s.strip())


@dataclass(frozen=True)
class Settings:
    # Data source: "simulated" (offline random walk) or "yahoo" (yfinance)
    provider: str = "simulated"
    # Seconds between price polls for each watched symbol
    poll_interval: float = 5.0
    # Bars of history loaded when a symbol is first watched
    history_bars: int = 250
    # Max bars retained per symbol in memory
    max_points: int = 2000
    # Max number of simultaneously watched symbols
    max_watched: int = 25
    # Moving-average windows used for trend detection
    short_window: int = 10
    long_window: int = 30
    # Symbols watched automatically at startup
    default_symbols: tuple[str, ...] = ("AAPL", "MSFT", "TSLA")

    @classmethod
    def from_env(cls) -> "Settings":
        d = cls()
        return cls(
            provider=os.getenv("STOCK_PROVIDER", d.provider).lower(),
            poll_interval=float(os.getenv("POLL_INTERVAL_SECONDS", d.poll_interval)),
            history_bars=int(os.getenv("HISTORY_BARS", d.history_bars)),
            max_points=int(os.getenv("MAX_POINTS", d.max_points)),
            max_watched=int(os.getenv("MAX_WATCHED", d.max_watched)),
            short_window=int(os.getenv("SHORT_WINDOW", d.short_window)),
            long_window=int(os.getenv("LONG_WINDOW", d.long_window)),
            default_symbols=_csv(os.getenv("DEFAULT_SYMBOLS", ",".join(d.default_symbols))),
        )

    @property
    def min_bars(self) -> int:
        # MACD (26 + 9 signal) is the most demanding indicator.
        return max(self.long_window, 35)
