"""Core data models shared by every layer.

All timestamps inside the application are UTC epoch seconds (int).
Conversion to broker server time or to display time (e.g. Thailand GMT+7)
happens only at the edges (data sources and UI).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import pandas as pd

# Canonical candle frame columns. `time` is the bar OPEN time in UTC epoch seconds.
CANDLE_COLUMNS = ["time", "open", "high", "low", "close", "tick_volume", "spread"]


class Timeframe(str, Enum):
    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"
    W1 = "W1"

    @property
    def seconds(self) -> int:
        return _TF_SECONDS[self]

    @property
    def pandas_rule(self) -> str:
        return _TF_PANDAS[self]

    @classmethod
    def ordered(cls) -> list["Timeframe"]:
        return [cls.M1, cls.M5, cls.M15, cls.M30, cls.H1, cls.H4, cls.D1, cls.W1]


_TF_SECONDS = {
    Timeframe.M1: 60,
    Timeframe.M5: 300,
    Timeframe.M15: 900,
    Timeframe.M30: 1800,
    Timeframe.H1: 3600,
    Timeframe.H4: 14400,
    Timeframe.D1: 86400,
    Timeframe.W1: 604800,
}

_TF_PANDAS = {
    Timeframe.M1: "1min",
    Timeframe.M5: "5min",
    Timeframe.M15: "15min",
    Timeframe.M30: "30min",
    Timeframe.H1: "1h",
    Timeframe.H4: "4h",
    Timeframe.D1: "1D",
    Timeframe.W1: "W-MON",
}


class SourceKind(str, Enum):
    """What kind of data the chart is showing. Shown permanently in the UI."""

    LIVE_MT5 = "LIVE_MT5"
    OFFLINE_FILE = "OFFLINE_FILE"  # real data exported to files, not live
    SYNTHETIC = "SYNTHETIC"  # generated test data, NOT market data


class ConnectionState(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class Tick:
    time: float  # UTC epoch seconds (may have ms fraction)
    bid: float
    ask: float
    last: float = 0.0

    @property
    def spread(self) -> float:
        return self.ask - self.bid


@dataclass(frozen=True)
class SymbolSpec:
    """Broker contract specification. Values must come from the broker, never assumed."""

    name: str
    digits: int
    point: float
    tick_size: float
    tick_value: float
    contract_size: float
    volume_min: float
    volume_step: float
    volume_max: float
    currency_profit: str
    currency_margin: str
    description: str = ""


@dataclass
class SourceStatus:
    kind: SourceKind
    state: ConnectionState
    message: str = ""
    server_utc_offset_hours: float | None = None
    details: dict = field(default_factory=dict)


def empty_candles() -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype="int64" if c in ("time", "tick_volume", "spread") else "float64") for c in CANDLE_COLUMNS})


def normalize_candles(df: pd.DataFrame) -> pd.DataFrame:
    """Return a clean, sorted, de-duplicated candle frame with canonical columns."""
    if df is None or len(df) == 0:
        return empty_candles()
    out = df.copy()
    for col in ("tick_volume", "spread"):
        if col not in out.columns:
            out[col] = 0
    out = out[CANDLE_COLUMNS]
    out["time"] = out["time"].astype("int64")
    for col in ("open", "high", "low", "close"):
        out[col] = out[col].astype("float64")
    out["tick_volume"] = out["tick_volume"].fillna(0).astype("int64")
    out["spread"] = out["spread"].fillna(0).astype("int64")
    out = out.drop_duplicates(subset="time", keep="last").sort_values("time").reset_index(drop=True)
    return out
