"""Finestra Esporta: crea la cartella con la storia e il player."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QProgressBar, QPushButton, QVBoxLayout)

from .. import export, paths
from ..settings import Settings
from ..storage import StoryDocument
from .common import muted


def _folder_size_mb(p: Path) -> int:
    try:
        return int(sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1_000_000)
    except OSError:
        return 0


class _Worker(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object, str)        # risultato, errore

    def __init__(self, doc, settings, parent_dir, make_zip, app_dir, pawn_ids=None, basemap=None):
        super().__init__()
        self.args = (doc, settings, parent_dir, make_zip, app_dir, pawn_ids, basemap)

    def run(self):
        doc, settings, parent_dir, make_zip, app_dir, pawn_ids, basemap = self.args
        try:
            res = export.export_story(doc, settings, parent_dir, make_zip, app_dir,
                                      progress=lambda a, b, t: self.progress.emit(a, b, t),
                                      pawn_ids=pawn_ids, basemap=basemap)
            self.finished.emit(res, "")
        except export.ExportError as e:
            self.finished.emit(None, str(e))


class ExportDialog(QDialog):
    def __init__(self, doc: StoryDocument, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Esporta storia con player")
        self.setMinimumWidth(560)
        self.doc, self.settings = doc, settings
        self.app_dir = export.running_app_dir()
        self.result = None
        v = QVBoxLayout(self)
        v.setSpacing(10)
        h = QLabel(doc.story.title or "Storia senza titolo")
        h.setObjectName("h2")
        v.addWidget(h)
        v.addWidget(muted("Crea una cartella con la storia e StepTracePlayer.exe, che la riproduce senza installare "
                          "nulla e senza permettere modifiche. Nella cartella ci sono anche la mappa dei percorsi, "
                          "la cronologia degli spostamenti in PDF e CSV, un LEGGIMI e l'elenco degli hash SHA-256. "
                          "Vengono esportate anche le modifiche non ancora salvate."))
        row = QHBoxLayout()
        default = paths.default_stories_dir() / "Esportazioni"
        self.dest = QLineEdit(str(default))
        browse = QPushButton("Sfoglia")
        browse.clicked.connect(self._browse)
        row.addWidget(QLabel("Dove"))
        row.addWidget(self.dest, 1)
        row.addWidget(browse)
        v.addLayout(row)
        self.zip_box = QCheckBox("Crea anche un file zip pronto da consegnare")
        v.addWidget(self.zip_box)

        # pedine nella mappa e nella cronologia
        head = QHBoxLayout()
        head.addWidget(QLabel("Percorsi nella mappa e nella cronologia"))
        head.addStretch(1)
        all_btn, none_btn = QPushButton("Tutti"), QPushButton("Nessuno")
        all_btn.clicked.connect(lambda: self._check_all(True))
        none_btn.clicked.connect(lambda: self._check_all(False))
        head.addWidget(all_btn)
        head.addWidget(none_btn)
        v.addLayout(head)
        self.pawn_list = QListWidget()
        self.pawn_list.setMaximumHeight(min(150, 30 * max(2, len(doc.story.pawns)) + 8))
        for pw in doc.story.pawns:
            it = QListWidgetItem(pw.name)
            it.setData(Qt.ItemDataRole.UserRole, pw.id)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            self.pawn_list.addItem(it)
        self.pawn_list.itemChanged.connect(self._sel_changed)
        v.addWidget(self.pawn_list)
        self.sel_hint = muted("")
        v.addWidget(self.sel_hint)
        self._sel_changed()
        if self.app_dir:
            mb = _folder_size_mb(self.app_dir)
            v.addWidget(muted(f"Il player occupa circa {mb} MB, a cui si aggiungono gli allegati della storia."))
        else:
            warn = QLabel("StepTrace sta girando da Python: la cartella conterrà la storia ma non il player. "
                          "Per includerlo esporta dall'eseguibile StepTrace.exe.")
            warn.setObjectName("warn")
            warn.setWordWrap(True)
            v.addWidget(warn)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setStyleSheet("QProgressBar { background: #ECEEEA; } QProgressBar::chunk { background: #0E6E66; }")
        self.bar.hide()
        self.status = muted("")
        v.addWidget(self.bar)
        v.addWidget(self.status)
        bot = QHBoxLayout()
        bot.addStretch(1)
        self.open_btn = QPushButton("Apri la cartella")
        self.open_btn.hide()
        self.open_btn.clicked.connect(self._open_folder)
        self.cancel_btn = QPushButton("Annulla")
        self.cancel_btn.clicked.connect(self.reject)
        self.go_btn = QPushButton("Esporta")
        self.go_btn.setObjectName("primary")
        self.go_btn.clicked.connect(self._start)
        bot.addWidget(self.open_btn)
        bot.addWidget(self.cancel_btn)
        bot.addWidget(self.go_btn)
        v.addLayout(bot)
        self._thread = None
        self._basemap, self._map_note = None, ""
        self._sel_changed()

    def selected_pawns(self) -> set:
        return {self.pawn_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.pawn_list.count())
                if self.pawn_list.item(i).checkState() == Qt.CheckState.Checked}

    def _check_all(self, on: bool):
        for i in range(self.pawn_list.count()):
            self.pawn_list.item(i).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def _sel_changed(self, *_):
        n, tot = len(self.selected_pawns()), self.pawn_list.count()
        if n == 0:
            self.sel_hint.setText("Scegli almeno una pedina.")
        elif n == tot:
            self.sel_hint.setText("Tutti i percorsi. La storia e il player contengono sempre tutte le pedine.")
        else:
            self.sel_hint.setText(f"{n} pedine su {tot}: mappa e cronologia mostrano solo queste. "
                                  "La storia e il player restano completi.")
        if hasattr(self, "go_btn"):
            self.go_btn.setEnabled(n > 0)

    def _prepare_basemap(self, pawn_ids):
        """Sfondo della mappa con la vista web del programma (stessa rete e stessa cache dell'editor)."""
        from .. import report
        from .basemap import grab_basemap
        try:
            frame = report.map_frame(self.doc, self.settings, pawn_ids=pawn_ids)
            req = frame.basemap_request()
        except Exception as e:                    # noqa: BLE001
            return None, f"sfondo della mappa non preparato: {e}"
        if not req:
            return None, ""
        self.status.setText("Preparazione dello sfondo della mappa")
        return grab_basemap(req, self.settings.tile_template(),
                            status=lambda s: self.status.setText(f"Preparazione dello sfondo della mappa ({s} s)"))

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Cartella di destinazione", self.dest.text())
        if d:
            self.dest.setText(d)

    def _start(self):
        parent = Path(self.dest.text().strip() or paths.default_stories_dir())
        self.go_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.zip_box.setEnabled(False)
        self.pawn_list.setEnabled(False)
        self.bar.show()
        self.bar.setRange(0, 0)
        sel = self.selected_pawns()
        pawn_ids = None if len(sel) == self.pawn_list.count() else sel
        self._basemap, self._map_note = self._prepare_basemap(pawn_ids)
        self.status.setText("Esportazione in corso")
        self._thread = QThread(self)
        self._worker = _Worker(self.doc, self.settings, parent, self.zip_box.isChecked(), self.app_dir,
                               pawn_ids, self._basemap)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._progress)
        self._worker.finished.connect(self._done)
        self._worker.finished.connect(self._thread.quit)
        self._thread.start()

    def _progress(self, done: int, total: int, text: str):
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)
        self.status.setText(f"{text}: {done} di {total}" if total > 1 else text)

    def _done(self, res, err: str):
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Chiudi")
        self.bar.hide()
        if err:
            self.status.setText(err)
            self.status.setObjectName("warn")
            self.status.setStyleSheet("background: #FEF3C7; color: #78350F; border-radius: 6px; padding: 6px 8px;")
            self.go_btn.setEnabled(True)
            self.zip_box.setEnabled(True)
            self.pawn_list.setEnabled(True)
            return
        self.result = res
        lines = [f"Cartella creata: {res.folder}"]
        if res.zip_file:
            lines.append(f"Zip: {res.zip_file.name}")
        if not res.player_exe:
            lines.append("Il player non è incluso perché StepTrace gira da Python.")
        if self._basemap is not None or res.map_note in ("sfondo: mappa", "sfondo: planimetria"):
            lines.append("Mappa dei percorsi creata con lo sfondo.")
        elif res.map_note == "mappa e cronologia non create":
            lines.append("Mappa e cronologia non create: vedi il file Riepilogo non creato.txt.")
        else:
            lines.append("Mappa dei percorsi creata senza sfondo: " + (self._map_note or "tile non raggiungibili") + ".")
        self.status.setText("\n".join(lines))
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.open_btn.show()
        self.go_btn.hide()

    def _open_folder(self):
        if self.result:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.result.folder)))

    def reject(self):
        if self._thread and self._thread.isRunning() and not self.cancel_btn.isEnabled():
            return               # non si chiude a metà copia
        if self._thread:
            self._thread.quit()
            self._thread.wait(2000)
        super().reject()
