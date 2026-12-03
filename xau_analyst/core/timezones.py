"""Time-zone handling.

MT5 reports bar and tick times in *broker server time* encoded as if it were UTC.
Many gold brokers use "New York close" server time: GMT+2 in winter and GMT+3
when the US is on daylight saving time, so that the daily candle closes at
17:00 New York. Others use a fixed offset (e.g. GMT+0, GMT+2).

`ServerTimeModel` converts server-naive epoch seconds to true UTC, bar by bar,
so DST changes inside historical data are handled correctly.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
BANGKOK = ZoneInfo("Asia/Bangkok")  # GMT+7, no DST


@dataclass(frozen=True)
class ServerTimeModel:
    """mode: 'ny_close' (server = New York local time + 7h) or 'fixed' (constant offset)."""

    mode: str = "ny_close"
    fixed_offset_hours: float = 0.0

    def offset_hours_at_utc(self, utc_ts: float) -> float:
        if self.mode == "fixed":
            return self.fixed_offset_hours
        ny_offset = datetime.fromtimestamp(utc_ts, NEW_YORK).utcoffset()
        assert ny_offset is not None
        return ny_offset.total_seconds() / 3600 + 7

    def server_to_utc(self, server_ts: float) -> float:
        if self.mode == "fixed":
            return server_ts - self.fixed_offset_hours * 3600
        # server time = NY local + 7h  =>  NY local = server - 7h
        naive_ny = datetime.fromtimestamp(server_ts, timezone.utc).replace(tzinfo=None) - timedelta(hours=7)
        local = naive_ny.replace(tzinfo=NEW_YORK)
        return local.timestamp()

    def utc_to_server(self, utc_ts: float) -> float:
        return utc_ts + self.offset_hours_at_utc(utc_ts) * 3600

    def describe(self) -> str:
        if self.mode == "fixed":
            return f"Fixed GMT{self.fixed_offset_hours:+g}"
        return "New York close (GMT+2 winter / GMT+3 US summer)"


def detect_server_model(server_tick_ts: float, utc_now: float, tolerance_s: float = 120) -> ServerTimeModel | None:
    """Infer the server time model from a *fresh* tick.

    Returns None when the observed offset is not close to a whole half hour, which
    usually means the tick is stale (market closed) and detection is unreliable.
    """
    diff = server_tick_ts - utc_now
    half_hours = round(diff / 1800)
    if abs(diff - half_hours * 1800) > tolerance_s:
        return None
    offset_h = half_hours / 2
    ny = ServerTimeModel("ny_close")
    if abs(ny.offset_hours_at_utc(utc_now) - offset_h) < 1e-9:
        return ny
    return ServerTimeModel("fixed", offset_h)


def fmt_time(utc_ts: float, tz: ZoneInfo | timezone, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    return datetime.fromtimestamp(utc_ts, tz).strftime(fmt)


def utc_offset_seconds(tz: ZoneInfo, utc_ts: float) -> int:
    off = datetime.fromtimestamp(utc_ts, tz).utcoffset()
    return int(off.total_seconds()) if off else 0
