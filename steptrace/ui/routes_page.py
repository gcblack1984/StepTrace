"""Schermata Disegna percorsi: si sceglie un tratto e si traccia la strada sulla mappa."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget)

from .. import routes
from ..model import BG_PLAN, Position, Step
from ..scene import pawn_color
from ..settings import CATEGORY_PERSON
from .common import TopBar, muted, page_widget
from .map_view import MapView
from .style import color_dot

STATUS_COLORS = {
    routes.ST_DRAWN: ("#E3F1EF", "#0B5A53"),
    routes.ST_STRAIGHT: ("#E3F1EF", "#0B5A53"),
    routes.ST_GPS: ("#FBEAE1", "#8A2E08"),
    routes.ST_GPS_EMPTY: ("#FEF3C7", "#78350F"),
    routes.ST_JUMP: ("#ECEEEA", "#3D434A"),
    routes.ST_HOOK: ("#FBEAE1", "#8A2E08"),
}


def _pos_dict(p: Position) -> dict:
    return {k: v for k, v in vars(p).items() if v is not None}


class RoutesPage(QWidget):
    closed = Signal()
    save_requested = Signal()

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor               # EditorPage: documento, impostazioni, tracciati, sfondo
        self.pawn_id: Optional[str] = None
        self.sel_step_id: Optional[str] = None
        self.draft: Optional[list[dict]] = None      # punti in modifica non ancora confermati
        self._suppress_draft = False

        root = page_widget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.bar = TopBar("Disegna percorsi", "", "Torna alla storia")
        self.bar.back.clicked.connect(self._back)
        save = self.bar.add_button("Salva storia", primary=True)
        save.clicked.connect(self._save)
        lay.addWidget(self.bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split, 1)

        # ---- colonna sinistra
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(16, 16, 8, 16)
        lv.setSpacing(10)
        lv.addWidget(muted("Scegli un tratto e traccia sulla mappa la strada percorsa tra i due step. "
                           "Un tratto senza percorso si riproduce come salto."))
        self.pawn_combo = QComboBox()
        self.pawn_combo.currentIndexChanged.connect(self._pawn_changed)
        lv.addWidget(self.pawn_combo)
        self.all_gps_btn = QPushButton("Tutti i tratti di questa pedina dal GPS")
        self.all_gps_btn.clicked.connect(self._all_from_gps)
        lv.addWidget(self.all_gps_btn)
        self.seg_list = QListWidget()
        self.seg_list.setObjectName("segments")
        self.seg_list.setWordWrap(True)
        self.seg_list.setSpacing(3)
        self.seg_list.currentRowChanged.connect(self._segment_changed)
        lv.addWidget(self.seg_list, 1)
        self.summary = muted("")
        lv.addWidget(self.summary)
        left.setMinimumWidth(320)
        split.addWidget(left)

        # ---- colonna destra
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 12, 16, 16)
        rv.setSpacing(8)
        tools = QHBoxLayout()
        tools.setSpacing(6)
        self.tool_points = QPushButton("Per punti")
        self.tool_free = QPushButton("Mano libera")
        grp = QButtonGroup(self)
        for b, tool in ((self.tool_points, "points"), (self.tool_free, "free")):
            b.setCheckable(True)
            grp.addButton(b)
            b.clicked.connect(lambda _=False, t=tool: self._set_tool(t))
            tools.addWidget(b)
        self.tool_points.setChecked(True)
        self.tool_points.setStyleSheet("QPushButton:checked { background: #0E6E66; color: white; border: none; }")
        self.tool_free.setStyleSheet("QPushButton:checked { background: #0E6E66; color: white; border: none; }")
        self.undo_btn = QPushButton("Annulla punto")
        self.undo_btn.setToolTip("Toglie l'ultimo punto (Ctrl+Z)")
        self.undo_btn.clicked.connect(lambda: self.map.undo_point())
        self.straight_btn = QPushButton("Linea retta")
        self.straight_btn.clicked.connect(self._straight)
        self.gps_btn = QPushButton("Dal GPS")
        self.gps_btn.setToolTip("Il tratto segue i punti del tracciato GPS della pedina")
        self.gps_btn.clicked.connect(self._from_gps)
        self.gps_edit_btn = QPushButton("Ritocca il GPS")
        self.gps_edit_btn.setToolTip("Copia i punti GPS del tratto, semplificati, per correggerli a mano")
        self.gps_edit_btn.clicked.connect(self._gps_to_draft)
        self.jump_btn = QPushButton("Salto")
        self.jump_btn.setToolTip("Toglie il percorso: la pedina salta allo step successivo")
        self.jump_btn.clicked.connect(self._jump)
        for b in (self.undo_btn, self.straight_btn, self.gps_btn, self.gps_edit_btn, self.jump_btn):
            tools.addWidget(b)
        tools.addStretch(1)
        self.discard_btn = QPushButton("Annulla modifiche")
        self.discard_btn.clicked.connect(self._discard)
        self.confirm_btn = QPushButton("Conferma percorso")
        self.confirm_btn.setObjectName("primary")
        self.confirm_btn.setToolTip("Salva nel tratto i punti disegnati (Invio)")
        self.confirm_btn.clicked.connect(self._confirm)
        tools.addWidget(self.discard_btn)
        tools.addWidget(self.confirm_btn)
        rv.addLayout(tools)
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        rv.addWidget(self.hint)
        self.map = MapView()
        self.map.draft_changed.connect(self._on_draft)
        self.map.segment_clicked.connect(self._select_by_step)
        rv.addWidget(self.map, 1)
        split.addWidget(right)
        split.setSizes([360, 1000])

        QShortcut(QKeySequence.StandardKey.Undo, self, activated=lambda: self.map.undo_point())
        QShortcut(QKeySequence(Qt.Key.Key_Return), self, activated=self._confirm)
        QShortcut(QKeySequence(Qt.Key.Key_Enter), self, activated=self._confirm)

    def _set_tool(self, tool: str):
        self.map.set_tool(tool)
        info = self._current()
        if info and info.editable:
            self._set_hint(info)

    # ================= dati comodi
    @property
    def doc(self):
        return self.editor.doc

    @property
    def story(self):
        return self.editor.doc.story

    def _plan(self) -> bool:
        return self.story.background.kind == BG_PLAN

    def _track(self):
        return self.editor.track_for(self.pawn_id) if self.pawn_id else None

    def _segments(self) -> list[routes.SegmentInfo]:
        return routes.segments_of(self.story, self.pawn_id, self._track()) if self.pawn_id else []

    def _current(self) -> Optional[routes.SegmentInfo]:
        return next((s for s in self._segments() if s.start.id == self.sel_step_id), None)

    # ================= caricamento
    def load(self):
        s = self.story
        self.bar.subtitle.setText(s.title or "Storia senza titolo")
        self.bar.subtitle.setVisible(True)
        self.map.configure(self.editor.settings.tile_template())
        self.pawn_combo.blockSignals(True)
        self.pawn_combo.clear()
        for p in s.pawns:
            n = len(s.steps_of(p.id))
            self.pawn_combo.addItem(color_dot(pawn_color(s, self.editor.settings, p.id), 12),
                                    f"{p.name} ({max(0, n - 1)} tratti)", p.id)
        self.pawn_combo.blockSignals(False)
        first = next((i for i, p in enumerate(s.pawns) if len(s.steps_of(p.id)) >= 2), 0)
        self.pawn_combo.setCurrentIndex(first)
        self._pawn_changed(fit=True)

    def _pawn_changed(self, *_, fit: bool = False):
        if not self._leave_draft():
            self.pawn_combo.blockSignals(True)
            self.pawn_combo.setCurrentIndex(max(0, self.pawn_combo.findData(self.pawn_id)))
            self.pawn_combo.blockSignals(False)
            return
        self.pawn_id = self.pawn_combo.currentData()
        self.sel_step_id = None
        segs = self._segments()
        self._fill_list(segs)
        has_gps = bool(self._track())
        self.all_gps_btn.setVisible(has_gps)
        if segs:
            first_todo = next((i for i, x in enumerate(segs) if x.status == routes.ST_JUMP), 0)
            self.seg_list.setCurrentRow(first_todo)
        else:
            self.map.end_edit()
            self._refresh_scene(fit=True)
            self._update_tools(None)
            self.hint.setText("Questa pedina ha meno di due step: non ci sono tratti da disegnare.")

    def _speed_text(self, info: routes.SegmentInfo) -> tuple[str, bool]:
        v = routes.speed_kmh(self.story, info.start, info.end, self._track())
        if v is None:
            return "", False
        pawn = self.story.pawn(self.pawn_id)
        t = self.editor.settings.pawn_type(pawn.type_id) if pawn else None
        limit = 15 if t and t.category == CATEGORY_PERSON else 200
        return f"{v:.1f} km/h di media".replace(".", ","), v > limit

    def _fill_list(self, segs: list[routes.SegmentInfo]):
        self.seg_list.blockSignals(True)
        self.seg_list.clear()
        order = {st.id: n for n, st in enumerate(self.story.sorted_steps(), start=1)}
        done = 0
        for info in segs:
            speed, too_fast = self._speed_text(info)
            lines = [f"Step {order[info.start.id]} → {order[info.end.id]}    {info.start.time[11:16]} – {info.end.time[11:16]}",
                     f"{info.status} · {info.note}"]
            if speed:
                lines.append(speed + ("  (alta per questa pedina, controlla orari o percorso)" if too_fast else ""))
            it = QListWidgetItem("\n".join(lines))
            it.setData(Qt.ItemDataRole.UserRole, info.start.id)
            bg, fg = STATUS_COLORS.get(info.status, ("#FFFFFF", "#16191D"))
            it.setBackground(QColor(bg))
            it.setForeground(QColor("#B42318" if too_fast else fg))
            self.seg_list.addItem(it)
            if info.status not in (routes.ST_JUMP, routes.ST_GPS_EMPTY):
                done += 1
        self.seg_list.blockSignals(False)
        self.summary.setText(f"{done} tratti su {len(segs)} hanno un percorso." if segs else "")
        if self.sel_step_id:
            for r in range(self.seg_list.count()):
                if self.seg_list.item(r).data(Qt.ItemDataRole.UserRole) == self.sel_step_id:
                    self.seg_list.blockSignals(True)
                    self.seg_list.setCurrentRow(r)
                    self.seg_list.blockSignals(False)

    # ================= selezione del tratto
    def _segment_changed(self, row: int):
        if row < 0:
            return
        step_id = self.seg_list.item(row).data(Qt.ItemDataRole.UserRole)
        if step_id == self.sel_step_id:
            return
        if not self._leave_draft():
            self._fill_list(self._segments())
            return
        self.sel_step_id = step_id
        self._start_edit(focus=True)

    def _select_by_step(self, step_id: str):
        st = self.story.step(step_id)
        if not st:
            return
        if st.pawn_id != self.pawn_id:
            self.pawn_combo.setCurrentIndex(self.pawn_combo.findData(st.pawn_id))
        for r in range(self.seg_list.count()):
            if self.seg_list.item(r).data(Qt.ItemDataRole.UserRole) == step_id:
                self.seg_list.setCurrentRow(r)

    def _start_edit(self, focus: bool = False):
        info = self._current()
        self.draft = None
        self._update_tools(info)
        if not info or not info.editable:
            self.map.end_edit()
            self._refresh_scene()
            if info:
                self.hint.setText(f"In questo tratto la pedina è agganciata e {info.note}. "
                                  "Per cambiarlo modifica l'aggancio nello step.")
            return
        a, b = info.start, info.end
        pts = []
        if info.status in (routes.ST_DRAWN,):
            pts = [self._pt(p) for p in a.segment.points]
        color = pawn_color(self.story, self.editor.settings, self.pawn_id)
        self._suppress_draft = True
        self._refresh_scene(editing=True)
        self.map.edit_segment(_pos_dict(a.position), _pos_dict(b.position), pts, color,
                              "free" if self.tool_free.isChecked() else "points", focus)
        self._suppress_draft = False
        self._set_hint(info)

    def _set_hint(self, info: routes.SegmentInfo):
        base = {
            routes.ST_JUMP: "Tratto senza percorso. ",
            routes.ST_STRAIGHT: "Il tratto è una linea retta. ",
            routes.ST_DRAWN: "Percorso disegnato: trascina i quadratini per spostarli, doppio clic per toglierli, "
                             "clic sulla linea per aggiungere un punto in mezzo. ",
            routes.ST_GPS: "Il tratto segue il tracciato GPS. Se disegni e confermi, il disegno lo sostituisce. ",
            routes.ST_GPS_EMPTY: "Il tracciato GPS non ha punti tra questi due orari. ",
        }.get(info.status, "")
        tool = ("Con Mano libera tieni premuto il tasto sinistro e trascina."
                if self.tool_free.isChecked() else "Con Per punti ogni clic sulla mappa aggiunge un punto.")
        self.hint.setText(base + tool + " Invio conferma, Ctrl+Z toglie l'ultimo punto.")

    def _update_tools(self, info: Optional[routes.SegmentInfo]):
        editable = bool(info and info.editable)
        has_track = bool(self._track())
        for b in (self.tool_points, self.tool_free, self.undo_btn, self.straight_btn, self.jump_btn):
            b.setEnabled(editable)
        self.gps_btn.setEnabled(editable and has_track)
        self.gps_edit_btn.setEnabled(editable and has_track and info.status == routes.ST_GPS)
        self.gps_btn.setVisible(has_track)
        self.gps_edit_btn.setVisible(has_track)
        self._update_pending()

    def _update_pending(self):
        pending = self.draft is not None
        self.confirm_btn.setEnabled(pending)
        self.discard_btn.setEnabled(pending)
        self.bar.title.setText("Disegna percorsi" + (" · modifiche da confermare" if pending else ""))

    # ================= scena
    def _refresh_scene(self, fit: bool = False, editing: bool = False):
        hidden = self.sel_step_id if editing else None
        self.map.set_scene(self.editor.scene_dict(fit, selected_step=None, focus_pawn_id=self.pawn_id,
                                                  selected_segment=self.sel_step_id, hidden_segment=hidden))

    # ================= conversione coordinate
    def _pt(self, p: list[float]) -> dict:
        return {"x": p[0], "y": p[1]} if self._plan() else {"lat": p[0], "lng": p[1]}

    def _raw(self, d: dict) -> list[float]:
        return [d["x"], d["y"]] if self._plan() else [d["lat"], d["lng"]]

    # ================= azioni
    def _on_draft(self, points: list):
        if self._suppress_draft or not self.sel_step_id:
            return
        self.draft = points
        self._update_pending()

    def _apply(self, fn, refocus: bool = False):
        info = self._current()
        if not info or not info.editable:
            return
        fn(info.start, info)
        self.doc.dirty = True
        self.draft = None
        self._fill_list(self._segments())
        self._start_edit(focus=refocus)

    def _confirm(self):
        if self.draft is None:
            return
        pts = [self._raw(d) for d in self.draft]
        self._apply(lambda st, _: routes.set_drawn(st, pts))

    def _straight(self):
        self._apply(lambda st, _: routes.set_drawn(st, []))

    def _jump(self):
        self._apply(lambda st, _: routes.set_jump(st))

    def _from_gps(self):
        self._apply(lambda st, _: routes.set_gps(st))

    def _gps_to_draft(self):
        info = self._current()
        track = self._track()
        if not info or not track:
            return
        pts = routes.gps_as_drawn_points(self.story, info.start, info.end, track)
        self.map.set_draft([self._pt(p) for p in pts])
        self.hint.setText(f"Copiati {len(pts)} punti dal GPS. Correggili e premi Conferma percorso.")

    def _all_from_gps(self):
        if not self._leave_draft():
            return
        segs = [s for s in self._segments() if s.editable]
        if QMessageBox.question(self, "Percorsi dal GPS",
                                f"Impostare tutti i {len(segs)} tratti di questa pedina sul tracciato GPS? "
                                "I percorsi disegnati a mano verranno sostituiti.") != QMessageBox.StandardButton.Yes:
            return
        for info in segs:
            routes.set_gps(info.start)
        self.doc.dirty = True
        self._fill_list(self._segments())
        self._start_edit()

    def _discard(self):
        self.draft = None
        self._start_edit()

    def _leave_draft(self) -> bool:
        """Chiede cosa fare del disegno non confermato. False se l'utente annulla."""
        if self.draft is None:
            return True
        box = QMessageBox(QMessageBox.Icon.Question, "Percorso non confermato",
                          "Hai disegnato un percorso senza confermarlo. Vuoi tenerlo?", parent=self)
        keep = box.addButton("Conferma", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Scarta", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("Annulla", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == cancel:
            return False
        if box.clickedButton() == keep:
            info = self._current()
            if info:
                routes.set_drawn(info.start, [self._raw(d) for d in self.draft])
                self.doc.dirty = True
        self.draft = None
        return True

    def _save(self):
        if self._leave_draft():
            self.save_requested.emit()
            self._fill_list(self._segments())
            self._start_edit()

    def _back(self):
        if self._leave_draft():
            self.map.end_edit()
            self.closed.emit()

    def leave_ok(self) -> bool:
        return self._leave_draft()
