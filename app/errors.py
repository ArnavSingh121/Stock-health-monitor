class MonitorError(Exception):
    """Base class for domain errors."""


class InvalidSymbolError(MonitorError):
    def __init__(self, symbol: str):
        super().__init__(f"Invalid ticker symbol: {symbol!r}")
        self.symbol = symbol


class SymbolNotFoundError(MonitorError):
    def __init__(self, symbol: str):
        super().__init__(f"No price data found for {symbol!r}")
        self.symbol = symbol


class WatchlistFullError(MonitorError):
    def __init__(self, limit: int):
        super().__init__(f"Watchlist is full (max {limit} symbols)")
        self.limit = limit


class InsufficientDataError(MonitorError):
    def __init__(self, have: int, need: int):
        super().__init__(f"Not enough price history yet: have {have} bars, need {need}")
        self.have = have
        self.need = need
