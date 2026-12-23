import re

from app.errors import InvalidSymbolError

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-=^]{0,11}$")


def normalize_symbol(raw: str) -> str:
    """Upper-case and validate a ticker symbol (e.g. 'aapl' -> 'AAPL', 'BRK-B')."""
    symbol = (raw or "").strip().upper()
    if not _SYMBOL_RE.match(symbol):
        raise InvalidSymbolError(raw)
    return symbol
