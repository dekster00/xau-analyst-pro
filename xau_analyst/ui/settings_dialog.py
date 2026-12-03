"""Settings dialog (Phase 1: data source and chart basics)."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from xau_analyst.config import Settings


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)
        s = settings
        lay = QVBoxLayout(self)

        src = QGroupBox("Data source")
        f = QFormLayout(src)
        self.source = QComboBox()
        self.source.addItem("MetaTrader 5 (live, Windows)", "mt5")
        self.source.addItem("Offline CSV folder (not live)", "offline")
        self.source.setCurrentIndex(0 if s.data_source == "mt5" else 1)
        f.addRow("Source", self.source)

        self.terminal = QLineEdit(s.mt5_terminal_path)
        self.terminal.setPlaceholderText("Optional, e.g. C:\\Program Files\\MetaTrader 5\\terminal64.exe")
        f.addRow("MT5 terminal", self._with_browse(self.terminal, file=True))

        self.folder = QLineEdit(s.offline_folder)
        self.folder.setPlaceholderText("Folder with XAUUSD_M1.csv, XAUUSD_M5.csv, …")
        f.addRow("Offline folder", self._with_browse(self.folder, file=False))

        self.symbol = QLineEdit(s.symbol)
        f.addRow("Broker gold symbol", self.symbol)
        f.addRow("", QLabel("<small>Your broker's exact name, e.g. XAUUSD, XAUUSD.m, GOLD</small>"))

        self.tz_mode = QComboBox()
        self.tz_mode.addItem("Auto-detect from live ticks", "auto")
        self.tz_mode.addItem("New York close (GMT+2 / GMT+3 in US summer)", "ny_close")
        self.tz_mode.addItem("Fixed offset", "fixed")
        self.tz_mode.setCurrentIndex(["auto", "ny_close", "fixed"].index(s.server_time_mode))
        f.addRow("Broker server time", self.tz_mode)
        self.tz_offset = QDoubleSpinBox()
        self.tz_offset.setRange(-12, 14)
        self.tz_offset.setSingleStep(0.5)
        self.tz_offset.setValue(s.server_fixed_offset_hours)
        self.tz_offset.setPrefix("GMT ")
        f.addRow("Fixed offset", self.tz_offset)
        lay.addWidget(src)

        ch = QGroupBox("Chart")
        g = QFormLayout(ch)
        self.initial = QSpinBox()
        self.initial.setRange(200, 50000)
        self.initial.setValue(s.initial_bars)
        g.addRow("Bars to load", self.initial)
        self.poll = QSpinBox()
        self.poll.setRange(100, 5000)
        self.poll.setSuffix(" ms")
        self.poll.setValue(s.poll_interval_ms)
        g.addRow("Live update interval", self.poll)
        lay.addWidget(ch)

        lay.addWidget(QLabel("<small>Indicator, AI, alert and risk settings arrive in later phases.</small>"))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._base = s

    def _with_browse(self, edit: QLineEdit, file: bool) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit)
        b = QPushButton("Browse…")

        def pick():
            if file:
                path, _ = QFileDialog.getOpenFileName(self, "MT5 terminal", "", "terminal64.exe (terminal64.exe);;All files (*)")
            else:
                path = QFileDialog.getExistingDirectory(self, "Offline data folder")
            if path:
                edit.setText(path)

        b.clicked.connect(pick)
        h.addWidget(b)
        return w

    def result_settings(self) -> Settings:
        d = self._base.to_dict()
        d.update(
            data_source=self.source.currentData(),
            mt5_terminal_path=self.terminal.text().strip(),
            offline_folder=self.folder.text().strip(),
            symbol=self.symbol.text().strip() or "XAUUSD",
            server_time_mode=self.tz_mode.currentData(),
            server_fixed_offset_hours=self.tz_offset.value(),
            initial_bars=self.initial.value(),
            poll_interval_ms=self.poll.value(),
        )
        return Settings.from_dict(d)
