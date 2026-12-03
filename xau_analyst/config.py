"""Application paths and settings."""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import asdict, dataclass, fields
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "XAU Analyst Pro"
APP_VERSION = "0.1.0"  # Phase 1


def app_data_dir() -> Path:
    override = os.environ.get("XAU_ANALYST_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "XAUAnalystPro"
    return Path.home() / ".xau_analyst_pro"


@dataclass
class Settings:
    data_source: str = "mt5" if sys.platform == "win32" else "offline"  # "mt5" | "offline"
    mt5_terminal_path: str = ""
    server_time_mode: str = "auto"  # "auto" | "ny_close" | "fixed"
    server_fixed_offset_hours: float = 2.0
    offline_folder: str = ""
    symbol: str = "XAUUSD"  # broker's name for gold, e.g. XAUUSD, XAUUSD.m, GOLD
    timeframe: str = "M15"
    chart_type: str = "candles"
    initial_bars: int = 1500
    history_page_bars: int = 1000
    poll_interval_ms: int = 250
    stale_tick_seconds: int = 60

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})

    def to_dict(self) -> dict:
        return asdict(self)


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(log_dir / "xau_analyst.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.handlers[:] = [fh, sh]
