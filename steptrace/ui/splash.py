"""Splash di avvio: almeno 3 secondi, con barra di caricamento e passi reali."""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from .. import paths
from ..settings import Settings, load_settings
from .style import ACCENT_LIGHT, draw_logo


class Splash(QWidget):
    done = Signal(object)   # Settings

    def __init__(self, min_seconds: float = 3.0, loader=None, subtitle: str = ""):
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(560, 300)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.min_seconds = min_seconds
        self.progress = 0.0
        self.status = "Avvio"
        self.settings: Settings | None = None
        self._tasks = [
            ("Lettura impostazioni", self._load_settings),
            ("Controllo dei file della mappa", self._check_web),
            ("Controllo delle storie recenti", self._check_recent),
            ("Preparazione delle icone", lambda: None),
        ]
        self._i = 0
        self._t0 = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.problems: list[str] = []
        self._loader = loader or load_settings
        self.subtitle = subtitle or "Ricostruzione di spostamenti ed eventi su mappa"

    def start(self):
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.center() - self.rect().center())
        self.show()
        self._t0 = time.monotonic()
        self._timer.start(30)

    # ---- passi di caricamento
    def _load_settings(self):
        self.settings = self._loader()
        self.min_seconds = max(3.0, float(self.settings.splash_seconds or 3.0))

    def _check_web(self):
        for f in ("map.html", "map.js", "vendor/leaflet/leaflet.js"):
            if not (paths.web_dir() / f).is_file():
                self.problems.append(f"Manca il file {f}: la mappa non funzionerà.")

    def _check_recent(self):
        from pathlib import Path
        s = self.settings
        if s:
            s.recent_files = [r for r in s.recent_files if Path(r).is_file()]

    def _tick(self):
        elapsed = time.monotonic() - self._t0
        if self._i < len(self._tasks):
            name, fn = self._tasks[self._i]
            self.status = name
            fn()
            self._i += 1
        task_share = self._i / len(self._tasks)
        time_share = min(1.0, elapsed / self.min_seconds)
        self.progress = min(task_share, time_share)
        if self.progress >= 1.0:
            self.status = "Pronto"
            self._timer.stop()
            self.update()
            QTimer.singleShot(150, self._finish)
        self.update()

    def _finish(self):
        self.done.emit(self.settings)
        self.close()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#16191D"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(self.rect()), 14, 14)
        draw_logo(p, 44, 60, 64)
        p.setPen(QColor("#F3F4F1"))
        p.setFont(QFont("Segoe UI", 24, QFont.Weight.Bold))
        p.drawText(QRectF(124, 58, 400, 40), Qt.AlignmentFlag.AlignVCenter, paths.APP_NAME)
        p.setPen(QColor("#A9B0B8"))
        p.setFont(QFont("Segoe UI", 10))
        p.drawText(QRectF(124, 96, 400, 24), Qt.AlignmentFlag.AlignVCenter,
                   self.subtitle)
        p.setPen(QColor("#D7DBDF"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        p.drawText(QRectF(124, 122, 400, 22), Qt.AlignmentFlag.AlignVCenter,
                   f"di {paths.APP_AUTHOR} · versione {paths.APP_VERSION}")
        # barra
        bar = QRectF(44, 190, 472, 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2A2F36"))
        p.drawRoundedRect(bar, 4, 4)
        p.setBrush(QColor(ACCENT_LIGHT))
        p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * self.progress, bar.height()), 4, 4)
        p.setPen(QColor("#A9B0B8"))
        p.setFont(QFont("Consolas", 9))
        p.drawText(QRectF(44, 206, 380, 20), Qt.AlignmentFlag.AlignLeft, self.status)
        p.drawText(QRectF(416, 206, 100, 20), Qt.AlignmentFlag.AlignRight, f"{int(self.progress * 100)} %")
        p.setPen(QColor("#7D858E"))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QRectF(44, 258, 236, 20), Qt.AlignmentFlag.AlignLeft, f"Versione {paths.APP_VERSION}")
        p.drawText(QRectF(280, 258, 236, 20), Qt.AlignmentFlag.AlignRight, f"Autore: {paths.APP_AUTHOR}")
        p.end()
