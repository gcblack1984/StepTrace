"""Finestra per creare o modificare una pedina, con l'eventuale tracciato GPS."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from .. import gps
from ..model import KIND_GPS, Pawn, new_id
from ..settings import Settings
from ..storage import StoryDocument, StoryFileError
from .common import muted
from .style import color_dot, svg_icon


class PawnDialog(QDialog):
    def __init__(self, doc: StoryDocument, settings: Settings, pawn: Optional[Pawn] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Pedina" if pawn else "Nuova pedina")
        self.setMinimumWidth(460)
        self.doc = doc
        self.settings = settings
        self.pawn = pawn
        self.gps_att_id = pawn.gps_attachment_id if pawn else None
        self.custom_color = pawn.color if pawn else ""

        v = QVBoxLayout(self)
        f = QFormLayout()
        self.name = QLineEdit(pawn.name if pawn else "")
        self.name.setPlaceholderText("Per esempio Soggetto A, Auto 1")
        f.addRow("Nome", self.name)
        self.type = QComboBox()
        from ..settings import BUILTIN_ICONS
        for t in settings.pawn_types:
            self.type.addItem(svg_icon(BUILTIN_ICONS.get(t.icon, ""), t.color, 18), t.name, t.id)
        if pawn:
            self.type.setCurrentIndex(max(0, self.type.findData(pawn.type_id)))
        f.addRow("Tipo", self.type)

        crow = QHBoxLayout()
        self.use_color = QCheckBox("Colore diverso da quello del tipo")
        self.use_color.setChecked(bool(self.custom_color))
        self.color_btn = QPushButton()
        self.color_btn.clicked.connect(self._pick_color)
        crow.addWidget(self.use_color)
        crow.addWidget(self.color_btn)
        crow.addStretch(1)
        f.addRow("Colore", crow)
        self.use_color.toggled.connect(self._update_color)
        self.type.currentIndexChanged.connect(self._update_color)

        grow = QHBoxLayout()
        self.gps_label = QLabel()
        self.gps_label.setWordWrap(True)
        pick = QPushButton("Scegli file")
        pick.clicked.connect(self._pick_gps)
        self.gps_remove = QPushButton("Togli")
        self.gps_remove.clicked.connect(self._remove_gps)
        grow.addWidget(self.gps_label, 1)
        grow.addWidget(pick)
        grow.addWidget(self.gps_remove)
        f.addRow("Tracciato GPS", grow)
        self.gps_route = QCheckBox("Usa il tracciato come percorso della pedina")
        self.gps_route.setChecked(pawn.gps_as_route if pawn else True)
        f.addRow("", self.gps_route)
        v.addLayout(f)
        v.addWidget(muted("Il tracciato si legge da file GPX o CSV con colonne ora, latitudine e longitudine. "
                          "Se lo usi come percorso, i tratti di questa pedina seguono i punti GPS; "
                          "puoi sempre ridisegnarne alcuni a mano."))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Conferma")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annulla")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._update_color()
        self._update_gps()

    def _type_color(self) -> str:
        t = self.settings.pawn_type(self.type.currentData())
        return t.color if t else "#3D434A"

    def _update_color(self):
        c = self.custom_color if (self.use_color.isChecked() and self.custom_color) else self._type_color()
        self.color_btn.setIcon(color_dot(c, 14))
        self.color_btn.setText(c)
        self.color_btn.setEnabled(self.use_color.isChecked())

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self.custom_color or self._type_color()), self, "Colore della pedina")
        if c.isValid():
            self.custom_color = c.name()
            self._update_color()

    def _update_gps(self):
        att = self.doc.story.attachments.get(self.gps_att_id) if self.gps_att_id else None
        if not att:
            self.gps_label.setText("Nessun tracciato")
            self.gps_remove.setEnabled(False)
            self.gps_route.setEnabled(False)
            return
        try:
            pts = gps.read_track(self.doc.attachment_path(att.id))
            self.gps_label.setText(f"{att.filename}\n{len(pts)} punti, {pts[0].time:%H:%M:%S} – {pts[-1].time:%H:%M:%S}")
        except gps.GpsError as e:
            self.gps_label.setText(f"{att.filename}: {e}")
        self.gps_remove.setEnabled(True)
        self.gps_route.setEnabled(True)

    def _pick_gps(self):
        f, _ = QFileDialog.getOpenFileName(self, "Tracciato GPS", "", "Tracciati (*.gpx *.csv)")
        if not f:
            return
        try:
            pts = gps.read_track(f)
            att = self.doc.add_attachment(f, KIND_GPS, f"Tracciato GPS, {len(pts)} punti")
        except (gps.GpsError, StoryFileError, OSError) as e:
            QMessageBox.warning(self, "Tracciato GPS", f"Non riesco a usare {Path(f).name}.\n{e}")
            return
        self.gps_att_id = att.id
        self._update_gps()

    def _remove_gps(self):
        self.gps_att_id = None
        self._update_gps()

    def _accept(self):
        name = self.name.text().strip()
        if not name:
            QMessageBox.information(self, "Pedina", "Scrivi il nome della pedina.")
            return
        others = [p for p in self.doc.story.pawns if not self.pawn or p.id != self.pawn.id]
        if any(p.name.lower() == name.lower() for p in others):
            QMessageBox.information(self, "Pedina", "Esiste già una pedina con questo nome.")
            return
        self.accept()

    def result_pawn(self) -> Pawn:
        p = self.pawn or Pawn(new_id(), "", "")
        p.name = self.name.text().strip()
        p.type_id = self.type.currentData()
        p.color = self.custom_color if self.use_color.isChecked() else ""
        p.gps_attachment_id = self.gps_att_id
        p.gps_as_route = self.gps_route.isChecked() and bool(self.gps_att_id)
        return p
