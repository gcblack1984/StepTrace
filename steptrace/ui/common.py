"""Pezzi di interfaccia riusati da più pagine."""
from __future__ import annotations

from .. import paths
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .style import svg_icon

BACK_ICON = "M15 6l-6 6 6 6"


def fmt_dt(iso: str) -> str:
    """2026-03-12T08:05:00 -> 12/03/2026 08:05:00"""
    if not iso or "T" not in iso:
        return iso or ""
    d, t = iso.split("T", 1)
    y, m, g = d.split("-")
    return f"{g}/{m}/{y} {t[:8]}"


class TopBar(QFrame):
    """Barra scura in alto con pulsante indietro, titolo e azioni a destra."""

    def __init__(self, title: str, subtitle: str = "", back_text: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("topbar")
        self.setFixedHeight(56)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(12)
        self.back = None
        if back_text:
            self.back = QPushButton(svg_icon(BACK_ICON, "#F3F4F1", 18), back_text)
            self.back.setStyleSheet("border: none; padding: 6px 4px;")
            self.back.setCursor(Qt.CursorShape.PointingHandCursor)
            lay.addWidget(self.back)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = QLabel(title)
        self.title.setStyleSheet("font-weight: 600; font-size: 11pt;")
        col.addWidget(self.title)
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName("subtle")
        self.subtitle.setVisible(bool(subtitle))
        col.addWidget(self.subtitle)
        lay.addLayout(col)
        lay.addStretch(1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def add_button(self, text: str, primary: bool = False, tooltip: str = "") -> QPushButton:
        b = QPushButton(text)
        if primary:
            b.setObjectName("primary")
        if tooltip:
            b.setToolTip(tooltip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.actions.addWidget(b)
        return b


def page_widget() -> QWidget:
    w = QWidget()
    w.setObjectName("page")
    w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    return w


def muted(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    return lbl

def add_signature(window) -> None:
    """Barra di stato con nome del programma, versione e autore, sempre visibile."""
    from PySide6.QtWidgets import QLabel
    bar = window.statusBar()
    bar.setSizeGripEnabled(False)
    bar.setStyleSheet("QStatusBar{background:#16191D;color:#A9B0B8;border-top:1px solid #2A2F36}"
                      "QStatusBar::item{border:none}")
    label = QLabel(f"{paths.APP_NAME} {paths.APP_VERSION}  ·  {paths.APP_AUTHOR}")
    label.setStyleSheet("color:#C9CDD2;padding:2px 10px;font-size:11px")
    bar.addPermanentWidget(label)
