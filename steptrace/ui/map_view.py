"""Vista mappa integrata (Leaflet dentro QWebEngineView) e ponte verso Python."""
from __future__ import annotations

import json
from typing import Optional

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from .. import paths


class _Bridge(QObject):
    ready = Signal()
    point = Signal(str, dict)
    area = Signal(list)
    step_clicked = Signal(str)
    segment_clicked = Signal(str)
    draft = Signal(list)

    @Slot()
    def onReady(self):
        self.ready.emit()

    @Slot(str, str)
    def onPoint(self, purpose: str, pos_json: str):
        self.point.emit(purpose, json.loads(pos_json))

    @Slot(str)
    def onArea(self, bounds_json: str):
        self.area.emit(json.loads(bounds_json))

    @Slot(str)
    def onStepClicked(self, step_id: str):
        self.step_clicked.emit(step_id)

    @Slot(str)
    def onSegmentClicked(self, step_id: str):
        self.segment_clicked.emit(step_id)

    @Slot(str)
    def onDraft(self, points_json: str):
        self.draft.emit(json.loads(points_json))


class _Page(QWebEnginePage):
    """Apre i link esterni (attribuzione OSM) nel browser invece che nella mappa."""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class MapView(QWebEngineView):
    point_picked = Signal(str, dict)       # scopo, posizione
    area_selected = Signal(list)
    step_clicked = Signal(str)
    segment_clicked = Signal(str)
    draft_changed = Signal(list)          # punti intermedi del tratto in modifica
    map_ready = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ready = False
        self._queue: list[str] = []
        page = _Page(self)
        self.setPage(page)
        s = page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        self._bridge = _Bridge()
        self._bridge.ready.connect(self._on_ready)
        self._bridge.point.connect(self.point_picked)
        self._bridge.area.connect(self.area_selected)
        self._bridge.step_clicked.connect(self.step_clicked)
        self._bridge.segment_clicked.connect(self.segment_clicked)
        self._bridge.draft.connect(self.draft_changed)
        self._channel = QWebChannel(page)
        self._channel.registerObject("bridge", self._bridge)
        page.setWebChannel(self._channel)
        self.setUrl(QUrl.fromLocalFile(str(paths.web_dir() / "map.html")))

    def _on_ready(self):
        self._ready = True
        for js in self._queue:
            self.page().runJavaScript(js)
        self._queue.clear()
        self.map_ready.emit()

    def _call(self, fn: str, *args):
        js = f"window.ST && ST.{fn}({', '.join(json.dumps(a) for a in args)});"
        if self._ready:
            self.page().runJavaScript(js)
        else:
            self._queue.append(js)

    # ---- comandi
    def configure(self, tile_url: str, attribution: str = "© OpenStreetMap"):
        self._call("configure", json.dumps({"tileUrl": tile_url, "attribution": attribution}))

    def set_scene(self, scene: dict):
        self._call("setScene", json.dumps(scene))

    def start_pick(self, purpose: str):
        self._call("startPick", purpose)

    def start_area(self):
        self._call("startArea")

    def show_picked(self, pos: Optional[dict]):
        if pos:
            self._call("showPicked", json.dumps(pos))
        else:
            self._call("clearPicked")

    def center_on(self, lat: float, lng: float, zoom: int = 16):
        self._call("search", lat, lng, zoom)

    # ---- modifica dei tratti
    def edit_segment(self, start: dict, end: dict, points: list[dict], color: str, tool: str = "points",
                     focus: bool = True):
        self._call("editSegment", json.dumps({"start": start, "end": end, "points": points, "color": color,
                                              "tool": tool, "focus": focus}))

    def set_tool(self, tool: str):
        self._call("setTool", tool)

    def undo_point(self):
        self._call("undoPoint")

    def set_draft(self, points: list[dict]):
        self._call("setDraft", json.dumps(points))

    def end_edit(self):
        self._call("endEdit")
