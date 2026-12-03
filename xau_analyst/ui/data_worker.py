"""Background worker that owns the data source.

All data-source calls happen on this one thread (the MT5 package is not
thread-safe). The UI talks to it only through Qt signals.
"""
from __future__ import annotations

import logging
import time
import traceback

import pandas as pd
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from xau_analyst.config import Settings
from xau_analyst.core.models import ConnectionState, SourceKind, SourceStatus, Timeframe
from xau_analyst.core.timezones import ServerTimeModel
from xau_analyst.data.base import DataSourceError, MarketDataSource
from xau_analyst.data.csv_source import CsvFileSource
from xau_analyst.data.mt5_source import MT5Source
from xau_analyst.data.quality import check_candles, check_tick
from xau_analyst.storage.db import Database

log = logging.getLogger(__name__)


def build_source(s: Settings) -> MarketDataSource:
    if s.data_source == "mt5":
        return MT5Source(s.mt5_terminal_path, s.server_time_mode, s.server_fixed_offset_hours)
    model = ServerTimeModel("fixed", s.server_fixed_offset_hours) if s.server_time_mode == "fixed" else ServerTimeModel("ny_close")
    return CsvFileSource(s.offline_folder, model)


class DataWorker(QObject):
    statusChanged = Signal(object)  # SourceStatus
    barsLoaded = Signal(str, str, object, object)  # symbol, tf, DataFrame, QualityReport
    historyLoaded = Signal(str, str, object)
    barUpdated = Signal(str, str, dict)
    tickUpdated = Signal(object, object, object)  # Tick|None, SymbolSpec|None, QualityReport
    error = Signal(str)

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.source: MarketDataSource | None = None
        self.settings = Settings()
        self.symbol = ""
        self.tf = Timeframe.M15
        self._last_bar_time: int | None = None
        self._spec = None
        self._timer: QTimer | None = None
        self._reconnect_at = 0.0

    @Slot(object)
    def start(self, settings: Settings) -> None:
        self.settings = settings
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._poll)
        self._timer.setInterval(settings.poll_interval_ms)
        self._connect()

    def _connect(self) -> None:
        if self.source is not None:
            try:
                self.source.disconnect()
            except Exception:  # noqa: BLE001
                log.exception("disconnect failed")
        if self.settings.data_source == "offline" and not self.settings.offline_folder:
            self.source = None
            self.statusChanged.emit(SourceStatus(SourceKind.OFFLINE_FILE, ConnectionState.DISCONNECTED, "No data source configured. Open Settings to choose MT5 or an offline data folder."))
            return
        self.source = build_source(self.settings)
        st = self.source.connect()
        self.statusChanged.emit(st)
        if st.state == ConnectionState.CONNECTED:
            if isinstance(self.source, MT5Source):
                try:
                    self.source.ensure_symbol(self.settings.symbol)
                except DataSourceError as e:
                    self.error.emit(str(e))
            if self.source.is_live and self._timer is not None:
                self._timer.start()
        elif self.source.is_live and self._timer is not None:
            self._timer.start()  # keep polling so reconnect attempts happen

    @Slot(str, str, int)
    def load(self, symbol: str, tf_name: str, count: int) -> None:
        self.symbol, self.tf = symbol, Timeframe(tf_name)
        self._last_bar_time = None
        if self.source is None or self.source.status().state != ConnectionState.CONNECTED:
            self.barsLoaded.emit(symbol, tf_name, pd.DataFrame(), None)
            return
        try:
            df = self.source.bars(symbol, self.tf, count)
            self._spec = self.source.symbol_spec(symbol)
        except Exception as e:  # noqa: BLE001
            log.exception("load failed")
            self.error.emit(f"Could not load {symbol} {tf_name}: {e}")
            self.barsLoaded.emit(symbol, tf_name, pd.DataFrame(), None)
            return
        if not df.empty:
            self._last_bar_time = int(df["time"].iloc[-1])
            if self.source.is_live:
                self.db.save_candles(self._cache_key(), symbol, self.tf, df)
        self.barsLoaded.emit(symbol, tf_name, df, check_candles(df, self.tf))

    @Slot(str, str, int, int)
    def load_history(self, symbol: str, tf_name: str, end_utc: int, count: int) -> None:
        if self.source is None:
            return
        try:
            df = self.source.bars(symbol, Timeframe(tf_name), count, end_utc=end_utc)
        except Exception as e:  # noqa: BLE001
            self.error.emit(f"History load failed: {e}")
            df = pd.DataFrame()
        self.historyLoaded.emit(symbol, tf_name, df)

    def _cache_key(self) -> str:
        st = self.source.status() if self.source else None
        server = (st.details.get("server") if st else "") or "unknown"
        return f"mt5:{server}"

    def _poll(self) -> None:
        src = self.source
        if src is None or not src.is_live:
            return
        try:
            st = src.status()
            if st.state != ConnectionState.CONNECTED:
                self.statusChanged.emit(st)
                now = time.time()
                if now >= self._reconnect_at:
                    self._reconnect_at = now + 10
                    log.info("Attempting MT5 reconnect")
                    st = src.connect()
                    self.statusChanged.emit(st)
                return
            tick = src.tick(self.symbol)
            self.tickUpdated.emit(tick, self._spec, check_tick(tick, time.time(), self.settings.stale_tick_seconds))
            df = src.bars(self.symbol, self.tf, 2)
            for row in df.to_dict("records"):
                t = int(row["time"])
                if self._last_bar_time is None or t >= self._last_bar_time:
                    self._last_bar_time = t
                    self.barUpdated.emit(self.symbol, self.tf.value, row)
        except Exception:  # noqa: BLE001
            log.error("poll failed: %s", traceback.format_exc(limit=3))

    @Slot()
    def stop(self) -> None:
        if self._timer:
            self._timer.stop()
        if self.source:
            self.source.disconnect()
