from datetime import datetime, timezone

from xau_analyst.core.timezones import ServerTimeModel, detect_server_model


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc).timestamp()


def test_ny_close_offsets_follow_us_dst():
    m = ServerTimeModel("ny_close")
    assert m.offset_hours_at_utc(utc(2026, 1, 15, 12)) == 2   # US winter
    assert m.offset_hours_at_utc(utc(2026, 7, 15, 12)) == 3   # US summer
    # US DST 2026 starts 8 March, before the UK (29 March): the broker shifts with the US
    assert m.offset_hours_at_utc(utc(2026, 3, 10, 12)) == 3


def test_round_trip_server_utc():
    m = ServerTimeModel("ny_close")
    for ts in (utc(2026, 1, 5, 0), utc(2026, 7, 1, 13, 30), utc(2026, 11, 2, 22)):
        assert m.server_to_utc(m.utc_to_server(ts)) == ts


def test_daily_candle_opens_at_ny_17():
    m = ServerTimeModel("ny_close")
    # server midnight 2026-07-01 = 2026-06-30 17:00 New York = 21:00 UTC
    server_midnight = utc(2026, 7, 1, 0)
    assert m.server_to_utc(server_midnight) == utc(2026, 6, 30, 21)


def test_fixed_model():
    m = ServerTimeModel("fixed", 2)
    assert m.server_to_utc(utc(2026, 1, 1, 2)) == utc(2026, 1, 1, 0)


def test_detect_model_from_fresh_tick():
    now = utc(2026, 7, 15, 12)
    assert detect_server_model(now + 3 * 3600 + 1.5, now) == ServerTimeModel("ny_close")
    assert detect_server_model(now + 0.2, now) == ServerTimeModel("fixed", 0)
    assert detect_server_model(now + 3 * 3600 - 900, now) is None  # stale tick: unreliable
