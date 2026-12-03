# Architecture

The full architecture and roadmap (12 sections, risks, phases) lives in the project doc:
https://claude.ai/artifact/EePB5SHSUiJQDCsfccT3r7

Key rules enforced in code:
- All times inside the app are UTC epoch seconds. Broker server time is converted at the data source
  (`core/timezones.py`); the chart shows Thailand time (GMT+7).
- Data sources implement `data/base.py::MarketDataSource`. Only `data/mt5_source.py` imports MetaTrader5.
- Offline data is always labelled OFFLINE or SYNTHETIC in the UI. Offline sources return no ticks and no
  contract specs rather than inventing them.
- No order functions anywhere: `tests/test_no_trading.py` fails the build if one appears.
- UI code never calculates trading values; engines (Phase 2+) are pure functions.
