"""Right-side panel. Phase 1 shows only facts the data layer actually provides.

The AI Analyst sections are placeholders until Phase 3; they never show invented values.
"""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QFrame, QGroupBox, QLabel, QVBoxLayout, QWidget

from xau_analyst.core.models import ConnectionState, SourceKind, SourceStatus, SymbolSpec, Tick
from xau_analyst.data.quality import DataTrust, QualityReport

DASH = "—"


class MarketPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(280)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        ov = QGroupBox("Market overview")
        f = QFormLayout(ov)
        f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.f_source = self._val(f, "Data")
        self.f_conn = self._val(f, "Connection")
        self.f_bid = self._val(f, "Bid")
        self.f_ask = self._val(f, "Ask")
        self.f_spread = self._val(f, "Spread")
        self.f_tick_age = self._val(f, "Last tick")
        self.f_quality = self._val(f, "Data quality")
        self.f_quality.setWordWrap(True)
        lay.addWidget(ov)

        spec = QGroupBox("Contract (from broker)")
        g = QFormLayout(spec)
        self.s_contract = self._val(g, "Contract size")
        self.s_tick = self._val(g, "Tick size / value")
        self.s_volume = self._val(g, "Lot min / step")
        lay.addWidget(spec)

        ai = QGroupBox("AI Analyst")
        a = QVBoxLayout(ai)
        note = QLabel("Multi-timeframe analysis, BUY/SELL cases and trading plans arrive in Phase 3.\n\n"
                      "Market structure, OB, FVG and liquidity arrive in Phase 2.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#787b86")
        a.addWidget(note)
        lay.addWidget(ai)
        lay.addStretch(1)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        lay.addWidget(line)
        footer = QLabel("Analysis only. This app never places trades.")
        footer.setStyleSheet("color:#787b86; font-size:11px")
        lay.addWidget(footer)
        self._digits = 2

    @staticmethod
    def _val(form: QFormLayout, label: str) -> QLabel:
        v = QLabel(DASH)
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow(label, v)
        return v

    def set_status(self, st: SourceStatus) -> None:
        kinds = {SourceKind.LIVE_MT5: "MT5 live", SourceKind.OFFLINE_FILE: "OFFLINE files", SourceKind.SYNTHETIC: "SYNTHETIC test data"}
        self.f_source.setText(kinds[st.kind])
        color = {ConnectionState.CONNECTED: "#26a69a", ConnectionState.CONNECTING: "#ffa726"}.get(st.state, "#ef5350")
        server = st.details.get("server", "") if st.details else ""
        self.f_conn.setText(f"<span style='color:{color}'>{st.state.value}</span>" + (f"<br><small>{server}</small>" if server else ""))
        if not st.kind == SourceKind.LIVE_MT5:
            for w in (self.f_bid, self.f_ask, self.f_spread):
                w.setText(f"{DASH} (no live prices)")
            self.f_tick_age.setText(DASH)
            self.s_contract.setText(f"{DASH} (needs MT5)")
            self.s_tick.setText(DASH)
            self.s_volume.setText(DASH)

    def set_tick(self, tick: Tick | None, spec: SymbolSpec | None, rep: QualityReport) -> None:
        if spec:
            self._digits = spec.digits
            self.s_contract.setText(f"{spec.contract_size:g}")
            self.s_tick.setText(f"{spec.tick_size:g} / {spec.tick_value:g} {spec.currency_profit}")
            self.s_volume.setText(f"{spec.volume_min:g} / {spec.volume_step:g}")
        if tick is None:
            self.f_bid.setText(DASH)
            self.f_ask.setText(DASH)
            self.f_spread.setText(DASH)
        else:
            d = self._digits
            self.f_bid.setText(f"{tick.bid:.{d}f}")
            self.f_ask.setText(f"{tick.ask:.{d}f}")
            pts = f" ({tick.spread / spec.point:.0f} pts)" if spec and spec.point else ""
            self.f_spread.setText(f"{tick.spread:.{d}f}{pts}")
            self.f_tick_age.setText(f"{max(0, time.time() - tick.time):.0f}s ago")
        self.set_quality(rep)

    def set_quality(self, rep: QualityReport | None) -> None:
        if rep is None:
            self.f_quality.setText(DASH)
            return
        color = {DataTrust.OK: "#26a69a", DataTrust.WARNING: "#ffa726", DataTrust.UNRELIABLE: "#ef5350"}[rep.trust]
        text = f"<span style='color:{color}'>{rep.trust.value}</span>"
        if rep.issues:
            text += "<br><small>" + "<br>".join(rep.issues[:4]) + "</small>"
        self.f_quality.setText(text)
