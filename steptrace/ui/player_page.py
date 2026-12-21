"""Schermata Riproduci: il player web con la mappa e la finestra dei file dei segnaposti."""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import paths, playback
from .common import TopBar, page_widget
from .map_view import _Page
from .marker_dialog import MarkerDialog


class _Bridge(QObject):
    ready = Signal()
    marker = Signal(str)
    annotations = Signal(list)

    @Slot()
    def onReady(self):
        self.ready.emit()

    @Slot(str)
    def openMarker(self, step_id: str):
        self.marker.emit(step_id)

    @Slot(str)
    def annotationsChanged(self, data: str):
        self.annotations.emit(json.loads(data))


class PlayerPage(QWidget):
    closed = Signal()
    save_requested = Signal()

    def __init__(self, editor, parent=None, read_only: bool = False):
        super().__init__(parent)
        self.editor = editor            # EditorPage oppure StoryHost (player esportato)
        self.read_only = read_only
        self._ready = False
        self._pending: str | None = None
        root = page_widget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.bar = TopBar("Riproduci", "", "Torna alla storia")
        self.bar.back.clicked.connect(self._back)
        self.save_btn = self.bar.add_button("Salva storia", primary=True,
                                            tooltip="Salva anche i testi e le icone messi sulla mappa")
        self.save_btn.clicked.connect(self.save_requested)
        if read_only:
            self.save_btn.hide()
            self.bar.back.hide()
        lay.addWidget(self.bar)

        self.view = QWebEngineView()
        page = _Page(self.view)
        self.view.setPage(page)
        s = page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self.bridge = _Bridge()
        self.bridge.ready.connect(self._on_ready)
        self.bridge.marker.connect(self._open_marker)
        self.bridge.annotations.connect(self._annotations_changed)
        self.channel = QWebChannel(page)
        self.channel.registerObject("bridge", self.bridge)
        page.setWebChannel(self.channel)
        self.view.setUrl(QUrl.fromLocalFile(str(paths.web_dir() / "player.html")))
        lay.addWidget(self.view, 1)
        self.dialog = MarkerDialog(self)
        self.dialog.resume_requested.connect(lambda: self._js("PLAYER.resume()"))

    # ---- caricamento
    def _js(self, code: str):
        self.view.page().runJavaScript(code)

    def _on_ready(self):
        self._ready = True
        if self._pending:
            self._js(self._pending)
            self._pending = None

    def build_data(self) -> dict:
        doc, settings = self.editor.doc, self.editor.settings
        tracks = {}
        for p in doc.story.pawns:
            pts = self.editor.track_for(p.id)
            if pts:
                tracks[p.id] = pts
        plan = self.editor.plan_info()
        icon_url = getattr(self.editor, "icon_url", None) or (lambda name: (paths.icons_dir() / name).as_uri())
        return playback.build_playback(doc.story, settings, tracks, plan, icon_url=icon_url)

    def load(self):
        doc = self.editor.doc
        self.bar.subtitle.setText(doc.story.title or "Storia senza titolo")
        self.bar.subtitle.setVisible(True)
        data = self.build_data()
        cfg = {"tileUrl": self.editor.settings.tile_template(), "attribution": "© OpenStreetMap",
               "readOnly": self.read_only}
        code = f"PLAYER.load({json.dumps(json.dumps(data))}, {json.dumps(json.dumps(cfg))})"
        if self._ready:
            self._js(code)
        else:
            self._pending = code

    # ---- eventi dal player
    def _open_marker(self, step_id: str):
        story = self.editor.doc.story
        st = story.step(step_id)
        if not st or not st.marker:
            return
        mt = self.editor.settings.marker_type(st.marker.type_id)
        pawn = story.pawn(st.pawn_id)
        data = self.build_data()
        m = next((x for x in data["markers"] if x["stepId"] == step_id), None)
        files = m["files"] if m else []
        file_paths = {f["id"]: str(self.editor.doc.attachment_path(f["id"])) for f in files}
        head = f"Animazione in pausa · {st.time[11:19]} · {pawn.name if pawn else ''}"
        self.dialog.show_marker(head, mt.name if mt else "Segnaposto", st.marker.info, files, file_paths)

    def _annotations_changed(self, items: list):
        if self.read_only:
            return
        playback.annotations_from_js(self.editor.doc.story, items)
        self.editor.doc.dirty = True
        self.bar.title.setText("Riproduci · testi e icone da salvare")

    def mark_saved(self):
        self.bar.title.setText("Riproduci")

    def _back(self):
        self._js("PLAYER.pause()")
        self.dialog.hide()
        self.closed.emit()
