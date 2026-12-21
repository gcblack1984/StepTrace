"""Finestra principale: contiene dashboard, editor e impostazioni."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox, QStackedWidget

from .. import paths
from ..settings import Settings, save_settings
from ..storage import StoryDocument, StoryFileError
from .common import add_signature
from .dashboard import Dashboard
from .editor import EditorPage
from .player_page import PlayerPage
from .routes_page import RoutesPage
from .settings_page import SettingsPage


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle(paths.APP_NAME)
        ico = paths.assets_dir() / "steptrace.ico"
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))
        self.setMinimumSize(1100, 720)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        add_signature(self)

        self.dashboard = Dashboard(settings)
        self.editor = EditorPage(settings)
        self.settings_page: SettingsPage | None = None
        self.stack.addWidget(self.dashboard)
        self.routes = RoutesPage(self.editor)
        self.player = PlayerPage(self.editor)
        self.stack.addWidget(self.editor)
        self.stack.addWidget(self.routes)
        self.stack.addWidget(self.player)

        self.dashboard.new_story.connect(self.new_story)
        self.dashboard.open_story.connect(self.open_story)
        self.dashboard.open_settings.connect(self.show_settings)
        self.editor.closed.connect(self.show_dashboard)
        self.editor.saved.connect(lambda _: self.dashboard.refresh())
        self.editor.open_routes.connect(self.show_routes)
        self.routes.closed.connect(self.back_to_editor)
        self.routes.save_requested.connect(lambda: self.editor.save())
        self.editor.open_player.connect(self.show_player)
        self.dashboard.play_story.connect(self.play_from_dashboard)
        self.dashboard.play_path.connect(self.play_path)
        self.dashboard.export_path.connect(self.export_path)
        self.dashboard.is_open = self._is_open
        self.player.closed.connect(self.back_to_editor)
        self.player.save_requested.connect(lambda: self.editor.save() and self.player.mark_saved())

    def show_centered(self):
        screen = QGuiApplication.primaryScreen().availableGeometry()
        w, h = min(1440, int(screen.width() * 0.9)), min(900, int(screen.height() * 0.9))
        self.resize(w, h)
        self.move(screen.center().x() - w // 2, screen.center().y() - h // 2)
        self.show()

    # ---- navigazione
    def _is_open(self, path: str) -> bool:
        doc = self.editor.doc
        try:
            return bool(doc and doc.path and Path(doc.path).resolve() == Path(path).resolve())
        except OSError:
            return False

    def show_dashboard(self):
        self.dashboard.refresh()
        self.stack.setCurrentWidget(self.dashboard)

    def new_story(self):
        self.editor.load(StoryDocument())
        self.stack.setCurrentWidget(self.editor)

    def open_story(self, path: str = ""):
        if not path:
            start = str(Path(self.settings.recent_files[0]).parent) if self.settings.recent_files else \
                str(paths.default_stories_dir())
            path, _ = QFileDialog.getOpenFileName(self, "Apri storia", start,
                                                  f"Storie StepTrace (*{paths.STORY_EXT})")
            if not path:
                return False
        try:
            doc = StoryDocument.open(path)
        except StoryFileError as e:
            QMessageBox.critical(self, "Apertura", str(e))
            return False
        if doc.integrity_issues:
            lines = "\n".join(f"- {i.filename}: {i.problem}" for i in doc.integrity_issues)
            QMessageBox.warning(self, "Controllo di integrità",
                                f"Ho aperto la storia, ma il controllo degli hash ha trovato problemi:\n\n{lines}")
        self.settings.add_recent(path)
        save_settings(self.settings)
        self.editor.load(doc)
        self.stack.setCurrentWidget(self.editor)
        return True

    def show_routes(self):
        self.routes.load()
        self.stack.setCurrentWidget(self.routes)

    def show_player(self):
        self.player.load()
        self.stack.setCurrentWidget(self.player)

    def play_from_dashboard(self):
        """Riproduci dalla dashboard: si sceglie la storia e si va diretti al player."""
        before = self.editor.doc
        self.open_story("")
        if self.editor.doc is not before and self.editor.doc and self.editor.doc.story.steps:
            self.show_player()

    def play_path(self, path: str):
        if self.open_story(path) and self.editor.doc.story.steps:
            self.show_player()

    def export_path(self, path: str):
        if self.open_story(path):
            self.editor._export()

    def back_to_editor(self):
        self.editor.refresh_after_routes()
        self.stack.setCurrentWidget(self.editor)

    def show_settings(self):
        if self.settings_page:
            self.stack.removeWidget(self.settings_page)
            self.settings_page.deleteLater()
        self.settings_page = SettingsPage(self.settings)
        self.settings_page.closed.connect(self.show_dashboard)
        self.settings_page.changed.connect(self.dashboard.refresh)
        self.stack.addWidget(self.settings_page)
        self.stack.setCurrentWidget(self.settings_page)

    def closeEvent(self, event):
        current = self.stack.currentWidget()
        if current is self.routes and not self.routes.leave_ok():
            event.ignore()
            return
        if current in (self.editor, self.routes, self.player) and not self.editor.maybe_leave():
            event.ignore()
            return
        self.editor.close_document()
        save_settings(self.settings)
        event.accept()
