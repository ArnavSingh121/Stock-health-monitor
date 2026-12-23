"""Price data providers.

A provider supplies initial history and the latest price. Two are included:
  * SimulatedProvider - offline random walk with drifting regimes (default; great for demos/tests)
  * YahooProvider     - real data through yfinance (set STOCK_PROVIDER=yahoo)

To add another source (Alpha Vantage, Polygon, Finnhub, ...), subclass DataProvider.
"""
from __future__ import annotations

import asyncio
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np

from app.config import Settings
from app.errors import SymbolNotFoundError
from app.models import PriceTick


class DataProvider(ABC):
    name: str = "base"
    bars_per_year: int = 252
    # True: every tick becomes a new bar. False: ticks update the current day's bar.
    append_ticks: bool = True

    @abstractmethod
    async def get_history(self, symbol: str, bars: int) -> list[PriceTick]:
        """Return up to `bars` historical closes, oldest first."""

    @abstractmethod
    async def get_latest(self, symbol: str) -> PriceTick:
        """Return the most recent price."""


@dataclass
class _SimState:
    rng: np.random.Generator
    price: float
    drift: float
    vol: float


class SimulatedProvider(DataProvider):
    """Geometric random walk. Each symbol gets a stable personality (start price,
    volatility) from its name, and its drift re-rolls occasionally so trends
    form, fade and reverse. Every tick is treated as one bar."""

    name = "simulated"
    append_ticks = True

    def __init__(self, seed: int | None = None):
        self._seed = seed
        self._state: dict[str, _SimState] = {}

    def _get_state(self, symbol: str) -> _SimState:
        if symbol not in self._state:
            h = int(hashlib.sha256(symbol.encode()).hexdigest(), 16)
            seed = (h if self._seed is None else h ^ self._seed) % (2**32)
            self._state[symbol] = _SimState(
                rng=np.random.default_rng(seed),
                price=20 + (h % 48_000) / 100,                 # $20 - $500
                drift=(((h >> 8) % 1000) / 1000 - 0.5) * 0.004,  # +/-0.2% per bar
                vol=0.008 + (((h >> 20) % 1000) / 1000) * 0.02,  # 0.8% - 2.8% per bar
            )
        return self._state[symbol]

    @staticmethod
    def _step(state: _SimState) -> float:
        if state.rng.random() < 0.02:  # regime change
            state.drift = float(state.rng.uniform(-0.003, 0.003))
        state.price *= float(np.exp(state.drift + state.vol * state.rng.standard_normal()))
        return state.price

    async def get_history(self, symbol: str, bars: int) -> list[PriceTick]:
        state = self._get_state(symbol)
        now = datetime.now(timezone.utc)
        return [
            PriceTick(
                symbol=symbol,
                price=round(self._step(state), 2),
                timestamp=now - timedelta(days=bars - 1 - i),
            )
            for i in range(bars)
        ]

    async def get_latest(self, symbol: str) -> PriceTick:
        state = self._get_state(symbol)
        return PriceTick(
            symbol=symbol,
            price=round(self._step(state), 2),
            timestamp=datetime.now(timezone.utc),
        )


class YahooProvider(DataProvider):
    """Real market data via yfinance. Daily bars; live price updates the current day's bar."""

    name = "yahoo"
    append_ticks = False

    def __init__(self) -> None:
        try:
            import yfinance  # noqa: F401
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("yfinance is required for STOCK_PROVIDER=yahoo") from exc

    async def get_history(self, symbol: str, bars: int) -> list[PriceTick]:
        import yfinance as yf

        def fetch():
            return yf.Ticker(symbol).history(period="2y", interval="1d", auto_adjust=True)

        df = await asyncio.to_thread(fetch)
        if df is None or df.empty:
            raise SymbolNotFoundError(symbol)
        closes = df["Close"].dropna().tail(bars)
        return [
            PriceTick(
                symbol=symbol,
                price=float(price),
                timestamp=ts.to_pydatetime().astimezone(timezone.utc),
            )
            for ts, price in closes.items()
        ]

    async def get_latest(self, symbol: str) -> PriceTick:
        import yfinance as yf

        def fetch() -> float:
            return float(yf.Ticker(symbol).fast_info["last_price"])

        try:
            price = await asyncio.to_thread(fetch)
        except Exception as exc:
            raise SymbolNotFoundError(symbol) from exc
        return PriceTick(symbol=symbol, price=price, timestamp=datetime.now(timezone.utc))


def build_provider(settings: Settings) -> DataProvider:
    if settings.provider == "yahoo":
        return YahooProvider()
    if settings.provider == "simulated":
        return SimulatedProvider()
    raise ValueError(f"Unknown STOCK_PROVIDER {settings.provider!r} (use 'simulated' or 'yahoo')")
