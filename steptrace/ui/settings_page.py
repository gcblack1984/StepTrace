"""Impostazioni: tipi di pedina, tipi di segnaposto, icone per la mappa, generale."""
from __future__ import annotations

import copy

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLineEdit,
                               QListView, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .. import paths
from ..model import new_id
from ..settings import (BUILTIN_ICONS, CATEGORY_PERSON, CATEGORY_VEHICLE, MAP_LOCAL_TILES, MAP_ONLINE_OSM, OSM_URL,
                        MarkerType, PawnType, Settings, save_settings)
from .common import TopBar, muted, page_widget
from .style import color_dot, file_icon, svg_icon

CATEGORIES = [(CATEGORY_PERSON, "Persona"), (CATEGORY_VEHICLE, "Veicolo")]


def _icon_combo(selected: str) -> QComboBox:
    cb = QComboBox()
    for key, d in BUILTIN_ICONS.items():
        cb.addItem(svg_icon(d, "#16191D", 20), key.capitalize(), key)
    i = cb.findData(selected)
    cb.setCurrentIndex(max(0, i))
    return cb


class SettingsPage(QWidget):
    closed = Signal()
    changed = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.work = copy.deepcopy(settings)
        root = page_widget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        self.bar = TopBar("Impostazioni", "", "Dashboard")
        self.bar.back.clicked.connect(self._leave)
        self.save_btn = self.bar.add_button("Salva impostazioni", primary=True)
        self.save_btn.clicked.connect(self.save)
        lay.addWidget(self.bar)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        body = QVBoxLayout()
        body.setContentsMargins(24, 16, 24, 24)
        body.addWidget(self.tabs)
        lay.addLayout(body, 1)
        self.tabs.addTab(self._pawn_tab(), "Tipi di pedina")
        self.tabs.addTab(self._marker_tab(), "Tipi di segnaposto")
        self.tabs.addTab(self._icons_tab(), "Icone per la mappa")
        self.tabs.addTab(self._general_tab(), "Generale")

    # ---------------- tipi di pedina
    def _pawn_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(muted("Ogni pedina di una storia ha un tipo. Il colore del tipo si usa sulla mappa, "
                          "salvo che la pedina ne abbia uno suo."))
        self.pawn_table = QTableWidget(0, 4)
        self.pawn_table.setHorizontalHeaderLabels(["Nome", "Categoria", "Colore", "Icona"])
        self.pawn_table.verticalHeader().setVisible(False)
        self.pawn_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 120), (2, 120), (3, 150)):
            self.pawn_table.setColumnWidth(col, width)
        self.pawn_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        v.addWidget(self.pawn_table, 1)
        row = QHBoxLayout()
        add = QPushButton("Aggiungi tipo")
        add.clicked.connect(lambda: self._add_pawn_row(PawnType(new_id(), "Nuovo tipo", CATEGORY_PERSON, "#3D434A", "pedone")))
        rem = QPushButton("Elimina tipo")
        rem.setObjectName("danger")
        rem.clicked.connect(lambda: self._remove_row(self.pawn_table))
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        v.addLayout(row)
        for t in self.work.pawn_types:
            self._add_pawn_row(t)
        return w

    def _color_button(self, color: str) -> QPushButton:
        b = QPushButton(color_dot(color, 14), color)
        b.setProperty("color", color)

        def pick():
            c = QColorDialog.getColor(QColor(b.property("color")), self, "Colore")
            if c.isValid():
                b.setProperty("color", c.name())
                b.setText(c.name())
                b.setIcon(color_dot(c.name(), 14))
        b.clicked.connect(pick)
        return b

    def _add_pawn_row(self, t: PawnType):
        tb = self.pawn_table
        r = tb.rowCount()
        tb.insertRow(r)
        name = QTableWidgetItem(t.name)
        name.setData(Qt.ItemDataRole.UserRole, t.id)
        tb.setItem(r, 0, name)
        cat = QComboBox()
        for k, label in CATEGORIES:
            cat.addItem(label, k)
        cat.setCurrentIndex(max(0, cat.findData(t.category)))
        tb.setCellWidget(r, 1, cat)
        tb.setCellWidget(r, 2, self._color_button(t.color))
        tb.setCellWidget(r, 3, _icon_combo(t.icon))

    # ---------------- tipi di segnaposto
    def _marker_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(muted("File ammessi indica quali file si possono allegare a quel tipo di segnaposto. "
                          "Con Orientamento attivo il segnaposto ha direzione, apertura e portata e sulla mappa "
                          "compare il suo cono (telecamere, celle telefoniche)."))
        self.marker_table = QTableWidget(0, 6)
        self.marker_table.setHorizontalHeaderLabels(["Nome", "Icona", "File ammessi", "Orientamento", "Apertura (°)",
                                                      "Portata (m)"])
        self.marker_table.verticalHeader().setVisible(False)
        self.marker_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.marker_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        v.addWidget(self.marker_table, 1)
        row = QHBoxLayout()
        add = QPushButton("Aggiungi tipo")
        add.clicked.connect(lambda: self._add_marker_row(MarkerType(new_id(), "Nuovo segnaposto", "punto")))
        rem = QPushButton("Elimina tipo")
        rem.setObjectName("danger")
        rem.clicked.connect(lambda: self._remove_row(self.marker_table))
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        v.addLayout(row)
        for t in self.work.marker_types:
            self._add_marker_row(t)
        return w

    def _add_marker_row(self, t: MarkerType):
        tb = self.marker_table
        r = tb.rowCount()
        tb.insertRow(r)
        name = QTableWidgetItem(t.name)
        name.setData(Qt.ItemDataRole.UserRole, t.id)
        tb.setItem(r, 0, name)
        tb.setCellWidget(r, 1, _icon_combo(t.icon))
        kinds = QWidget()
        kl = QHBoxLayout(kinds)
        kl.setContentsMargins(4, 0, 4, 0)
        for k, label in (("foto", "Foto"), ("video", "Video"), ("audio", "Audio")):
            c = QCheckBox(label)
            c.setProperty("kind", k)
            c.setChecked(k in t.allowed_kinds)
            kl.addWidget(c)
        tb.setCellWidget(r, 2, kinds)
        chk = QCheckBox("Sì")
        chk.setChecked(t.orientable)
        tb.setCellWidget(r, 3, chk)
        ap = QDoubleSpinBox()
        ap.setRange(5, 360)
        ap.setValue(t.default_aperture)
        tb.setCellWidget(r, 4, ap)
        rg = QDoubleSpinBox()
        rg.setRange(1, 50000)
        rg.setValue(t.default_range_m)
        tb.setCellWidget(r, 5, rg)
        tb.resizeColumnsToContents()
        tb.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

    def _remove_row(self, table: QTableWidget):
        r = table.currentRow()
        if r < 0:
            return
        if table.rowCount() <= 1:
            QMessageBox.information(self, "Impostazioni", "Deve restare almeno un tipo.")
            return
        if QMessageBox.question(self, "Elimina tipo",
                                "Le storie che usano questo tipo lo mostreranno come tipo sconosciuto. Continuare?"
                                ) == QMessageBox.StandardButton.Yes:
            table.removeRow(r)

    # ---------------- icone per la mappa
    def _icons_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(muted("Le icone si inseriscono sulla mappa durante la riproduzione, insieme ai testi liberi. "
                          "Puoi caricare file SVG o PNG."))
        self.icon_list = QListWidget()
        self.icon_list.setViewMode(QListView.ViewMode.IconMode)
        self.icon_list.setIconSize(QSize(40, 40))
        self.icon_list.setGridSize(QSize(110, 90))
        self.icon_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.icon_list.setMovement(QListView.Movement.Static)
        v.addWidget(self.icon_list, 1)
        row = QHBoxLayout()
        up = QPushButton("Carica icona (SVG o PNG)")
        up.clicked.connect(self._upload_icon)
        rem = QPushButton("Elimina icona")
        rem.setObjectName("danger")
        rem.clicked.connect(self._remove_icon)
        row.addWidget(up)
        row.addWidget(rem)
        row.addStretch(1)
        v.addLayout(row)
        self._refresh_icons()
        return w

    def _refresh_icons(self):
        self.icon_list.clear()
        for ic in self.work.map_icons:
            if ic.source.startswith("builtin:"):
                icon = svg_icon(BUILTIN_ICONS.get(ic.source[8:], ""), "#16191D", 40)
            else:
                icon = file_icon(str(paths.icons_dir() / ic.source), 40)
            it = QListWidgetItem(icon, ic.name)
            it.setData(Qt.ItemDataRole.UserRole, ic.id)
            self.icon_list.addItem(it)

    def _upload_icon(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Carica icone", "", "Icone (*.svg *.png)")
        for f in files:
            name, ok = QInputDialog.getText(self, "Nome icona", "Nome da mostrare:", text=f.rsplit("/", 1)[-1].rsplit(".", 1)[0])
            if not ok:
                continue
            try:
                self.work.import_icon(f, name)
            except (ValueError, OSError) as e:
                QMessageBox.warning(self, "Icona", str(e))
        self._refresh_icons()

    def _remove_icon(self):
        it = self.icon_list.currentItem()
        if not it:
            return
        icon_id = it.data(Qt.ItemDataRole.UserRole)
        self.work.map_icons = [i for i in self.work.map_icons if i.id != icon_id]
        self._refresh_icons()

    # ---------------- generale
    def _general_tab(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        f.setVerticalSpacing(12)
        self.map_source = QComboBox()
        self.map_source.addItem("OpenStreetMap (online)", MAP_ONLINE_OSM)
        self.map_source.addItem("Tile salvati in una cartella (offline)", MAP_LOCAL_TILES)
        self.map_source.setCurrentIndex(max(0, self.map_source.findData(self.work.map_source)))
        f.addRow("Sorgente mappa", self.map_source)
        self.tile_url = QLineEdit(self.work.tile_url or OSM_URL)
        f.addRow("Indirizzo dei tile online", self.tile_url)
        row = QHBoxLayout()
        self.tiles_dir = QLineEdit(self.work.local_tiles_dir)
        self.tiles_dir.setPlaceholderText("Cartella con sottocartelle {z}/{x}/{y}.png")
        browse = QPushButton("Sfoglia")
        browse.clicked.connect(lambda: self._pick_dir(self.tiles_dir))
        row.addWidget(self.tiles_dir, 1)
        row.addWidget(browse)
        f.addRow("Cartella tile offline", row)
        arow = QHBoxLayout()
        self.att_dir = QLineEdit(self.work.attachments_dir)
        self.att_dir.setPlaceholderText("Cartella proposta quando aggiungi file ai segnaposti")
        abrowse = QPushButton("Sfoglia")
        abrowse.clicked.connect(lambda: self._pick_dir(self.att_dir))
        arow.addWidget(self.att_dir, 1)
        arow.addWidget(abrowse)
        f.addRow("Cartella degli allegati", arow)
        self.overlap_m = QDoubleSpinBox()
        self.overlap_m.setRange(1, 10000)
        self.overlap_m.setSuffix(" m")
        self.overlap_m.setValue(self.work.overlap_distance_m)
        f.addRow("Distanza per segnalare una sovrapposizione", self.overlap_m)
        self.overlap_min = QDoubleSpinBox()
        self.overlap_min.setRange(0, 120)
        self.overlap_min.setSuffix(" min")
        self.overlap_min.setValue(self.work.overlap_minutes)
        f.addRow("Tolleranza di tempo", self.overlap_min)
        self.splash_s = QDoubleSpinBox()
        self.splash_s.setRange(3, 15)
        self.splash_s.setSuffix(" s")
        self.splash_s.setValue(self.work.splash_seconds)
        f.addRow("Durata minima dello splash", self.splash_s)
        f.addRow(muted("Uso dei tile online: OpenStreetMap chiede di non scaricare grandi quantità di tile. "
                       "Per lavori frequenti o senza rete usa una cartella di tile offline."))
        return w

    def _pick_dir(self, line: QLineEdit):
        d = QFileDialog.getExistingDirectory(self, "Scegli cartella", line.text())
        if d:
            line.setText(d)

    # ---------------- salvataggio
    def collect(self) -> Settings:
        w = self.work
        w.pawn_types = []
        for r in range(self.pawn_table.rowCount()):
            it = self.pawn_table.item(r, 0)
            w.pawn_types.append(PawnType(
                it.data(Qt.ItemDataRole.UserRole), it.text().strip() or "Senza nome",
                self.pawn_table.cellWidget(r, 1).currentData(),
                self.pawn_table.cellWidget(r, 2).property("color"),
                self.pawn_table.cellWidget(r, 3).currentData()))
        w.marker_types = []
        for r in range(self.marker_table.rowCount()):
            it = self.marker_table.item(r, 0)
            kinds = [c.property("kind") for c in self.marker_table.cellWidget(r, 2).findChildren(QCheckBox)
                     if c.isChecked()] or ["foto", "video", "audio"]
            w.marker_types.append(MarkerType(
                it.data(Qt.ItemDataRole.UserRole), it.text().strip() or "Senza nome",
                self.marker_table.cellWidget(r, 1).currentData(),
                self.marker_table.cellWidget(r, 3).isChecked(),
                self.marker_table.cellWidget(r, 4).value(),
                self.marker_table.cellWidget(r, 5).value(), kinds))
        w.map_source = self.map_source.currentData()
        w.tile_url = self.tile_url.text().strip() or OSM_URL
        w.local_tiles_dir = self.tiles_dir.text().strip()
        w.attachments_dir = self.att_dir.text().strip()
        w.overlap_distance_m = self.overlap_m.value()
        w.overlap_minutes = self.overlap_min.value()
        w.splash_seconds = self.splash_s.value()
        return w

    def save(self):
        w = self.collect()
        for field_name in ("pawn_types", "marker_types", "map_icons", "map_source", "tile_url", "local_tiles_dir",
                           "attachments_dir",
                           "overlap_distance_m", "overlap_minutes", "splash_seconds"):
            setattr(self.settings, field_name, copy.deepcopy(getattr(w, field_name)))
        save_settings(self.settings)
        self.changed.emit()
        self.bar.subtitle.setText("Impostazioni salvate")
        self.bar.subtitle.setVisible(True)

    def _leave(self):
        self.closed.emit()
