"""Data quality checks (Phase 1 baseline; extended in Phase 4).

The rule: when data is unreliable, say so. Later phases use `DataTrust` to
block trusted signals.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import pandas as pd

from xau_analyst.core.models import Tick, Timeframe


class DataTrust(str, Enum):
    OK = "OK"
    WARNING = "WARNING"
    UNRELIABLE = "UNRELIABLE"


@dataclass
class QualityReport:
    trust: DataTrust = DataTrust.OK
    issues: list[str] = field(default_factory=list)

    def add(self, level: DataTrust, msg: str) -> None:
        self.issues.append(msg)
        order = [DataTrust.OK, DataTrust.WARNING, DataTrust.UNRELIABLE]
        if order.index(level) > order.index(self.trust):
            self.trust = level


def is_market_closed_gap(start_utc: int, end_utc: int) -> bool:
    """True when the gap [start, end) is explained by the weekend gold market close.

    Spot gold trades roughly Sunday 22:00/23:00 UTC to Friday 21:00/22:00 UTC, with a
    daily ~1h break around 21:00-23:00 UTC (shifts with US DST). Gaps starting Friday
    20:00 UTC or later and lasting up to ~3 days are the weekend; gaps up to 75 minutes
    starting 20:00-23:59 UTC are the daily break. Short gaps of a few bars elsewhere are
    normal on quiet M1 data and tolerated up to 5 minutes.
    """
    t = pd.Timestamp(start_utc, unit="s", tz="UTC")
    if end_utc - start_utc <= 75 * 60 and 20 <= t.hour <= 23:
        return True
    if end_utc - start_utc <= 5 * 60:
        return True
    e = pd.Timestamp(end_utc, unit="s", tz="UTC")
    fri_cut = (t.weekday() == 4 and t.hour >= 20) or t.weekday() == 5 or (t.weekday() == 6 and t.hour < 23)
    return fri_cut and (e - t) <= pd.Timedelta(days=3, hours=4)


def check_candles(df: pd.DataFrame, tf: Timeframe) -> QualityReport:
    rep = QualityReport()
    if df.empty:
        rep.add(DataTrust.UNRELIABLE, "No candles")
        return rep
    times = df["time"].to_numpy()
    if (pd.Series(times).diff().dropna() <= 0).any():
        rep.add(DataTrust.UNRELIABLE, "Timestamps are not strictly increasing")
    bad = (df["high"] < df[["open", "close"]].max(axis=1)) | (df["low"] > df[["open", "close"]].min(axis=1))
    if bad.any():
        rep.add(DataTrust.UNRELIABLE, f"{int(bad.sum())} candles with inconsistent OHLC")
    if tf.seconds < 86400:
        gaps = 0
        for a, b in zip(times[:-1], times[1:]):
            if b - a > tf.seconds and not is_market_closed_gap(int(a) + tf.seconds, int(b)):
                gaps += 1
        if gaps:
            rep.add(DataTrust.WARNING, f"{gaps} unexpected gaps in {tf.value} data")
    return rep


def check_tick(tick: Tick | None, now_utc: float, stale_after_s: float = 60) -> QualityReport:
    rep = QualityReport()
    if tick is None:
        rep.add(DataTrust.UNRELIABLE, "No live price")
        return rep
    age = now_utc - tick.time
    if age > stale_after_s:
        rep.add(DataTrust.WARNING, f"Last tick is {int(age)}s old (market closed or feed stalled)")
    if age < -5:
        rep.add(DataTrust.UNRELIABLE, "Tick time is in the future: check server time setting")
    if tick.ask < tick.bid:
        rep.add(DataTrust.UNRELIABLE, "Ask below bid")
    return rep
