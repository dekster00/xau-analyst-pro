import pandas as pd
import pytest

from xau_analyst.core.models import Tick, Timeframe
from xau_analyst.data.quality import DataTrust, check_candles, check_tick
from xau_analyst.storage.db import Database


def test_candle_cache_roundtrip(tmp_path):
    db = Database(tmp_path / "t.db")
    df = pd.DataFrame({"time": [60, 120, 180], "open": [1.0, 2, 3], "high": [2.0, 3, 4], "low": [0.5, 1, 2], "close": [1.5, 2.5, 3.5], "tick_volume": [1, 2, 3], "spread": [5, 5, 5]})
    db.save_candles("mt5:demo", "XAUUSD", Timeframe.M1, df)
    db.save_candles("mt5:demo", "XAUUSD", Timeframe.M1, df.tail(1).assign(close=3.9))  # upsert
    out = db.load_candles("mt5:demo", "XAUUSD", Timeframe.M1, 10)
    assert list(out["time"]) == [60, 120, 180] and out["close"].iloc[-1] == 3.9
    assert list(db.load_candles("mt5:demo", "XAUUSD", Timeframe.M1, 10, end_utc=180)["time"]) == [60, 120]


def test_drawings_validate_and_persist(tmp_path):
    db = Database(tmp_path / "t.db")
    d = db.save_drawing("XAUUSD", {"kind": "trendline", "points": [{"time": 1, "price": 2300.5}, {"time": 2, "price": 2310}]})
    db.save_drawing("XAUUSD", {**d, "points": [{"time": 1, "price": 2301}, {"time": 3, "price": 2311}]})
    assert db.drawings("XAUUSD")[0]["points"][1] == {"time": 3, "price": 2311.0}
    with pytest.raises(ValueError):
        db.save_drawing("XAUUSD", {"kind": "script", "points": [{"time": 1, "price": 1}]})
    with pytest.raises(ValueError):
        db.save_drawing("XAUUSD", {"kind": "hline", "points": [{"time": "x", "price": 1}]})
    db.delete_drawing(d["id"])
    assert db.drawings("XAUUSD") == []


def test_settings_roundtrip(tmp_path):
    db = Database(tmp_path / "t.db")
    db.set_setting("app", {"symbol": "GOLD"})
    assert Database(tmp_path / "t.db").get_setting("app") == {"symbol": "GOLD"}


def test_quality_flags_gaps_but_not_weekend():
    import datetime as dt
    fri = int(dt.datetime(2026, 7, 3, 20, 55, tzinfo=dt.timezone.utc).timestamp())
    sun = int(dt.datetime(2026, 7, 5, 23, 0, tzinfo=dt.timezone.utc).timestamp())
    wed = int(dt.datetime(2026, 7, 8, 10, 0, tzinfo=dt.timezone.utc).timestamp())
    times = [fri - 60, fri, sun, sun + 60, wed, wed + 60 * 30]  # weekend gap ok; midweek 29-min gap flagged
    df = pd.DataFrame({"time": times, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "tick_volume": 1, "spread": 1})
    rep = check_candles(df, Timeframe.M1)
    assert rep.trust == DataTrust.WARNING and "2 unexpected gaps" in rep.issues[0]


def test_tick_checks():
    assert check_tick(None, 100).trust == DataTrust.UNRELIABLE
    assert check_tick(Tick(10, 1, 1.1), 100, stale_after_s=60).trust == DataTrust.WARNING
    assert check_tick(Tick(99, 1.2, 1.1), 100).trust == DataTrust.UNRELIABLE
    assert check_tick(Tick(99, 1.0, 1.1), 100).trust == DataTrust.OK
