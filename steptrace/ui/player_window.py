"""Finestra del player esportato: riproduce soltanto la storia della sua cartella."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QMainWindow

from .. import paths
from ..settings import Settings
from ..storage import StoryDocument
from .common import add_signature
from .host import StoryHost
from .player_page import PlayerPage


class PlayerWindow(QMainWindow):
    def __init__(self, doc: StoryDocument, settings: Settings, icons_dir: Path):
        super().__init__()
        self.doc = doc
        self.setWindowTitle(f"{doc.story.title or 'Storia'} · StepTrace Player")
        ico = paths.assets_dir() / "steptrace.ico"
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))
        self.setMinimumSize(1000, 680)
        self.host = StoryHost(doc, settings, icons_dir)
        self.page = PlayerPage(self.host, read_only=True)
        self.page.bar.title.setText("StepTrace Player")
        self.setCentralWidget(self.page)
        add_signature(self)

    def show_centered(self):
        screen = QGuiApplication.primaryScreen().availableGeometry()
        w, h = min(1440, int(screen.width() * 0.92)), min(900, int(screen.height() * 0.92))
        self.resize(w, h)
        self.move(screen.center().x() - w // 2, screen.center().y() - h // 2)
        self.show()
        self.page.load()

    def closeEvent(self, e):
        self.page.dialog.close()
        self.doc.close()
        super().closeEvent(e)
