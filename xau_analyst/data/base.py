"""Market data source interface.

Every data source (live MT5, offline files, future providers) implements this
interface. The rest of the application never imports MetaTrader5 directly.

This layer is READ-ONLY by design: it must never expose order functions.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd

from xau_analyst.core.models import SourceKind, SourceStatus, SymbolSpec, Tick, Timeframe


class DataSourceError(RuntimeError):
    pass


class MarketDataSource(ABC):
    kind: SourceKind

    @abstractmethod
    def connect(self) -> SourceStatus: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    @abstractmethod
    def status(self) -> SourceStatus: ...

    @abstractmethod
    def symbols(self) -> list[str]: ...

    @abstractmethod
    def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        """Broker contract spec, or None when the source cannot provide it."""

    @abstractmethod
    def bars(self, symbol: str, tf: Timeframe, count: int, end_utc: int | None = None) -> pd.DataFrame:
        """Return up to `count` bars with open time < end_utc (or the latest bars when None).

        Times are UTC epoch seconds. The last row may be a still-forming bar for live sources;
        use `is_bar_closed` to check.
        """

    @abstractmethod
    def tick(self, symbol: str) -> Tick | None:
        """Latest bid/ask, or None when the source has no live prices."""

    @property
    def is_live(self) -> bool:
        return self.kind == SourceKind.LIVE_MT5

    def is_bar_closed(self, bar_open_utc: int, tf: Timeframe, now_utc: float) -> bool:
        return bar_open_utc + tf.seconds <= now_utc
