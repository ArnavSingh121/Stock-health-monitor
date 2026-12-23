from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request, WebSocket, status
from fastapi.responses import JSONResponse

from app import __version__
from app.config import Settings
from app.errors import (
    InsufficientDataError,
    InvalidSymbolError,
    SymbolNotFoundError,
    WatchlistFullError,
)
from app.models import DISCLAIMER, Action, StockAnalysis, StockSummary, WatchRequest
from app.services.monitor import StockMonitor
from app.services.providers import DataProvider, build_provider
from app.symbols import normalize_symbol

logger = logging.getLogger("stock_health_monitor")


def create_app(settings: Settings | None = None, provider: DataProvider | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        monitor = StockMonitor(provider or build_provider(settings), settings)
        app.state.monitor = monitor
        for symbol in settings.default_symbols:
            try:
                await monitor.watch(symbol)
            except Exception as exc:
                logger.warning("Could not watch %s at startup: %s", symbol, exc)
        yield
        await monitor.shutdown()

    app = FastAPI(
        title="Stock Health Monitor",
        version=__version__,
        description="Real-time trend detection, health scoring and buy/hold/sell signals.\n\n"
        + DISCLAIMER,
        lifespan=lifespan,
    )

    def monitor_of(request: Request) -> StockMonitor:
        return request.app.state.monitor

    # ---- error mapping ---------------------------------------------------
    def _err(code: int, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=code, content={"detail": str(exc)})

    @app.exception_handler(InvalidSymbolError)
    async def _invalid(_: Request, exc: InvalidSymbolError):
        return _err(status.HTTP_422_UNPROCESSABLE_ENTITY, exc)

    @app.exception_handler(SymbolNotFoundError)
    async def _not_found(_: Request, exc: SymbolNotFoundError):
        return _err(status.HTTP_404_NOT_FOUND, exc)

    @app.exception_handler(WatchlistFullError)
    async def _full(_: Request, exc: WatchlistFullError):
        return _err(status.HTTP_409_CONFLICT, exc)

    @app.exception_handler(InsufficientDataError)
    async def _warming_up(_: Request, exc: InsufficientDataError):
        return _err(status.HTTP_409_CONFLICT, exc)

    # ---- REST ------------------------------------------------------------
    @app.get("/", tags=["meta"])
    async def root(request: Request):
        m = monitor_of(request)
        return {
            "service": "stock-health-monitor",
            "version": __version__,
            "provider": m.provider.name,
            "watching": m.watched(),
            "docs": "/docs",
            "disclaimer": DISCLAIMER,
        }

    @app.get("/healthz", tags=["meta"])
    async def healthz():
        return {"status": "ok"}

    @app.get("/stocks", response_model=list[StockSummary], tags=["stocks"])
    async def list_stocks(request: Request, action: Action | None = None):
        """Summary of every watched stock, optionally filtered by signal."""
        rows = monitor_of(request).snapshot()
        return [r for r in rows if action is None or r.action == action]

    @app.post("/stocks", status_code=201, tags=["stocks"])
    async def watch_stock(body: WatchRequest, request: Request):
        """Start monitoring a ticker."""
        symbol = normalize_symbol(body.symbol)
        created = await monitor_of(request).watch(symbol)
        return {"symbol": symbol, "created": created}

    @app.delete("/stocks/{symbol}", tags=["stocks"])
    async def unwatch_stock(symbol: str, request: Request):
        removed = await monitor_of(request).unwatch(symbol)
        if not removed:
            raise SymbolNotFoundError(symbol)
        return {"symbol": normalize_symbol(symbol), "removed": True}

    @app.get("/stocks/{symbol}/analysis", response_model=StockAnalysis, tags=["stocks"])
    async def analysis(symbol: str, request: Request):
        """Trend + health score + signal + raw indicators. Auto-watches unknown symbols."""
        m = monitor_of(request)
        symbol = normalize_symbol(symbol)
        await m.watch(symbol)
        return m.analyze(symbol)

    @app.get("/stocks/{symbol}/signal", tags=["stocks"])
    async def signal(symbol: str, request: Request):
        m = monitor_of(request)
        symbol = normalize_symbol(symbol)
        await m.watch(symbol)
        a = m.analyze(symbol)
        return {"symbol": symbol, "price": a.price, "as_of": a.as_of, **a.signal.model_dump(),
                "disclaimer": DISCLAIMER}

    @app.get("/stocks/{symbol}/prices", tags=["stocks"])
    async def prices(symbol: str, request: Request, limit: int = Query(100, ge=1, le=2000)):
        symbol = normalize_symbol(symbol)
        return {"symbol": symbol, "prices": monitor_of(request).prices(symbol, limit)}

    # ---- WebSocket -------------------------------------------------------
    @app.websocket("/ws/stream")
    async def stream(ws: WebSocket, symbols: str | None = None):
        """Live feed. Optional ?symbols=AAPL,MSFT filter.

        Messages: snapshot (on connect), tick, signal_change, trend_change.
        """
        await ws.accept()
        monitor: StockMonitor = ws.app.state.monitor
        wanted = {s.strip().upper() for s in symbols.split(",") if s.strip()} if symbols else None
        queue = monitor.subscribe()

        async def drain_client():  # detects disconnects while we wait on the queue
            try:
                while True:
                    await ws.receive_text()
            except Exception:
                pass

        receiver = asyncio.create_task(drain_client())
        try:
            snap = [s for s in monitor.snapshot() if wanted is None or s.symbol in wanted]
            await ws.send_json({"type": "snapshot",
                                "data": [s.model_dump(mode="json") for s in snap]})
            while True:
                getter = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait({getter, receiver},
                                             return_when=asyncio.FIRST_COMPLETED)
                if receiver in done:
                    getter.cancel()
                    break
                event = getter.result()
                if wanted is None or event["symbol"] in wanted:
                    await ws.send_json(event)
        except Exception:
            pass
        finally:
            receiver.cancel()
            monitor.unsubscribe(queue)

    return app


app = create_app()
