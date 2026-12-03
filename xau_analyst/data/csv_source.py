"""Offline data from CSV files (for testing, development and replay).

This is NOT live data. The UI shows a permanent OFFLINE (or SYNTHETIC) badge
whenever this source is active.

Folder layout:  <folder>/<SYMBOL>_<TF>.csv   e.g. XAUUSD_M5.csv

Supported formats (auto-detected):
1. MT5 "Export bars" format (tab separated):
   <DATE> <TIME> <OPEN> <HIGH> <LOW> <CLOSE> <TICKVOL> <VOL> <SPREAD>
   Dates are broker server time; set `server_time` to match the broker.
2. Canonical format written by this app / tools/export_mt5_history.py:
   time,open,high,low,close,tick_volume,spread   (time = UTC epoch seconds)

A file whose first line starts with "# SYNTHETIC" marks the whole folder as
synthetic test data (generated, not market data).

If a timeframe file is missing, it is built by resampling the lowest available
timeframe in broker server time, so daily/weekly bars match broker boundaries.
"""
from __future__ import annotations

import io
import logging
from pathlib import Path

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
from xau_analyst.core.timezones import ServerTimeModel
from xau_analyst.data.base import DataSourceError, MarketDataSource

log = logging.getLogger(__name__)


def read_candle_csv(path: Path, server_model: ServerTimeModel) -> tuple[pd.DataFrame, bool]:
    """Parse one CSV file. Returns (candles, is_synthetic)."""
    text = path.read_text(encoding="utf-8-sig")
    synthetic = text.lstrip().startswith("# SYNTHETIC")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        return empty_candles(), synthetic
    header = lines[0]
    body = "\n".join(lines)
    if "<DATE>" in header.upper():
        df = pd.read_csv(io.StringIO(body), sep="\t")
        df.columns = [c.strip("<>").lower() for c in df.columns]
        stamp = pd.to_datetime(df["date"].astype(str) + " " + df.get("time", "00:00:00").astype(str), format="mixed", utc=True)
        server_ts = ((stamp - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)).astype("int64")
        df["time"] = [int(round(server_model.server_to_utc(int(t)))) for t in server_ts]
        df = df.rename(columns={"tickvol": "tick_volume"})
    else:
        df = pd.read_csv(io.StringIO(body))
        df.columns = [c.strip().lower() for c in df.columns]
        if "time" not in df.columns:
            raise DataSourceError(f"{path.name}: unrecognised CSV header: {header[:80]}")
    _validate_ohlc(df, path.name)
    return normalize_candles(df), synthetic


def _validate_ohlc(df: pd.DataFrame, name: str) -> None:
    missing = {"open", "high", "low", "close"} - set(df.columns)
    if missing:
        raise DataSourceError(f"{name}: missing columns {sorted(missing)}")
    bad = (df["high"] < df[["open", "close"]].max(axis=1)) | (df["low"] > df[["open", "close"]].min(axis=1)) | (df["high"] < df["low"])
    if bad.any():
        raise DataSourceError(f"{name}: {int(bad.sum())} rows have inconsistent OHLC values (first at row {int(bad.idxmax())})")


def resample(df: pd.DataFrame, tf: Timeframe, server_model: ServerTimeModel) -> pd.DataFrame:
    """Resample candles to `tf`, bucketing in broker server time."""
    if df.empty:
        return empty_candles()
    server = pd.Series([int(server_model.utc_to_server(int(t))) for t in df["time"]])
    if tf == Timeframe.W1:
        # MT5 weekly bars open on Sunday 00:00 server time.
        day = server // 86400
        weekday = (day + 3) % 7  # 1970-01-01 was a Thursday; 0 = Monday
        bucket = (day - (weekday + 1) % 7) * 86400
    else:
        bucket = server // tf.seconds * tf.seconds
    frame = df.assign(bucket=bucket.values)
    agg = frame.groupby("bucket", sort=True).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
        tick_volume=("tick_volume", "sum"), spread=("spread", "max"),
    ).reset_index()
    agg["time"] = [int(round(server_model.server_to_utc(int(t)))) for t in agg["bucket"]]
    return normalize_candles(agg)


class CsvFileSource(MarketDataSource):
    def __init__(self, folder: str | Path, server_time: ServerTimeModel | None = None):
        self.folder = Path(folder)
        self.server_model = server_time or ServerTimeModel("ny_close")
        self._cache: dict[tuple[str, Timeframe], pd.DataFrame] = {}
        self._synthetic = False
        self.kind = SourceKind.OFFLINE_FILE
        self._status = SourceStatus(self.kind, ConnectionState.DISCONNECTED, "Not loaded")

    def connect(self) -> SourceStatus:
        if not self.folder.is_dir():
            self._status = SourceStatus(self.kind, ConnectionState.ERROR, f"Folder not found: {self.folder}")
            return self._status
        files = sorted(self.folder.glob("*_*.csv"))
        if not files:
            self._status = SourceStatus(self.kind, ConnectionState.ERROR, f"No <SYMBOL>_<TF>.csv files in {self.folder}")
            return self._status
        self._synthetic = any(f.read_text(encoding="utf-8-sig")[:64].lstrip().startswith("# SYNTHETIC") for f in files)
        self.kind = SourceKind.SYNTHETIC if self._synthetic else SourceKind.OFFLINE_FILE
        label = "SYNTHETIC test data (not market data)" if self._synthetic else "Offline files (not live)"
        self._status = SourceStatus(self.kind, ConnectionState.CONNECTED, f"{label}: {self.folder}", details={"files": [f.name for f in files]})
        return self._status

    def disconnect(self) -> None:
        self._cache.clear()
        self._status = SourceStatus(self.kind, ConnectionState.DISCONNECTED, "Closed")

    def status(self) -> SourceStatus:
        return self._status

    def _files(self) -> dict[tuple[str, Timeframe], Path]:
        out: dict[tuple[str, Timeframe], Path] = {}
        for f in self.folder.glob("*_*.csv"):
            sym, _, tf = f.stem.rpartition("_")
            try:
                out[(sym, Timeframe(tf.upper()))] = f
            except ValueError:
                continue
        return out

    def symbols(self) -> list[str]:
        return sorted({s for s, _ in self._files()})

    def symbol_spec(self, symbol: str) -> SymbolSpec | None:
        # Contract specs come only from the broker; offline files do not carry them.
        return None

    def tick(self, symbol: str) -> Tick | None:
        return None  # no live prices offline

    def _load(self, symbol: str, tf: Timeframe) -> pd.DataFrame:
        key = (symbol, tf)
        if key in self._cache:
            return self._cache[key]
        files = self._files()
        if key in files:
            df, _ = read_candle_csv(files[key], self.server_model)
        else:
            available = [t for t in Timeframe.ordered() if (symbol, t) in files and t.seconds < tf.seconds]
            if not available:
                raise DataSourceError(f"No data for {symbol} {tf.value} in {self.folder}")
            base_tf = available[0]
            base = self._load(symbol, base_tf)
            log.info("Building %s %s by resampling %s", symbol, tf.value, base_tf.value)
            df = resample(base, tf, self.server_model)
        self._cache[key] = df
        return df

    def bars(self, symbol: str, tf: Timeframe, count: int, end_utc: int | None = None) -> pd.DataFrame:
        if self._status.state != ConnectionState.CONNECTED:
            raise DataSourceError("Offline source not loaded")
        df = self._load(symbol, tf)
        if end_utc is not None:
            df = df[df["time"] < end_utc]
        return df.tail(count).reset_index(drop=True)
