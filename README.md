# Stock Health Monitor

A FastAPI service that tracks stock prices in real time, detects upward and downward trends, scores each stock's health (0-100), and turns that into a strong buy / buy / hold / sell / strong sell call.

> Educational project. Signals come from simple heuristics and are **not financial advice**.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000/docs for interactive API docs.

By default it uses a **simulated** price feed (offline random walk with trend regimes), so it works with no API keys. For real data:

```bash
STOCK_PROVIDER=yahoo uvicorn app.main:app
```

## How it works

| Stage | File | What it does |
|---|---|---|
| Data | `services/providers.py` | Pluggable price source (simulated or Yahoo Finance) |
| Indicators | `services/indicators.py` | SMA, EMA, RSI, MACD, volatility, drawdown, Bollinger z-score |
| Trend | `services/trend.py` | Up/down/sideways via 3 votes: MA gap, log-price regression slope, MACD line. Also flags golden/death crosses |
| Health | `services/health.py` | Weighted score: trend 30%, momentum 20%, volatility 20%, drawdown 15%, price stretch 15% |
| Signal | `services/signals.py` | Rule table mapping health + trend + RSI to an action, with confidence and reasons |
| Realtime | `services/monitor.py` | Polls prices, re-analyzes every tick, publishes `tick`, `signal_change`, `trend_change` events |

Health grades: `healthy` (70+), `stable` (55+), `weak` (40+), `distressed`.

## API

| Method | Path | Description |
|---|---|---|
| GET | `/stocks` | Summary of all watched stocks (`?action=buy` to filter) |
| POST | `/stocks` | Start watching `{"symbol": "NVDA"}` |
| DELETE | `/stocks/{symbol}` | Stop watching |
| GET | `/stocks/{symbol}/analysis` | Trend, health breakdown, signal, indicators (auto-watches new symbols) |
| GET | `/stocks/{symbol}/signal` | Just the buy/hold/sell call with reasons |
| GET | `/stocks/{symbol}/prices?limit=100` | Recent price history |
| WS | `/ws/stream?symbols=AAPL,MSFT` | Live events: `snapshot`, `tick`, `signal_change`, `trend_change` |

Example:

```bash
curl localhost:8000/stocks/AAPL/signal
```

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `STOCK_PROVIDER` | `simulated` | `simulated` or `yahoo` |
| `POLL_INTERVAL_SECONDS` | `5` | Seconds between price polls |
| `DEFAULT_SYMBOLS` | `AAPL,MSFT,TSLA` | Watched at startup |
| `SHORT_WINDOW` / `LONG_WINDOW` | `10` / `30` | Moving-average windows |
| `MAX_WATCHED` | `25` | Watchlist size cap |

## Tests and Docker

```bash
pytest
docker build -t stock-health-monitor . && docker run -p 8000:8000 stock-health-monitor
```

## Extending

- Add a data source: subclass `DataProvider` in `providers.py`.
- Tune the strategy: edit `WEIGHTS` in `health.py` or the rules in `signals.py`.
- Persist history or add alert webhooks by subscribing to `StockMonitor` events.
