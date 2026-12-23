import numpy as np
import pandas as pd
import pytest


def make_series(values) -> pd.Series:
    values = np.asarray(values, dtype=float)
    index = pd.date_range("2026-01-01", periods=len(values), freq="D", tz="UTC")
    return pd.Series(values, index=index)


@pytest.fixture
def uptrend() -> pd.Series:
    rng = np.random.default_rng(1)
    return make_series(100 * np.exp(0.006 * np.arange(120) + rng.normal(0, 0.003, 120)))


@pytest.fixture
def downtrend() -> pd.Series:
    rng = np.random.default_rng(2)
    return make_series(100 * np.exp(-0.006 * np.arange(120) + rng.normal(0, 0.003, 120)))


@pytest.fixture
def flat() -> pd.Series:
    return make_series(np.full(120, 100.0))
