"""Local SQLite storage: candle cache, drawings and settings.

One file (default: %APPDATA%/XAUAnalystPro/xau_analyst.db). WAL mode so the UI
thread and the data worker can read and write safely.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pandas as pd

from xau_analyst.core.models import CANDLE_COLUMNS, Timeframe, empty_candles, normalize_candles

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS candles (
    source TEXT NOT NULL, symbol TEXT NOT NULL, tf TEXT NOT NULL, time INTEGER NOT NULL,
    open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
    tick_volume INTEGER NOT NULL DEFAULT 0, spread INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source, symbol, tf, time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS drawings (
    id TEXT PRIMARY KEY, symbol TEXT NOT NULL, kind TEXT NOT NULL,
    data TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS drawings_symbol ON drawings(symbol);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

DRAWING_KINDS = {"hline", "trendline", "rect", "fib", "text", "marker"}


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(SCHEMA)
        self._conn.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- candles ----------------------------------------------------------
    def save_candles(self, source: str, symbol: str, tf: Timeframe, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [(source, symbol, tf.value, *r) for r in df[CANDLE_COLUMNS].itertuples(index=False, name=None)]
        with self._lock:
            self._conn.execute("BEGIN")
            self._conn.executemany("INSERT OR REPLACE INTO candles VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            self._conn.execute("COMMIT")
        return len(rows)

    def load_candles(self, source: str, symbol: str, tf: Timeframe, count: int, end_utc: int | None = None) -> pd.DataFrame:
        q = "SELECT time,open,high,low,close,tick_volume,spread FROM candles WHERE source=? AND symbol=? AND tf=?"
        args: list[Any] = [source, symbol, tf.value]
        if end_utc is not None:
            q += " AND time < ?"
            args.append(end_utc)
        q += " ORDER BY time DESC LIMIT ?"
        args.append(count)
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        if not rows:
            return empty_candles()
        return normalize_candles(pd.DataFrame(rows, columns=CANDLE_COLUMNS))

    # -- drawings ---------------------------------------------------------
    def save_drawing(self, symbol: str, drawing: dict) -> dict:
        kind = drawing.get("kind")
        if kind not in DRAWING_KINDS:
            raise ValueError(f"Unknown drawing kind: {kind!r}")
        pts = drawing.get("points")
        if not isinstance(pts, list) or not pts or not all(isinstance(p, dict) and _num(p.get("time")) and _num(p.get("price")) for p in pts):
            raise ValueError("Drawing needs a non-empty list of {time, price} points")
        did = str(drawing.get("id") or uuid.uuid4())
        clean = {
            "id": did,
            "kind": kind,
            "points": [{"time": int(p["time"]), "price": float(p["price"])} for p in pts][:2],
            "text": str(drawing.get("text", ""))[:500],
            "color": str(drawing.get("color", ""))[:32],
        }
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO drawings VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data, kind=excluded.kind, updated=excluded.updated",
                (did, symbol, kind, json.dumps(clean), now, now),
            )
        return clean

    def delete_drawing(self, drawing_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM drawings WHERE id=?", (drawing_id,))

    def drawings(self, symbol: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT data FROM drawings WHERE symbol=? ORDER BY created", (symbol,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    # -- settings ---------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v
