"""Live data from a MetaTrader 5 terminal (Windows only).

Requires: Windows, the `MetaTrader5` Python package, and an MT5 terminal that is
installed, running and logged in to the broker account.

READ-ONLY: this module only uses market-data functions. It never imports or
calls order/position functions. `tests/test_no_trading.py` enforces this.
"""
from __future__ import annotations

import logging
import sys
import time
from datetime import datetime, timezone

import pandas as pd

from xau_analyst.core.models import (
    ConnectionState,
    SourceKind,
    SourceStatus,
    SymbolSpec,
    Tick,
    Timeframe,
    empty_candles,
    normalize_candles,
)
from xau_analyst.core.timezones import ServerTimeModel, detect_server_model
from xau_analyst.data.base import DataSourceError, MarketDataSource

log = logging.getLogger(__name__)


class MT5Source(MarketDataSource):
    kind = SourceKind.LIVE_MT5

    def __init__(self, terminal_path: str | None = None, server_time: str = "auto", fixed_offset_hours: float = 2.0):
        self._terminal_path = terminal_path or None
        self._server_time_setting = server_time  # "auto" | "ny_close" | "fixed"
        self._fixed_offset = fixed_offset_hours
        self._model = ServerTimeModel("ny_close") if server_time != "fixed" else ServerTimeModel("fixed", fixed_offset_hours)
        self._mt5 = None
        self._status = SourceStatus(SourceKind.LIVE_MT5, ConnectionState.DISCONNECTED, "Not connected")
        self._tf_map: dict[Timeframe, int] = {}

    # -- connection -----------------------------------------------------
    def connect(self) -> SourceStatus:
        if sys.platform != "win32":
            self._status = SourceStatus(self.kind, ConnectionState.ERROR, "MetaTrader 5 live data requires Windows.")
            return self._status
        try:
            import MetaTrader5 as mt5  # type: ignore[import-not-found]
        except ImportError:
            self._status = SourceStatus(self.kind, ConnectionState.ERROR, "Python package 'MetaTrader5' is not installed (pip install MetaTrader5).")
            return self._status
        self._mt5 = mt5
        self._tf_map = {
            Timeframe.M1: mt5.TIMEFRAME_M1,
            Timeframe.M5: mt5.TIMEFRAME_M5,
            Timeframe.M15: mt5.TIMEFRAME_M15,
            Timeframe.M30: mt5.TIMEFRAME_M30,
            Timeframe.H1: mt5.TIMEFRAME_H1,
            Timeframe.H4: mt5.TIMEFRAME_H4,
            Timeframe.D1: mt5.TIMEFRAME_D1,
            Timeframe.W1: mt5.TIMEFRAME_W1,
        }
        ok = mt5.initialize(self._terminal_path) if self._terminal_path else mt5.initialize()
        if not ok:
            code, msg = mt5.last_error()
            self._status = SourceStatus(self.kind, ConnectionState.ERROR, f"MT5 initialize failed ({code}): {msg}")
            return self._status
        info = mt5.terminal_info()
        acc = mt5.account_info()
        details = {
            "terminal": getattr(info, "name", ""),
            "connected_to_broker": bool(getattr(info, "connected", False)),
            "server": getattr(acc, "server", ""),
            "company": getattr(acc, "company", ""),
            "currency": getattr(acc, "currency", ""),
        }
        state = ConnectionState.CONNECTED if details["connected_to_broker"] else ConnectionState.ERROR
        msg = "Connected" if state == ConnectionState.CONNECTED else "Terminal running but not connected to broker"
        self._status = SourceStatus(self.kind, state, msg, self._model.offset_hours_at_utc(time.time()), details)
        return self._status

    def disconnect(self) -> None:
        if self._mt5 is not None:
            self._mt5.shutdown()
        self._status = SourceStatus(self.kind, ConnectionState.DISCONNECTED, "Disconnected")

    def status(self) -> SourceStatus:
        if self._mt5 is not None and self._status.state == ConnectionState.CONNECTED:
            info = self._mt5.terminal_info()
            if info is None or not info.connected:
                self._status = SourceStatus(self.kind, ConnectionState.ERROR, "Lost connection to broker", self._status.server_utc_offset_hours, self._status.details)
        return self._status

    def _require(self):
        if self._mt5 is None or self._status.state != ConnectionState.CONNECTED:
            raise DataSourceError("MT5 is not connected")
        return self._mt5

    # -- metadata -------------------------------------------------------
    def symbols(self) -> list[str]:
        mt5 = self._require()
        syms = mt5.symbols_get() or []
        return [s.name for s in syms]

    def ensure_symbol(self, symbol: str) -> None:
        mt5 = self._require()
        if not mt5.symbol_select(symbol, True):
            raise DataSourceError(f"Symbol '{symbol}' not available at this broker")

    def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        mt5 = self._require()
        s = mt5.symbol_info(symbol)
        if s is None:
            return None
        return SymbolSpec(
            name=s.name,
            digits=s.digits,
            point=s.point,
            tick_size=s.trade_tick_size,
            tick_value=s.trade_tick_value,
            contract_size=s.trade_contract_size,
            volume_min=s.volume_min,
            volume_step=s.volume_step,
            volume_max=s.volume_max,
            currency_profit=s.currency_profit,
            currency_margin=s.currency_margin,
            description=s.description,
        )

    # -- prices ---------------------------------------------------------
    def tick(self, symbol: str) -> Tick | None:
        mt5 = self._require()
        t = mt5.symbol_info_tick(symbol)
        if t is None:
            return None
        server_ts = t.time_msc / 1000.0
        if self._server_time_setting == "auto":
            detected = detect_server_model(server_ts, time.time())
            if detected is not None and detected != self._model:
                log.info("Server time model detected: %s", detected.describe())
                self._model = detected
        return Tick(time=self._model.server_to_utc(server_ts), bid=t.bid, ask=t.ask, last=t.last)

    def bars(self, symbol: str, tf: Timeframe, count: int, end_utc: int | None = None) -> pd.DataFrame:
        mt5 = self._require()
        if end_utc is None:
            rates = mt5.copy_rates_from_pos(symbol, self._tf_map[tf], 0, count)
        else:
            end_server = self._model.utc_to_server(end_utc) - 1
            rates = mt5.copy_rates_from(symbol, self._tf_map[tf], datetime.fromtimestamp(end_server, timezone.utc), count)
        if rates is None or len(rates) == 0:
            code, msg = mt5.last_error()
            if code not in (1, 0):
                log.warning("copy_rates failed for %s %s: %s %s", symbol, tf.value, code, msg)
            return empty_candles()
        df = pd.DataFrame(rates)
        df["time"] = [int(round(self._model.server_to_utc(int(x)))) for x in df["time"]]
        df = df.rename(columns={"tick_volume": "tick_volume"})
        df = normalize_candles(df)
        if end_utc is not None:
            df = df[df["time"] < end_utc].reset_index(drop=True)
        return df

    @property
    def server_time_model(self) -> ServerTimeModel:
        return self._model
