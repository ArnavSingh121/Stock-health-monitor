"""Real-time monitor: polls prices, keeps rolling history, re-analyzes on every
tick and broadcasts events (tick / signal_change / trend_change) to subscribers."""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime

import pandas as pd

from app.config import Settings
from app.errors import InsufficientDataError, SymbolNotFoundError, WatchlistFullError
from app.models import StockAnalysis, StockSummary
from app.services.analysis import analyze_series
from app.services.providers import DataProvider
from app.symbols import normalize_symbol

logger = logging.getLogger(__name__)


class StockMonitor:
    def __init__(self, provider: DataProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self._series: dict[str, deque[tuple[datetime, float]]] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._last_state: dict[str, tuple[str, str]] = {}  # symbol -> (action, trend)
        self._subscribers: set[asyncio.Queue] = set()
        self._lock = asyncio.Lock()

    # ---- watchlist -------------------------------------------------------
    def watched(self) -> list[str]:
        return sorted(self._series)

    async def watch(self, raw_symbol: str) -> bool:
        """Start tracking a symbol. Returns True if it was newly added."""
        symbol = normalize_symbol(raw_symbol)
        async with self._lock:
            if symbol in self._series:
                return False
            if len(self._series) >= self.settings.max_watched:
                raise WatchlistFullError(self.settings.max_watched)
            ticks = await self.provider.get_history(symbol, self.settings.history_bars)
            if not ticks:
                raise SymbolNotFoundError(symbol)
            self._series[symbol] = deque(
                ((t.timestamp, t.price) for t in ticks), maxlen=self.settings.max_points
            )
            try:
                a = self.analyze(symbol)
                self._last_state[symbol] = (a.signal.action.value, a.trend.direction.value)
            except InsufficientDataError:
                pass
            self._tasks[symbol] = asyncio.create_task(self._poll(symbol), name=f"poll-{symbol}")
            return True

    async def unwatch(self, raw_symbol: str) -> bool:
        symbol = normalize_symbol(raw_symbol)
        async with self._lock:
            task = self._tasks.pop(symbol, None)
            if task:
                task.cancel()
            self._last_state.pop(symbol, None)
            return self._series.pop(symbol, None) is not None

    async def shutdown(self) -> None:
        for task in self._tasks.values():
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._tasks.clear()

    # ---- queries ---------------------------------------------------------
    def closes(self, symbol: str) -> pd.Series:
        data = self._series.get(symbol)
        if not data:
            raise SymbolNotFoundError(symbol)
        return pd.Series(
            [price for _, price in data],
            index=pd.DatetimeIndex([ts for ts, _ in data]),
            dtype=float,
        )

    def analyze(self, symbol: str) -> StockAnalysis:
        return analyze_series(
            symbol,
            self.closes(symbol),
            short_window=self.settings.short_window,
            long_window=self.settings.long_window,
            bars_per_year=self.provider.bars_per_year,
        )

    def prices(self, symbol: str, limit: int = 100) -> list[dict]:
        data = self._series.get(symbol)
        if data is None:
            raise SymbolNotFoundError(symbol)
        return [{"timestamp": ts, "price": price} for ts, price in list(data)[-limit:]]

    def summary(self, symbol: str) -> StockSummary:
        a = self.analyze(symbol)
        return StockSummary(
            symbol=symbol,
            as_of=a.as_of,
            price=a.price,
            trend=a.trend.direction,
            health_score=a.health.score,
            grade=a.health.grade,
            action=a.signal.action,
        )

    def snapshot(self) -> list[StockSummary]:
        out = []
        for symbol in self.watched():
            try:
                out.append(self.summary(symbol))
            except InsufficientDataError:
                continue
        return out

    # ---- pub/sub ---------------------------------------------------------
    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    def _publish(self, event: dict) -> None:
        for queue in self._subscribers:
            if queue.full():  # slow consumer: drop the oldest event
                queue.get_nowait()
            queue.put_nowait(event)

    # ---- polling loop ----------------------------------------------------
    def _ingest(self, symbol: str, ts: datetime, price: float) -> None:
        data = self._series[symbol]
        if not self.provider.append_ticks and data and data[-1][0].date() == ts.date():
            data[-1] = (data[-1][0], price)  # update today's bar in place
        else:
            data.append((ts, price))

    async def _poll(self, symbol: str) -> None:
        while True:
            await asyncio.sleep(self.settings.poll_interval)
            try:
                tick = await self.provider.get_latest(symbol)
                self._ingest(symbol, tick.timestamp, tick.price)
                analysis = self.analyze(symbol)
            except asyncio.CancelledError:
                raise
            except InsufficientDataError:
                continue
            except Exception:
                logger.exception("Polling failed for %s; will retry", symbol)
                continue
            self._emit_events(symbol, analysis)

    def _emit_events(self, symbol: str, a: StockAnalysis) -> None:
        action, trend = a.signal.action.value, a.trend.direction.value
        base = {"symbol": symbol, "price": a.price, "timestamp": a.as_of.isoformat()}

        self._publish({
            "type": "tick", **base,
            "trend": trend, "health_score": a.health.score, "action": action,
        })

        prev = self._last_state.get(symbol)
        if prev and prev[0] != action:
            self._publish({
                "type": "signal_change", **base,
                "from": prev[0], "to": action,
                "health_score": a.health.score, "reasons": a.signal.reasons,
            })
        if prev and prev[1] != trend:
            self._publish({
                "type": "trend_change", **base,
                "from": prev[1], "to": trend, "strength": a.trend.strength,
            })
        self._last_state[symbol] = (action, trend)
