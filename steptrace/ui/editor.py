"""Maschera Nuova storia / Modifica storia."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QDateTime, QPoint, Qt, QTime, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateTimeEdit, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import geocode, gps, paths
from ..model import (BG_MAP, BG_PLAN, KIND_AUDIO, KIND_PHOTO, KIND_PLAN, KIND_VIDEO, LINK_HOOK, LINK_NONE,
                     LINK_UNHOOK, SEG_GPS, SEG_JUMP, Marker, Orientation, Position, Step, new_id)
from ..scene import build_scene, pawn_color
from ..settings import BUILTIN_ICONS, Settings, save_settings
from ..storage import StoryDocument, StoryFileError
from .common import TopBar, fmt_dt, muted, page_widget
from .map_view import MapView
from .pawn_dialog import PawnDialog
from .style import color_dot, svg_icon

DT_FORMAT = "dd/MM/yyyy HH:mm:ss"
ROUTE_ICON = "M5 19a2 2 0 100-4 2 2 0 000 4zM19 9a2 2 0 100-4 2 2 0 000 4zM7 16c4-1 2-6 6-7s3-1 4-2"
PLAY_ICON = "M7 4v16l13-8z"
KIND_LABEL = {KIND_PHOTO: "Foto", KIND_VIDEO: "Video", KIND_AUDIO: "Audio"}
MEDIA_FILTER = ("File multimediali (*.jpg *.jpeg *.png *.bmp *.gif *.tif *.tiff *.webp *.heic *.mp4 *.avi *.mov "
                "*.mkv *.wmv *.m4v *.mpg *.mpeg *.webm *.mp3 *.wav *.m4a *.aac *.ogg *.flac *.wma *.amr);;Tutti i file (*)")


def _iso(dt: QDateTimeEdit) -> str:
    return dt.dateTime().toString(Qt.DateFormat.ISODate)[:19]


def _set_iso(dt: QDateTimeEdit, iso: str) -> None:
    if iso:
        dt.setDateTime(QDateTime.fromString(iso, Qt.DateFormat.ISODate))


def _dt_edit() -> QDateTimeEdit:
    e = QDateTimeEdit()
    e.setDisplayFormat(DT_FORMAT)
    e.setCalendarPopup(True)
    return e


def bearing(a: Position, b: Position) -> float:
    """Direzione in gradi da a verso b (0 = nord, senso orario)."""
    if a.lat is not None and b.lat is not None:
        p1, p2 = math.radians(a.lat), math.radians(b.lat)
        dl = math.radians(b.lng - a.lng)
        y = math.sin(dl) * math.cos(p2)
        x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
        return round((math.degrees(math.atan2(y, x)) + 360) % 360, 1)
    dx, dy = b.x - a.x, b.y - a.y
    return round((math.degrees(math.atan2(dx, -dy)) + 360) % 360, 1)


def _parse_pos(text: str, plan: bool) -> Optional[Position]:
    parts = [p for p in text.replace(";", ",").replace(" ", ",").split(",") if p.strip()]
    if len(parts) != 2:
        return None
    try:
        a, b = float(parts[0]), float(parts[1])
    except ValueError:
        return None
    if plan:
        return Position(x=a, y=b)
    if not (-90 <= a <= 90 and -180 <= b <= 180):
        return None
    return Position(lat=a, lng=b)


def _section(title: str) -> tuple[QGroupBox, QVBoxLayout]:
    g = QGroupBox(title)
    v = QVBoxLayout(g)
    v.setSpacing(8)
    return g, v


class EditorPage(QWidget):
    closed = Signal()
    saved = Signal(str)
    open_routes = Signal()
    open_player = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.doc: Optional[StoryDocument] = None
        self.editing_step_id: Optional[str] = None
        self.step_pos = Position()
        self.marker_pos: Optional[Position] = None
        self.marker_atts: list[str] = []
        self._cal_first: Optional[Position] = None
        self._loading = False
        self._gps_cache: dict[str, tuple[list, list]] = {}

        root = page_widget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.bar = TopBar("Nuova storia", "", "Dashboard")
        self.bar.back.clicked.connect(self._back)
        self.routes_btn = self.bar.add_button("Disegna percorsi",
                                              tooltip="Traccia la strada percorsa tra uno step e il successivo")
        self.routes_btn.setObjectName("accent")
        self.routes_btn.setIcon(svg_icon(ROUTE_ICON, "#16191D", 18))
        self.routes_btn.clicked.connect(self._go_routes)
        self.play_btn = self.bar.add_button("Riproduci", tooltip="Guarda l'animazione della storia")
        self.play_btn.setIcon(svg_icon(PLAY_ICON, "#F3F4F1", 18))
        self.play_btn.clicked.connect(self._go_player)
        self.export_btn = self.bar.add_button("Esporta", tooltip="Cartella con la storia e un player da consegnare")
        self.export_btn.clicked.connect(self._export)
        self.save_as_btn = self.bar.add_button("Salva con nome")
        self.save_as_btn.clicked.connect(lambda: self.save(ask_path=True))
        self.save_btn = self.bar.add_button("Salva storia", primary=True)
        self.save_btn.clicked.connect(lambda: self.save())
        lay.addWidget(self.bar)

        QShortcut(QKeySequence.StandardKey.Save, self, activated=lambda: self.save())
        QShortcut(QKeySequence("Ctrl+Shift+S"), self, activated=lambda: self.save(ask_path=True))
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(6)
        lay.addWidget(split, 1)

        # ---- colonna sinistra: moduli
        form_host = QWidget()
        self.form = QVBoxLayout(form_host)
        self.form.setContentsMargins(16, 8, 8, 16)
        self.form.setSpacing(4)
        self._build_story_section()
        self._build_background_section()
        self._build_pawn_section()
        self._build_step_section()
        self.form.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(form_host)
        scroll.setMinimumWidth(460)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        split.addWidget(scroll)

        # ---- colonna destra: mappa e storyboard
        right = QSplitter(Qt.Orientation.Vertical)
        map_box = QWidget()
        mv = QVBoxLayout(map_box)
        mv.setContentsMargins(8, 12, 16, 4)
        self.map_hint = QLabel("")
        self.map_hint.setObjectName("warn")
        self.map_hint.setVisible(False)
        mv.addWidget(self.map_hint)
        self.map = MapView()
        self.map.point_picked.connect(self._on_point)
        self.map.area_selected.connect(self._on_area)
        self.map.step_clicked.connect(self._select_step)
        mv.addWidget(self.map, 1)
        right.addWidget(map_box)
        board = QWidget()
        bv = QVBoxLayout(board)
        bv.setContentsMargins(8, 4, 16, 12)
        head = QHBoxLayout()
        self.board_title = QLabel("Storyboard")
        self.board_title.setObjectName("h2")
        head.addWidget(self.board_title)
        head.addStretch(1)
        routes2 = QPushButton(svg_icon(ROUTE_ICON, "#16191D", 18), "Disegna i percorsi tra gli step")
        routes2.setObjectName("accent")
        routes2.clicked.connect(self._go_routes)
        head.addWidget(routes2)
        self.problems_lbl = QPushButton("")
        self.problems_lbl.setStyleSheet("background: #FEF3C7; color: #78350F; border: none; border-radius: 6px; padding: 6px 10px;")
        self.problems_lbl.clicked.connect(self._show_problems)
        self.problems_lbl.setVisible(False)
        head.addWidget(self.problems_lbl)
        bv.addLayout(head)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["#", "Ora", "Pedina", "Posizione", "Segnaposto / evento",
                                              "Tratto successivo", "Nota"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        hh = self.table.horizontalHeader()
        for c in range(6):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._on_table_select)
        bv.addWidget(self.table, 1)
        right.addWidget(board)
        right.setSizes([520, 300])
        split.addWidget(right)
        split.setSizes([470, 900])

    # ================= costruzione delle sezioni
    def _build_story_section(self):
        g, v = _section("1. Dati della storia")
        f = QFormLayout()
        self.title_edit = QLineEdit()
        f.addRow("Titolo", self.title_edit)
        self.start_edit = _dt_edit()
        self.end_edit = _dt_edit()
        f.addRow("Inizio", self.start_edit)
        f.addRow("Fine", self.end_edit)
        v.addLayout(f)
        self.title_edit.textChanged.connect(self._story_fields_changed)
        self.start_edit.dateTimeChanged.connect(self._story_fields_changed)
        self.end_edit.dateTimeChanged.connect(self._story_fields_changed)
        self.form.addWidget(g)

    def _build_background_section(self):
        g, v = _section("2. Sfondo della storia")
        self.bg_kind = QComboBox()
        self.bg_kind.addItem("Mappa geografica", BG_MAP)
        self.bg_kind.addItem("Planimetria di uno stabile", BG_PLAN)
        self.bg_kind.currentIndexChanged.connect(self._bg_kind_changed)
        v.addWidget(self.bg_kind)
        self.bg_stack = QStackedWidget()
        # mappa
        mw = QWidget()
        mf = QVBoxLayout(mw)
        mf.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        area_btn = QPushButton("Disegna l'area sulla mappa")
        area_btn.clicked.connect(self._start_area)
        row.addWidget(area_btn)
        fit_area = QPushButton("Adatta agli step")
        fit_area.setToolTip("Imposta l'area intorno a tutti gli step e segnaposti")
        fit_area.clicked.connect(self._fit_area)
        row.addWidget(fit_area)
        clear_area = QPushButton("Togli area")
        clear_area.clicked.connect(self._clear_area)
        row.addWidget(clear_area)
        row.addStretch(1)
        mf.addLayout(row)
        self.area_lbl = muted("Nessuna area: la mappa si adatta agli step.")
        mf.addWidget(self.area_lbl)
        go = QHBoxLayout()
        self.goto = QLineEdit()
        self.goto.setPlaceholderText("Cerca indirizzo o luogo, oppure coordinate (40.6338, 17.9372)")
        self.goto.returnPressed.connect(self._goto)
        gob = QPushButton("Cerca")
        gob.clicked.connect(self._goto)
        go.addWidget(self.goto, 1)
        go.addWidget(gob)
        mf.addLayout(go)
        self.bg_stack.addWidget(mw)
        # planimetria
        pw = QWidget()
        pf = QVBoxLayout(pw)
        pf.setContentsMargins(0, 0, 0, 0)
        prow = QHBoxLayout()
        self.plan_lbl = QLabel("Nessuna planimetria")
        self.plan_lbl.setWordWrap(True)
        pick = QPushButton("Scegli immagine")
        pick.clicked.connect(self._pick_plan)
        prow.addWidget(self.plan_lbl, 1)
        prow.addWidget(pick)
        pf.addLayout(prow)
        srow = QHBoxLayout()
        self.mpp = QDoubleSpinBox()
        self.mpp.setDecimals(4)
        self.mpp.setRange(0.0001, 100)
        self.mpp.setSingleStep(0.005)
        self.mpp.setSuffix(" m/pixel")
        self.mpp.valueChanged.connect(self._mpp_changed)
        cal = QPushButton("Calibra scala")
        cal.clicked.connect(self._start_calibration)
        srow.addWidget(QLabel("Scala"))
        srow.addWidget(self.mpp, 1)
        srow.addWidget(cal)
        pf.addLayout(srow)
        pf.addWidget(muted("Per calibrare clicchi due punti della planimetria e scrivi la distanza reale. "
                           "Le posizioni diventano metri dall'angolo in alto a sinistra."))
        self.bg_stack.addWidget(pw)
        v.addWidget(self.bg_stack)
        self.form.addWidget(g)

    def _build_pawn_section(self):
        g, v = _section("3. Pedine della storia")
        self.pawn_list = QListWidget()
        self.pawn_list.setMaximumHeight(120)
        self.pawn_list.itemDoubleClicked.connect(lambda _: self._edit_pawn())
        v.addWidget(self.pawn_list)
        row = QHBoxLayout()
        for text, fn in (("Aggiungi", self._add_pawn), ("Modifica", self._edit_pawn)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        rem = QPushButton("Elimina")
        rem.setObjectName("danger")
        rem.clicked.connect(self._remove_pawn)
        row.addWidget(rem)
        row.addStretch(1)
        v.addLayout(row)
        self.form.addWidget(g)

    def _build_step_section(self):
        g, v = _section("4. Step")
        self.step_group = g
        self.step_mode_lbl = muted("Nuovo step")
        v.addWidget(self.step_mode_lbl)
        f = QFormLayout()
        self.step_pawn = QComboBox()
        self.step_pawn.currentIndexChanged.connect(self._refresh_link_combo)
        f.addRow("Pedina", self.step_pawn)
        self.step_time = _dt_edit()
        f.addRow("Data e ora", self.step_time)
        prow = QHBoxLayout()
        self.step_pos_edit = QLineEdit()
        self.step_pos_edit.setPlaceholderText("Scegli sulla mappa o scrivi le coordinate")
        self.step_pos_edit.editingFinished.connect(self._typed_step_pos)
        pick = QPushButton("Scegli su mappa")
        pick.clicked.connect(lambda: self._pick("step", "Clicca sulla mappa la posizione dello step."))
        prow.addWidget(self.step_pos_edit, 1)
        prow.addWidget(pick)
        self.pos_gps_btn = QPushButton("Dal GPS")
        self.pos_gps_btn.setToolTip("Prende la posizione dal tracciato GPS della pedina all'ora dello step")
        self.pos_gps_btn.clicked.connect(self._pos_from_gps)
        prow.addWidget(self.pos_gps_btn)
        f.addRow("Posizione", prow)
        self.step_note = QLineEdit()
        self.step_note.setPlaceholderText("Facoltativa: scorre di lato durante la riproduzione")
        f.addRow("Nota", self.step_note)
        self.step_link = QComboBox()
        f.addRow("Aggancio", self.step_link)
        v.addLayout(f)

        self.has_marker = QCheckBox("Segnaposto in questo punto")
        self.has_marker.toggled.connect(lambda on: self.marker_box.setVisible(on))
        v.addWidget(self.has_marker)
        self.marker_box = QWidget()
        mb = QVBoxLayout(self.marker_box)
        mb.setContentsMargins(12, 4, 0, 4)
        mf = QFormLayout()
        self.marker_type = QComboBox()
        self.marker_type.currentIndexChanged.connect(self._marker_type_changed)
        mf.addRow("Tipo", self.marker_type)
        mrow = QHBoxLayout()
        self.marker_pos_lbl = QLabel("Uguale allo step")
        mpick = QPushButton("Altrove")
        mpick.setToolTip("Il segnaposto sta in un punto diverso dallo step, per esempio una telecamera su un palazzo.")
        mpick.clicked.connect(lambda: self._pick("marker", "Clicca dove si trova il segnaposto."))
        msame = QPushButton("Uguale")
        msame.clicked.connect(self._marker_same_pos)
        mrow.addWidget(self.marker_pos_lbl, 1)
        mrow.addWidget(mpick)
        mrow.addWidget(msame)
        mf.addRow("Posizione", mrow)
        mb.addLayout(mf)

        self.orient_box = QWidget()
        of = QHBoxLayout(self.orient_box)
        of.setContentsMargins(0, 0, 0, 0)
        self.o_dir = QDoubleSpinBox()
        self.o_dir.setRange(0, 359.9)
        self.o_dir.setSuffix("°")
        self.o_dir.setWrapping(True)
        self.o_ap = QDoubleSpinBox()
        self.o_ap.setRange(5, 360)
        self.o_ap.setSuffix("°")
        self.o_rg = QDoubleSpinBox()
        self.o_rg.setRange(1, 50000)
        self.o_rg.setSuffix(" m")
        dir_btn = QPushButton("Direzione dalla mappa")
        dir_btn.setToolTip("Clicca un punto verso cui guarda il segnaposto")
        dir_btn.clicked.connect(lambda: self._pick("dir", "Clicca un punto verso cui è rivolto il segnaposto."))
        og = QFormLayout()
        og.setContentsMargins(0, 0, 0, 0)
        drow = QHBoxLayout()
        drow.addWidget(self.o_dir, 1)
        drow.addWidget(dir_btn)
        og.addRow("Direzione", drow)
        og.addRow("Apertura", self.o_ap)
        og.addRow("Portata", self.o_rg)
        of.addLayout(og)
        mb.addWidget(self.orient_box)

        mb.addWidget(muted("File allegati (foto, video, audio)"))
        self.att_list = QListWidget()
        self.att_list.setMaximumHeight(130)
        self.att_list.itemDoubleClicked.connect(lambda _: self._describe_att())
        mb.addWidget(self.att_list)
        arow = QHBoxLayout()
        for text, fn in (("Aggiungi file", self._add_atts), ("Descrizione", self._describe_att)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            arow.addWidget(b)
        for icon, tip, delta in (("M6 15l6-6 6 6", "Sposta su", -1), ("M6 9l6 6 6-6", "Sposta giù", 1)):
            b = QPushButton(svg_icon(icon, "#16191D", 16), "")
            b.setToolTip(tip)
            b.setFixedWidth(36)
            b.clicked.connect(lambda _=False, d=delta: self._move_att(d))
            arow.addWidget(b)
        rb = QPushButton("Togli")
        rb.setObjectName("danger")
        rb.clicked.connect(self._remove_att)
        arow.addWidget(rb)
        arow.addStretch(1)
        mb.addLayout(arow)
        mb.addWidget(muted("Informazioni (facoltative, compaiono passando il mouse sul segnaposto)"))
        self.marker_info = QPlainTextEdit()
        self.marker_info.setMaximumHeight(80)
        mb.addWidget(self.marker_info)
        v.addWidget(self.marker_box)
        self.marker_box.setVisible(False)

        brow = QHBoxLayout()
        self.step_save_btn = QPushButton("Aggiungi allo storyboard")
        self.step_save_btn.setObjectName("primary")
        self.step_save_btn.clicked.connect(self._save_step)
        new_btn = QPushButton("Nuovo step")
        new_btn.clicked.connect(self._new_step_form)
        self.step_dup_btn = QPushButton("Nuovo step da questo")
        self.step_dup_btn.setToolTip("Stessa pedina e posizione, un minuto dopo: comodo per gli spostamenti brevi")
        self.step_dup_btn.clicked.connect(self._duplicate_step)
        self.step_del_btn = QPushButton("Elimina step")
        self.step_del_btn.setObjectName("danger")
        self.step_del_btn.clicked.connect(self._delete_step)
        v.addWidget(self.step_save_btn)
        brow.addWidget(new_btn)
        brow.addWidget(self.step_dup_btn)
        brow.addWidget(self.step_del_btn)
        brow.addStretch(1)
        v.addLayout(brow)
        self.form.addWidget(g)

    # ================= caricamento
    def load(self, doc: StoryDocument):
        self._loading = True
        if self.doc and self.doc is not doc:
            self.doc.close()
        self.doc = doc
        self._gps_cache.clear()
        s = doc.story
        if not s.start:
            now = QDateTime.currentDateTime()
            now.setTime(QTime(8, 0))
            s.start = now.toString(Qt.DateFormat.ISODate)[:19]
            s.end = now.addSecs(3600).toString(Qt.DateFormat.ISODate)[:19]
        self.title_edit.setText(s.title)
        _set_iso(self.start_edit, s.start)
        _set_iso(self.end_edit, s.end)
        self.bg_kind.setCurrentIndex(0 if s.background.kind == BG_MAP else 1)
        self.bg_stack.setCurrentIndex(self.bg_kind.currentIndex())
        self.mpp.setValue(s.background.meters_per_pixel or 0.02)
        self.map.configure(self.settings.tile_template())
        self._fill_marker_types()
        self._refresh_all(fit=True)
        self._new_step_form()
        self._loading = False
        self._update_title()

    def _update_title(self):
        if not self.doc:
            return
        name = self.doc.path.name if self.doc.path else "non salvata"
        star = " *" if self.doc.dirty else ""
        self.bar.title.setText(("Modifica storia" if self.doc.path else "Nuova storia") + star)
        self.bar.subtitle.setText(name)
        self.bar.subtitle.setVisible(True)

    def _mark_dirty(self):
        if self.doc and not self._loading:
            self.doc.dirty = True
            self._update_title()

    def _fill_marker_types(self):
        self.marker_type.blockSignals(True)
        self.marker_type.clear()
        for t in self.settings.marker_types:
            self.marker_type.addItem(svg_icon(BUILTIN_ICONS.get(t.icon, ""), "#16191D", 18), t.name, t.id)
        self.marker_type.blockSignals(False)
        self._marker_type_changed()

    # ================= aggiornamenti
    def _story_fields_changed(self):
        if self._loading or not self.doc:
            return
        s = self.doc.story
        s.title = self.title_edit.text().strip()
        s.start = _iso(self.start_edit)
        s.end = _iso(self.end_edit)
        self._mark_dirty()
        self._refresh_problems()

    def _refresh_all(self, fit: bool = False):
        self._refresh_pawns()
        self._refresh_table()
        self._refresh_background_labels()
        self._refresh_scene(fit)
        self._refresh_problems()

    def _refresh_problems(self):
        probs = self.doc.story.validate() if self.doc else []
        self.problems_lbl.setVisible(bool(probs))
        if probs:
            self.problems_lbl.setText(f"{len(probs)} da controllare")
            self.problems_lbl.setToolTip("\n".join(probs))

    def _gps_for(self, pawn_id: str):
        p = self.doc.story.pawn(pawn_id)
        if not p or not p.gps_attachment_id or p.gps_attachment_id not in self.doc.story.attachments:
            return None
        if pawn_id not in self._gps_cache or self._gps_cache[pawn_id][0] != p.gps_attachment_id:
            try:
                pts = gps.read_track(self.doc.attachment_path(p.gps_attachment_id))
            except gps.GpsError:
                pts = []
            self._gps_cache[pawn_id] = (p.gps_attachment_id, pts)
        return self._gps_cache[pawn_id][1]

    def _go_routes(self):
        if not self.doc.story.pawns or len(self.doc.story.steps) < 2:
            QMessageBox.information(self, "Disegna percorsi", "Servono almeno una pedina e due step per disegnare un tratto.")
            return
        self.open_routes.emit()

    def _export(self):
        if not self.doc.story.steps:
            QMessageBox.information(self, "Esporta", "La storia non ha ancora step da esportare.")
            return
        self._story_fields_changed()
        from .export_dialog import ExportDialog
        ExportDialog(self.doc, self.settings, self).exec()

    def _go_player(self):
        if not self.doc.story.steps:
            QMessageBox.information(self, "Riproduci", "La storia non ha ancora step da riprodurre.")
            return
        self.open_player.emit()

    def track_for(self, pawn_id: str):
        """Punti GPS della pedina, se ha un tracciato (anche quando non è usato come percorso)."""
        return self._gps_for(pawn_id)

    def plan_info(self):
        """Indirizzo e dimensioni in metri della planimetria, se lo sfondo è una planimetria."""
        s = self.doc.story
        if s.background.kind != BG_PLAN or s.background.plan_attachment_id not in s.attachments:
            return None
        path = self.doc.attachment_path(s.background.plan_attachment_id)
        sz = QImageReader(str(path)).size()
        mpp = s.background.meters_per_pixel or 0.02
        if not sz.isValid():
            return None
        return {"planUrl": path.as_uri(), "planW": sz.width() * mpp, "planH": sz.height() * mpp}

    def scene_dict(self, fit: bool = False, **extra) -> dict:
        s = self.doc.story
        gp, gt = {}, {}
        for p in s.pawns:
            pts = self._gps_for(p.id)
            if pts:
                gp[p.id] = [[q.lat, q.lng] for q in pts]
                gt[p.id] = [q.time for q in pts]
        plan_url, plan_size = "", None
        if s.background.kind == BG_PLAN and s.background.plan_attachment_id in s.attachments:
            path = self.doc.attachment_path(s.background.plan_attachment_id)
            plan_url = path.as_uri()
            sz = QImageReader(str(path)).size()
            plan_size = (sz.width(), sz.height()) if sz.isValid() else None
        return build_scene(s, self.settings, extra.pop("selected_step", self.editing_step_id), fit, plan_url,
                           plan_size, gp, gt, **extra)

    def _refresh_scene(self, fit: bool = False):
        if self.doc:
            self.map.set_scene(self.scene_dict(fit))

    def refresh_after_routes(self):
        self._refresh_all()
        self._update_title()

    def _refresh_background_labels(self):
        bg = self.doc.story.background
        if bg.bounds:
            (s, w), (n, e) = bg.bounds
            self.area_lbl.setText(f"Area: {s:.4f}, {w:.4f} – {n:.4f}, {e:.4f}")
        else:
            self.area_lbl.setText("Nessuna area: la mappa si adatta agli step.")
        att = self.doc.story.attachments.get(bg.plan_attachment_id) if bg.plan_attachment_id else None
        if att:
            sz = QImageReader(str(self.doc.attachment_path(att.id))).size()
            mpp = bg.meters_per_pixel or 0.02
            self.plan_lbl.setText(f"{att.filename}\n{sz.width()} × {sz.height()} px, "
                                  f"circa {sz.width() * mpp:.1f} × {sz.height() * mpp:.1f} m")
        else:
            self.plan_lbl.setText("Nessuna planimetria")

    def _refresh_pawns(self):
        s = self.doc.story
        cur = self.step_pawn.currentData()
        self.pawn_list.clear()
        self.step_pawn.blockSignals(True)
        self.step_pawn.clear()
        for p in s.pawns:
            t = self.settings.pawn_type(p.type_id)
            color = pawn_color(s, self.settings, p.id)
            extra = ""
            if p.gps_attachment_id:
                extra = " · GPS come percorso" if p.gps_as_route else " · GPS di riscontro"
            it = QListWidgetItem(color_dot(color, 12), f"{p.name}  ({t.name if t else 'tipo sconosciuto'}){extra}")
            it.setData(Qt.ItemDataRole.UserRole, p.id)
            self.pawn_list.addItem(it)
            self.step_pawn.addItem(color_dot(color, 12), p.name, p.id)
        i = self.step_pawn.findData(cur)
        self.step_pawn.setCurrentIndex(i if i >= 0 else 0)
        self.step_pawn.blockSignals(False)
        self._refresh_link_combo()

    def _pos_from_gps(self):
        pid = self.step_pawn.currentData()
        track = self._gps_for(pid) if pid else None
        if not track:
            QMessageBox.information(self, "Posizione dal GPS", "Questa pedina non ha un tracciato GPS.")
            return
        from datetime import datetime
        when = datetime.fromisoformat(_iso(self.step_time))
        p = gps.position_at(track, when)
        if not p:
            QMessageBox.information(self, "Posizione dal GPS", f"Il tracciato va dalle {track[0].time:%H:%M:%S} alle "
                                    f"{track[-1].time:%H:%M:%S}: l'ora dello step è fuori da questo intervallo.")
            return
        self.step_pos = Position(lat=round(p[0], 6), lng=round(p[1], 6))
        self.step_pos_edit.setText(self._pos_text(self.step_pos))
        self.map.show_picked({"lat": self.step_pos.lat, "lng": self.step_pos.lng})

    def _refresh_link_combo(self):
        if not self.doc:
            return
        pid = self.step_pawn.currentData()
        self.pos_gps_btn.setVisible(bool(pid and self._gps_for(pid)) and self.doc.story.background.kind == BG_MAP)
        cur = self.step_link.currentData()
        me = self.step_pawn.currentData()
        self.step_link.clear()
        self.step_link.addItem("Nessuno", LINK_NONE)
        for p in self.doc.story.pawns:
            if p.id != me:
                self.step_link.addItem(f"Aggancia a {p.name} (si muove con lei)", f"{LINK_HOOK}:{p.id}")
        self.step_link.addItem("Sgancia (torna a muoversi da sola)", LINK_UNHOOK)
        i = self.step_link.findData(cur) if cur else -1
        self.step_link.setCurrentIndex(max(0, i))

    def _refresh_table(self):
        s = self.doc.story
        steps = s.sorted_steps()
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        sel_row = -1
        for n, st in enumerate(steps, start=1):
            r = self.table.rowCount()
            self.table.insertRow(r)
            pawn = s.pawn(st.pawn_id)
            cells = [str(n), fmt_dt(st.time)[11:] if st.time[:10] == s.start[:10] else fmt_dt(st.time),
                     pawn.name if pawn else "?", st.position.label(), self._marker_text(st),
                     self._segment_text(st), st.note]
            for c, text in enumerate(cells):
                it = QTableWidgetItem(text)
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole, st.id)
                if c == 2:
                    it.setIcon(color_dot(pawn_color(s, self.settings, st.pawn_id), 10))
                self.table.setItem(r, c, it)
            if st.id == self.editing_step_id:
                sel_row = r
        if sel_row >= 0:
            self.table.selectRow(sel_row)
        self.table.blockSignals(False)
        self.board_title.setText(f"Storyboard · {len(steps)} step")

    def _marker_text(self, st: Step) -> str:
        if not st.marker:
            return ""
        mt = self.settings.marker_type(st.marker.type_id)
        kinds = [self.doc.story.attachments[a].kind for a in st.marker.attachment_ids if a in self.doc.story.attachments]
        n = len(kinds)
        files = "nessun file" if n == 0 else ("1 file" if n == 1 else f"{n} file")
        if kinds:
            files += " (" + ", ".join(sorted({KIND_LABEL.get(k, k) for k in kinds})).lower() + ")"
        return f"{mt.name if mt else 'Segnaposto'} · {files}" + (" · info" if st.marker.info else "")

    def _segment_text(self, st: Step) -> str:
        if st.link == LINK_HOOK:
            target = self.doc.story.pawn(st.link_target)
            return f"Agganciato a {target.name if target else '?'}"
        if not self.doc.story.next_step(st):
            return "Fine"
        prefix = "Sgancio, poi " if st.link == LINK_UNHOOK else ""
        return prefix + {SEG_JUMP: "salto", SEG_GPS: "tracciato GPS"}.get(st.segment.mode, "percorso disegnato")

    # ================= sfondo
    def _bg_kind_changed(self):
        self.bg_stack.setCurrentIndex(self.bg_kind.currentIndex())
        if self._loading or not self.doc:
            return
        kind = self.bg_kind.currentData()
        s = self.doc.story
        if kind == s.background.kind:
            return
        if s.steps and QMessageBox.question(
                self, "Sfondo", "Gli step hanno posizioni del vecchio sfondo e andranno riposizionati. Cambiare sfondo?"
        ) != QMessageBox.StandardButton.Yes:
            self._loading = True
            self.bg_kind.setCurrentIndex(0 if s.background.kind == BG_MAP else 1)
            self.bg_stack.setCurrentIndex(self.bg_kind.currentIndex())
            self._loading = False
            return
        s.background.kind = kind
        if kind == BG_PLAN and not s.background.meters_per_pixel:
            s.background.meters_per_pixel = self.mpp.value()
        self._mark_dirty()
        self._refresh_all(fit=True)

    def _start_area(self):
        self._hint("Trascina sulla mappa per disegnare l'area della storia.")
        self.map.start_area()

    def _clear_area(self):
        self.doc.story.background.bounds = None
        self._mark_dirty()
        self._refresh_background_labels()
        self._refresh_scene()

    def _on_area(self, bounds: list):
        self._hint("")
        self.doc.story.background.bounds = bounds
        self._mark_dirty()
        self._refresh_background_labels()
        self._refresh_scene(fit=True)

    def _goto(self):
        text = self.goto.text().strip()
        if not text:
            return
        p = _parse_pos(text, plan=False)
        if p:
            self.map.center_on(p.lat, p.lng)
            return
        if not hasattr(self, "_net"):
            self._net = QNetworkAccessManager(self)
        req = QNetworkRequest(QUrl(geocode.search_url(text)))
        req.setRawHeader(b"User-Agent", geocode.USER_AGENT.encode())
        self.goto.setEnabled(False)
        self._hint("Ricerca in corso…")
        reply = self._net.get(req)
        reply.finished.connect(lambda: self._geocode_done(reply))

    def _geocode_done(self, reply: QNetworkReply):
        self.goto.setEnabled(True)
        self._hint("")
        if reply.error() != QNetworkReply.NetworkError.NoError:
            QMessageBox.warning(self, "Ricerca", "La ricerca non è riuscita. Controlla la connessione a internet "
                                "oppure scrivi le coordinate.")
            reply.deleteLater()
            return
        places = geocode.parse(bytes(reply.readAll()))
        reply.deleteLater()
        if not places:
            QMessageBox.information(self, "Ricerca", "Nessun luogo trovato con questo testo.")
            return
        if len(places) == 1:
            self._go_place(places[0])
            return
        menu = QMenu(self)
        for pl in places:
            act = menu.addAction(pl.name[:110])
            act.triggered.connect(lambda _=False, x=pl: self._go_place(x))
        menu.exec(self.goto.mapToGlobal(QPoint(0, self.goto.height())))

    def _go_place(self, pl):
        self.map.center_on(pl.lat, pl.lng, 17)
        self.map.show_picked({"lat": pl.lat, "lng": pl.lng})

    def _fit_area(self):
        s = self.doc.story
        pts = []
        for st in s.steps:
            for p in (st.position, st.marker.position if st.marker else None):
                if p and p.lat is not None:
                    pts.append((p.lat, p.lng))
        if not pts:
            QMessageBox.information(self, "Area", "Servono step sulla mappa per calcolare l'area.")
            return
        lats, lngs = [p[0] for p in pts], [p[1] for p in pts]
        dlat = max(0.002, (max(lats) - min(lats)) * 0.15)
        dlng = max(0.002, (max(lngs) - min(lngs)) * 0.15)
        s.background.bounds = [[round(min(lats) - dlat, 6), round(min(lngs) - dlng, 6)],
                               [round(max(lats) + dlat, 6), round(max(lngs) + dlng, 6)]]
        self._mark_dirty()
        self._refresh_background_labels()
        self._refresh_scene(fit=True)

    def _pick_plan(self):
        f, _ = QFileDialog.getOpenFileName(self, "Planimetria", "", "Immagini (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not f:
            return
        if not QImageReader(f).size().isValid():
            QMessageBox.warning(self, "Planimetria", "Non riesco a leggere questa immagine.")
            return
        att = self.doc.add_attachment(f, KIND_PLAN, "Planimetria")
        self.doc.story.background.plan_attachment_id = att.id
        self.doc.story.background.meters_per_pixel = self.mpp.value()
        self._mark_dirty()
        self._refresh_background_labels()
        self._refresh_scene(fit=True)

    def _mpp_changed(self, value: float):
        if self._loading or not self.doc:
            return
        self.doc.story.background.meters_per_pixel = value
        self._mark_dirty()
        self._refresh_background_labels()
        self._refresh_scene(fit=True)

    def _start_calibration(self):
        if not self.doc.story.background.plan_attachment_id:
            QMessageBox.information(self, "Calibra scala", "Scegli prima l'immagine della planimetria.")
            return
        self._cal_first = None
        self._pick("cal1", "Calibrazione: clicca il primo punto di una distanza nota.")

    def _calibrate(self, a: Position, b: Position):
        measured = math.hypot(b.x - a.x, b.y - a.y)
        if measured <= 0:
            return
        real, ok = QInputDialog.getDouble(self, "Calibra scala", "Distanza reale tra i due punti (metri):",
                                          round(measured, 2), 0.01, 100000, 2)
        if not ok:
            return
        factor = real / measured
        bg = self.doc.story.background
        bg.meters_per_pixel = (bg.meters_per_pixel or self.mpp.value()) * factor
        for st in self.doc.story.steps:   # le posizioni in metri si adattano alla nuova scala
            for p in (st.position, st.marker.position if st.marker else None):
                if p and p.x is not None:
                    p.x, p.y = round(p.x * factor, 2), round(p.y * factor, 2)
            st.segment.points = [[x * factor, y * factor] for x, y in st.segment.points]
        self._loading = True
        self.mpp.setValue(bg.meters_per_pixel)
        self._loading = False
        self._mark_dirty()
        self._refresh_all(fit=True)

    # ================= pedine
    def _add_pawn(self):
        dlg = PawnDialog(self.doc, self.settings, None, self)
        if dlg.exec():
            p = dlg.result_pawn()
            self.doc.story.pawns.append(p)
            self._mark_dirty()
            self._refresh_all()
            self.step_pawn.setCurrentIndex(self.step_pawn.findData(p.id))

    def _edit_pawn(self):
        it = self.pawn_list.currentItem()
        if not it:
            return
        pawn = self.doc.story.pawn(it.data(Qt.ItemDataRole.UserRole))
        was_route = pawn.gps_as_route and bool(pawn.gps_attachment_id)
        dlg = PawnDialog(self.doc, self.settings, pawn, self)
        if dlg.exec():
            p = dlg.result_pawn()
            now_route = p.gps_as_route and bool(p.gps_attachment_id)
            if now_route != was_route:
                for st in self.doc.story.steps_of(p.id):
                    if now_route and st.segment.mode == SEG_JUMP:
                        st.segment.mode = SEG_GPS
                    elif not now_route and st.segment.mode == SEG_GPS:
                        st.segment.mode = SEG_JUMP
            self._gps_cache.pop(p.id, None)
            self._mark_dirty()
            self._refresh_all()

    def _remove_pawn(self):
        it = self.pawn_list.currentItem()
        if not it:
            return
        pid = it.data(Qt.ItemDataRole.UserRole)
        s = self.doc.story
        n = len(s.steps_of(pid))
        msg = f"Eliminare la pedina {s.pawn(pid).name}"
        msg += f" e i suoi {n} step?" if n else "?"
        if QMessageBox.question(self, "Elimina pedina", msg) != QMessageBox.StandardButton.Yes:
            return
        s.pawns = [p for p in s.pawns if p.id != pid]
        s.steps = [st for st in s.steps if st.pawn_id != pid]
        for st in s.steps:
            if st.link_target == pid:
                st.link, st.link_target = LINK_NONE, None
        if self.editing_step_id and not s.step(self.editing_step_id):
            self.editing_step_id = None
        self._mark_dirty()
        self._refresh_all()
        self._new_step_form()

    # ================= mappa: scelta punti
    def _hint(self, text: str):
        self.map_hint.setText(text)
        self.map_hint.setVisible(bool(text))

    def _pick(self, purpose: str, text: str):
        if purpose in ("dir",) and not (self.marker_pos or self.step_pos).is_set():
            QMessageBox.information(self, "Direzione", "Imposta prima la posizione dello step o del segnaposto.")
            return
        self._hint(text + " (Esc per annullare)")
        self.map.start_pick(purpose)

    def _on_point(self, purpose: str, pos: dict):
        self._hint("")
        p = Position.from_dict(pos)
        if purpose == "step":
            self.step_pos = p
            self.step_pos_edit.setText(self._pos_text(p))
        elif purpose == "marker":
            self.marker_pos = p
            self.marker_pos_lbl.setText(p.label())
        elif purpose == "dir":
            origin = self.marker_pos if (self.marker_pos and self.marker_pos.is_set()) else self.step_pos
            self.o_dir.setValue(bearing(origin, p))
        elif purpose == "cal1":
            self._cal_first = p
            self._pick("cal2", "Calibrazione: clicca il secondo punto.")
        elif purpose == "cal2" and self._cal_first:
            self._calibrate(self._cal_first, p)
            self._cal_first = None

    def _pos_text(self, p: Position) -> str:
        if p.lat is not None:
            return f"{p.lat:.6f}, {p.lng:.6f}"
        if p.x is not None:
            return f"{p.x:.2f}, {p.y:.2f}"
        return ""

    def _typed_step_pos(self):
        text = self.step_pos_edit.text().strip()
        if not text:
            return
        p = _parse_pos(text, self.doc.story.background.kind == BG_PLAN)
        if p:
            self.step_pos = p
            self.map.show_picked({k: v for k, v in vars(p).items() if v is not None})
        else:
            QMessageBox.information(self, "Posizione", "Coordinate non valide. Esempio: 40.6338, 17.9372 "
                                    "(su planimetria: metri x, y).")

    # ================= modulo step
    def _marker_type_changed(self):
        t = self.settings.marker_type(self.marker_type.currentData())
        orientable = bool(t and t.orientable)
        self.orient_box.setVisible(orientable)
        if orientable and not self._loading and self.editing_step_id is None:
            self.o_ap.setValue(t.default_aperture)
            self.o_rg.setValue(t.default_range_m)

    def _marker_same_pos(self):
        self.marker_pos = None
        self.marker_pos_lbl.setText("Uguale allo step")

    def _refresh_att_list(self):
        self.att_list.clear()
        for aid in self.marker_atts:
            a = self.doc.story.attachments.get(aid)
            if not a:
                continue
            text = f"{KIND_LABEL.get(a.kind, a.kind.capitalize())} · {a.filename}"
            if a.description:
                text += f" — {a.description}"
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, aid)
            it.setToolTip(f"SHA-256 {a.sha256}")
            self.att_list.addItem(it)

    def _add_atts(self):
        start = self.settings.attachments_dir or ""
        files, _ = QFileDialog.getOpenFileNames(self, "Aggiungi file al segnaposto", start, MEDIA_FILTER)
        if not files:
            return
        self.settings.attachments_dir = self.settings.attachments_dir or str(Path(files[0]).parent)
        mt = self.settings.marker_type(self.marker_type.currentData())
        allowed = set(mt.allowed_kinds) if mt else {"foto", "video", "audio"}
        from ..model import kind_from_name
        refused = [Path(f).name for f in files if kind_from_name(f) in ("foto", "video", "audio")
                   and kind_from_name(f) not in allowed]
        if refused:
            QMessageBox.information(self, "Allegati", f"Il tipo {mt.name} ammette solo: {', '.join(sorted(allowed))}. "
                                    "Non aggiungo:\n" + "\n".join(refused) +
                                    "\n\nPuoi cambiare i file ammessi in Impostazioni.")
            files = [f for f in files if Path(f).name not in refused]
        for f in files:
            try:
                att = self.doc.add_attachment(f)
            except (StoryFileError, OSError) as e:
                QMessageBox.warning(self, "Allegato", f"{Path(f).name}: {e}")
                continue
            if att.id not in self.marker_atts:
                self.marker_atts.append(att.id)
        self._refresh_att_list()

    def _describe_att(self):
        it = self.att_list.currentItem()
        if not it:
            return
        a = self.doc.story.attachments[it.data(Qt.ItemDataRole.UserRole)]
        text, ok = QInputDialog.getText(self, "Descrizione", f"Descrizione di {a.filename}:", text=a.description)
        if ok:
            a.description = text.strip()
            self._mark_dirty()
            self._refresh_att_list()

    def _move_att(self, delta: int):
        r = self.att_list.currentRow()
        j = r + delta
        if r < 0 or not (0 <= j < len(self.marker_atts)):
            return
        self.marker_atts[r], self.marker_atts[j] = self.marker_atts[j], self.marker_atts[r]
        self._refresh_att_list()
        self.att_list.setCurrentRow(j)

    def _remove_att(self):
        r = self.att_list.currentRow()
        if r >= 0:
            del self.marker_atts[r]
            self._refresh_att_list()

    def _new_step_form(self):
        self.editing_step_id = None
        self.step_mode_lbl.setText("Nuovo step")
        self.step_save_btn.setText("Aggiungi allo storyboard")
        self.step_del_btn.setEnabled(False)
        self.step_dup_btn.setEnabled(False)
        s = self.doc.story if self.doc else None
        if s:
            last = s.sorted_steps()[-1].time if s.steps else s.start
            _set_iso(self.step_time, last)
        self.step_pos = Position()
        self.step_pos_edit.clear()
        self.step_note.clear()
        self.step_link.setCurrentIndex(0)
        self.has_marker.setChecked(False)
        self.marker_pos = None
        self.marker_pos_lbl.setText("Uguale allo step")
        self.marker_atts = []
        self._refresh_att_list()
        self.marker_info.clear()
        self.o_dir.setValue(0)
        self._marker_type_changed()
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)
        if self.doc:
            self.map.show_picked(None)
            self._refresh_scene()

    def _select_step(self, step_id: str):
        st = self.doc.story.step(step_id)
        if not st:
            return
        self._loading = True
        self.editing_step_id = st.id
        self.step_mode_lbl.setText(f"Modifica dello step delle {fmt_dt(st.time)}")
        self.step_save_btn.setText("Salva modifiche allo step")
        self.step_del_btn.setEnabled(True)
        self.step_dup_btn.setEnabled(True)
        self.step_pawn.setCurrentIndex(max(0, self.step_pawn.findData(st.pawn_id)))
        self._refresh_link_combo()
        _set_iso(self.step_time, st.time)
        self.step_pos = Position(**vars(st.position))
        self.step_pos_edit.setText(self._pos_text(st.position))
        self.step_note.setText(st.note)
        self.step_link.setCurrentIndex(max(0, self.step_link.findData(f"{LINK_HOOK}:{st.link_target}" if st.link == LINK_HOOK else st.link)))
        m = st.marker
        self.has_marker.setChecked(bool(m))
        if m:
            self.marker_type.setCurrentIndex(max(0, self.marker_type.findData(m.type_id)))
            self.marker_pos = Position(**vars(m.position)) if m.position else None
            self.marker_pos_lbl.setText(m.position.label() if m.position else "Uguale allo step")
            self.marker_atts = list(m.attachment_ids)
            self.marker_info.setPlainText(m.info)
            if m.orientation:
                self.o_dir.setValue(m.orientation.direction)
                self.o_ap.setValue(m.orientation.aperture)
                self.o_rg.setValue(m.orientation.range_m)
        else:
            self.marker_pos = None
            self.marker_atts = []
            self.marker_info.clear()
        self._refresh_att_list()
        self._loading = False
        self._marker_type_changed()
        self._refresh_table()
        self.map.show_picked(None)
        self._refresh_scene()

    def _on_table_select(self):
        r = self.table.currentRow()
        if r >= 0 and self.table.selectedItems():
            self._select_step(self.table.item(r, 0).data(Qt.ItemDataRole.UserRole))

    def _save_step(self):
        s = self.doc.story
        pawn_id = self.step_pawn.currentData()
        if not pawn_id:
            QMessageBox.information(self, "Step", "Aggiungi prima una pedina nella sezione 3.")
            return
        if self.step_pos_edit.text().strip() and not self.step_pos.is_set():
            self._typed_step_pos()
        if not self.step_pos.is_set():
            QMessageBox.information(self, "Step", "Scegli la posizione dello step sulla mappa o scrivi le coordinate.")
            return
        time = _iso(self.step_time)
        clash = next((x for x in s.steps if x.pawn_id == pawn_id and x.time == time and x.id != self.editing_step_id), None)
        if clash:
            QMessageBox.information(self, "Step", "Questa pedina ha già uno step alla stessa ora.")
            return
        code = self.step_link.currentData() or LINK_NONE
        link, _, target = code.partition(":")
        target = target or None
        marker = None
        if self.has_marker.isChecked():
            t = self.settings.marker_type(self.marker_type.currentData())
            orient = Orientation(self.o_dir.value(), self.o_ap.value(), self.o_rg.value()) if t and t.orientable else None
            marker = Marker(self.marker_type.currentData(), list(self.marker_atts),
                            self.marker_info.toPlainText().strip(), self.marker_pos, orient)
        if self.editing_step_id:
            st = s.step(self.editing_step_id)
            st.pawn_id, st.time, st.position = pawn_id, time, Position(**vars(self.step_pos))
            st.note, st.link, st.link_target, st.marker = self.step_note.text().strip(), link, target, marker
        else:
            st = Step(new_id(), pawn_id, time, Position(**vars(self.step_pos)), self.step_note.text().strip(),
                      link, target, marker)
            pawn = s.pawn(pawn_id)
            if pawn.gps_attachment_id and pawn.gps_as_route:
                st.segment.mode = SEG_GPS
            s.steps.append(st)
        self._mark_dirty()
        self._refresh_table()
        self._refresh_problems()
        self._new_step_form()

    def _duplicate_step(self):
        if not self.editing_step_id:
            return
        st = self.doc.story.step(self.editing_step_id)
        pos = Position(**vars(st.position))
        t = QDateTime.fromString(st.time, Qt.DateFormat.ISODate).addSecs(60)
        self._new_step_form()
        self.step_pawn.setCurrentIndex(max(0, self.step_pawn.findData(st.pawn_id)))
        self.step_time.setDateTime(t)
        self.step_pos = pos
        self.step_pos_edit.setText(self._pos_text(pos))
        self.step_mode_lbl.setText("Nuovo step, partendo da quello selezionato: cambia ora e posizione")

    def _show_problems(self):
        probs = self.doc.story.validate() if self.doc else []
        if probs:
            QMessageBox.information(self, "Da controllare", "\n".join("- " + p for p in probs))

    def _delete_step(self):
        if not self.editing_step_id:
            return
        if QMessageBox.question(self, "Elimina step", "Eliminare lo step selezionato?") != QMessageBox.StandardButton.Yes:
            return
        s = self.doc.story
        s.steps = [x for x in s.steps if x.id != self.editing_step_id]
        for a in s.annotations:
            a.step_ids = [i for i in a.step_ids if i != self.editing_step_id]
        self._mark_dirty()
        self._new_step_form()
        self._refresh_table()
        self._refresh_problems()

    # ================= salvataggio e uscita
    def save(self, ask_path: bool = False) -> bool:
        if not self.doc:
            return False
        self._story_fields_changed()
        target = self.doc.path
        if ask_path or target is None:
            base = Path(target.parent if target else paths.default_stories_dir())
            base.mkdir(parents=True, exist_ok=True)
            name = "".join(c for c in (self.doc.story.title or "storia") if c.isalnum() or c in " ._-").strip() or "storia"
            f, _ = QFileDialog.getSaveFileName(self, "Salva storia", str(base / (name + paths.STORY_EXT)),
                                               f"Storie StepTrace (*{paths.STORY_EXT})")
            if not f:
                return False
            target = Path(f)
        try:
            out = self.doc.save(target)
        except StoryFileError as e:
            QMessageBox.critical(self, "Salvataggio", str(e))
            return False
        self.settings.add_recent(str(out))
        save_settings(self.settings)
        self._update_title()
        self.saved.emit(str(out))
        probs = self.doc.story.validate()
        if probs:
            QMessageBox.information(self, "Storia salvata",
                                    "Storia salvata. Restano alcune cose da controllare:\n\n- " + "\n- ".join(probs[:12]))
        return True

    def maybe_leave(self) -> bool:
        """True se si può lasciare l'editor (salvato, scartato o nessuna modifica)."""
        if not self.doc or not self.doc.dirty:
            return True
        box = QMessageBox(QMessageBox.Icon.Question, "Modifiche non salvate",
                          "La storia ha modifiche non salvate. Vuoi salvarle?", parent=self)
        save_b = box.addButton("Salva", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Non salvare", QMessageBox.ButtonRole.DestructiveRole)
        cancel_b = box.addButton("Annulla", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked == cancel_b:
            return False
        if clicked == save_b:
            return self.save()
        return True

    def close_document(self):
        if self.doc:
            self.doc.close()
            self.doc = None

    def _back(self):
        if self.maybe_leave():
            self.close_document()
            self.closed.emit()
