"""Dashboard: Nuovo, Modifica, Riproduci, Impostazioni e storie recenti."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFile, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QMenu, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import paths, storage
from ..settings import Settings, save_settings
from .common import TopBar, fmt_dt, muted, page_widget
from .style import ACCENT, svg_icon

ICONS = {
    "new": "M5 3h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2zM12 8v8M8 12h8",
    "edit": "M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4",
    "play": "M12 3a9 9 0 100 18 9 9 0 000-18zM10 8.5v7l6-3.5z",
    "settings": "M4 7h10M18 7h2M4 17h4M12 17h8M16 5a2 2 0 100 4 2 2 0 000-4zM10 15a2 2 0 100 4 2 2 0 000-4z",
}


class Dashboard(QWidget):
    new_story = Signal()
    open_story = Signal(str)     # percorso, oppure "" per scegliere il file
    play_story = Signal()
    play_path = Signal(str)
    export_path = Signal(str)
    open_settings = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        root = page_widget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(TopBar(paths.APP_NAME, "Dashboard"))

        body = QWidget()
        body.setMaximumWidth(1120)
        b = QVBoxLayout(body)
        b.setContentsMargins(24, 32, 24, 24)
        b.setSpacing(20)
        h1 = QLabel("Cosa vuoi fare?")
        h1.setObjectName("h1")
        b.addWidget(h1)
        intro = QHBoxLayout()
        intro.addWidget(muted("Crea una nuova storia, riprendi una esistente o riproduci l'animazione. "
                              "Le storie di esempio sono in Documenti\\StepTrace\\Esempi."), 1)
        guide = paths.guide_path()
        if guide:
            gb = QPushButton("Guida (PDF)")
            gb.setToolTip("Apre la guida all'uso di StepTrace")
            gb.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(guide))))
            intro.addWidget(gb)
        b.addLayout(intro)

        grid = QGridLayout()
        grid.setSpacing(14)
        tiles = [
            ("Nuovo", "Titolo, periodo, sfondo e storyboard degli spostamenti", "new", self.new_story.emit),
            ("Modifica", "Apri una storia salvata e cambia step, segnaposti o allegati", "edit",
             lambda: self.open_story.emit("")),
            ("Riproduci", "Animazione sulla mappa con la barra temporale", "play", self.play_story.emit),
            ("Impostazioni", "Tipi di pedina e di segnaposto, icone, mappa", "settings", self.open_settings.emit),
        ]
        self.tiles = {}
        for i, (title, desc, icon, fn) in enumerate(tiles):
            btn = QPushButton(svg_icon(ICONS[icon], ACCENT, 40), f"  {title}\n  {desc}")
            btn.setObjectName("tile")
            btn.setIconSize(QSize(40, 40))
            btn.setMinimumHeight(110)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(fn)
            grid.addWidget(btn, i // 2, i % 2)
            self.tiles[title] = btn
        b.addLayout(grid)

        h2 = QLabel("Storie recenti")
        h2.setObjectName("h2")
        b.addWidget(h2)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Titolo", "Periodo", "Pedine", "Azioni"])
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.itemSelectionChanged.connect(self._sel_changed)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self.table, activated=self._delete_selected)
        self.is_open = lambda path: False        # la finestra principale dice se una storia è aperta nell'editor
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.doubleClicked.connect(self._open_selected)
        b.addWidget(self.table, 1)
        under = QHBoxLayout()
        self.del_btn = QPushButton("Elimina selezionate")
        self.del_btn.setObjectName("danger")
        self.del_btn.setToolTip("Toglie le storie selezionate dall'elenco o sposta i file nel Cestino (tasto Canc)")
        self.del_btn.clicked.connect(self._delete_selected)
        self.del_btn.setEnabled(False)
        self.empty = muted("Nessuna storia recente. Le storie che salvi o apri compaiono qui. "
                           "Con il tasto destro su una riga puoi aprirne la cartella o toglierla dall'elenco.")
        under.addWidget(self.empty, 1)
        under.addWidget(self.del_btn)
        b.addLayout(under)

        center = QHBoxLayout()
        center.addStretch(1)
        center.addWidget(body, 100)
        center.addStretch(1)
        lay.addLayout(center, 1)
        self.refresh()

    def refresh(self):
        files = [f for f in self.settings.recent_files if Path(f).is_file()]
        self.table.setRowCount(0)
        for f in files:
            info = storage.peek(f)
            if not info:
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            title = QTableWidgetItem(info["title"] or "(senza titolo)")
            title.setData(Qt.ItemDataRole.UserRole, f)
            self.table.setItem(r, 0, title)
            self.table.setItem(r, 1, QTableWidgetItem(f"{fmt_dt(info['start'])} – {fmt_dt(info['end'])[11:]}"))
            self.table.setItem(r, 2, QTableWidgetItem(str(info["pawns"])))
            title.setToolTip(f)
            acts = QWidget()
            al = QHBoxLayout(acts)
            al.setContentsMargins(4, 2, 4, 2)
            al.setSpacing(6)
            for text, sig in (("Modifica", self.open_story), ("Riproduci", self.play_path), ("Esporta", self.export_path)):
                btn = QPushButton(text)
                btn.setStyleSheet("padding: 3px 10px;")
                btn.clicked.connect(lambda _=False, s=sig, p=f: s.emit(p))
                al.addWidget(btn)
            rm = QPushButton("Elimina")
            rm.setObjectName("danger")
            rm.setStyleSheet("padding: 3px 10px;")
            rm.clicked.connect(lambda _=False, p=f: self._delete([p]))
            al.addWidget(rm)
            self.table.setCellWidget(r, 3, acts)
            self.table.setRowHeight(r, 40)
        self.empty.setText("Nessuna storia recente. Le storie che salvi o apri compaiono qui." if self.table.rowCount() == 0
                           else "Doppio clic per modificare. Con Ctrl o Maiusc selezioni più storie da eliminare "
                                "insieme. Tasto destro per aprire la cartella.")
        self._sel_changed()

    def _path_at(self, row: int) -> str:
        return self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) if row >= 0 else ""

    def _menu(self, pos):
        row = self.table.rowAt(pos.y())
        path = self._path_at(row)
        if not path:
            return
        m = QMenu(self)
        m.addAction("Modifica", lambda: self.open_story.emit(path))
        m.addAction("Riproduci", lambda: self.play_path.emit(path))
        m.addAction("Esporta", lambda: self.export_path.emit(path))
        m.addSeparator()
        m.addAction("Apri la cartella", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent))))
        m.addAction("Togli dall'elenco", lambda: self._forget(path))
        m.addAction("Elimina…", lambda: self._delete([path]))
        m.exec(self.table.viewport().mapToGlobal(pos))

    def _forget(self, path: str):
        self._forget_many([path])

    def _forget_many(self, paths_: list[str]):
        gone = set(paths_)
        self.settings.recent_files = [r for r in self.settings.recent_files if r not in gone]
        save_settings(self.settings)
        self.refresh()

    def _selected_paths(self) -> list[str]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [p for p in (self._path_at(r) for r in rows) if p]

    def _sel_changed(self):
        n = len(self._selected_paths())
        self.del_btn.setEnabled(n > 0)
        self.del_btn.setText("Elimina selezionate" if n != 1 else "Elimina selezionata")

    def _delete_selected(self):
        paths_ = self._selected_paths()
        if paths_:
            self._delete(paths_)

    def _delete(self, paths_: list[str]):
        """Chiede se togliere le storie solo dall'elenco o spostare anche i file nel Cestino."""
        names = []
        for p in paths_:
            info = storage.peek(p)
            names.append(f"• {(info or {}).get('title') or Path(p).name}  ({Path(p).name})")
        one = len(paths_) == 1
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setStyleSheet("QLabel { min-width: 440px; }")
        box.setWindowTitle("Elimina storia" if one else "Elimina storie")
        box.setText(("Cosa vuoi fare con questa storia?" if one else f"Cosa vuoi fare con queste {len(paths_)} storie?")
                    + "\n\n" + "\n".join(names[:12]) + ("\n…" if len(names) > 12 else ""))
        box.setInformativeText("Togli dall'elenco lascia il file dov'è. Sposta nel Cestino toglie anche il file, "
                               "che resta recuperabile dal Cestino di Windows.")
        forget = box.addButton("Togli dall'elenco", QMessageBox.ButtonRole.AcceptRole)
        trash = box.addButton("Sposta nel Cestino", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Annulla", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is forget:
            self._forget_many(paths_)
        elif clicked is trash:
            self._trash(paths_)

    def _trash(self, paths_: list[str]):
        done, problems = [], []
        for p in paths_:
            if self.is_open(p):
                problems.append(f"{Path(p).name}: è aperta nell'editor. Chiudila e riprova.")
                continue
            if not Path(p).exists():
                done.append(p)
                continue
            ok = QFile.moveToTrash(p)
            if isinstance(ok, tuple):            # alcune versioni restituiscono (esito, percorso nel cestino)
                ok = ok[0]
            if ok:
                done.append(p)
            else:
                problems.append(f"{Path(p).name}: non è stato possibile spostarla nel Cestino.")
        if done:
            self._forget_many(done)
        if problems:
            QMessageBox.warning(self, "Elimina storie", "\n".join(problems))

    def _open_selected(self, *_):
        r = self.table.currentRow()
        if r >= 0:
            self.open_story.emit(self.table.item(r, 0).data(Qt.ItemDataRole.UserRole))
