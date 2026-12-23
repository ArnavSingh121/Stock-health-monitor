import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.providers import SimulatedProvider


@pytest.fixture
def client():
    settings = Settings(provider="simulated", poll_interval=0.05, default_symbols=("AAPL",))
    app = create_app(settings, provider=SimulatedProvider(seed=7))
    with TestClient(app) as c:
        yield c


def test_root_and_health(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    body = client.get("/").json()
    assert body["watching"] == ["AAPL"]
    assert body["provider"] == "simulated"


def test_analysis_shape(client):
    r = client.get("/stocks/aapl/analysis")
    assert r.status_code == 200
    body = r.json()
    assert body["symbol"] == "AAPL"
    assert body["trend"]["direction"] in ("up", "down", "sideways")
    assert 0 <= body["health"]["score"] <= 100
    assert body["signal"]["action"] in ("strong_buy", "buy", "hold", "sell", "strong_sell")
    assert set(body["health"]["components"]) == {
        "trend", "momentum", "volatility", "drawdown", "price_stretch"
    }
    assert "not financial advice" in body["disclaimer"]


def test_auto_watch_and_list(client):
    assert client.get("/stocks/MSFT/signal").status_code == 200
    symbols = {row["symbol"] for row in client.get("/stocks").json()}
    assert symbols == {"AAPL", "MSFT"}


def test_watch_and_unwatch(client):
    r = client.post("/stocks", json={"symbol": "nvda"})
    assert r.status_code == 201 and r.json() == {"symbol": "NVDA", "created": True}
    assert client.post("/stocks", json={"symbol": "NVDA"}).json()["created"] is False
    assert client.delete("/stocks/NVDA").status_code == 200
    assert client.delete("/stocks/NVDA").status_code == 404


def test_invalid_symbol(client):
    assert client.get("/stocks/not%20valid!!/analysis").status_code == 422


def test_prices_limit(client):
    rows = client.get("/stocks/AAPL/prices?limit=10").json()["prices"]
    assert len(rows) == 10


def test_prices_update_in_real_time(client):
    import time

    before = len(client.get("/stocks/AAPL/prices?limit=2000").json()["prices"])
    time.sleep(0.4)
    after = len(client.get("/stocks/AAPL/prices?limit=2000").json()["prices"])
    assert after > before


def test_watchlist_limit():
    settings = Settings(poll_interval=60, default_symbols=(), max_watched=1)
    with TestClient(create_app(settings, SimulatedProvider(seed=1))) as c:
        assert c.post("/stocks", json={"symbol": "A"}).status_code == 201
        assert c.post("/stocks", json={"symbol": "B"}).status_code == 409


def test_websocket_stream(client):
    with client.websocket_connect("/ws/stream?symbols=AAPL") as ws:
        first = ws.receive_json()
        assert first["type"] == "snapshot"
        assert first["data"][0]["symbol"] == "AAPL"
        tick = ws.receive_json()
        while tick["type"] != "tick":
            tick = ws.receive_json()
        assert tick["symbol"] == "AAPL"
        assert tick["action"] in ("strong_buy", "buy", "hold", "sell", "strong_sell")
