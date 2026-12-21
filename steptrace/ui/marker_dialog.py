"""Finestra del segnaposto: scorre foto, video e audio allegati e mostra le informazioni."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..model import KIND_AUDIO, KIND_PHOTO, KIND_VIDEO
from .common import muted
from .style import svg_icon

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    HAS_MEDIA = True
except ImportError:            # senza Qt Multimedia i file si aprono con il programma di Windows
    HAS_MEDIA = False

KIND_LABEL = {KIND_PHOTO: "Foto", KIND_VIDEO: "Video", KIND_AUDIO: "Audio"}


def _fmt_ms(ms: int) -> str:
    s = max(0, ms // 1000)
    return f"{s // 60:02d}:{s % 60:02d}"


class _Photo(QLabel):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(200, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background: #1F2328; border-radius: 8px; color: #C9CDD2;")
        self._pm = QPixmap()

    def set_file(self, path: str):
        self._pm = QPixmap(path)
        if self._pm.isNull():
            self.setText("Non riesco a mostrare questa immagine.\nUsa Apri con il programma predefinito.")
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        if not self._pm.isNull():
            self.setPixmap(self._pm.scaled(self.size() - QSize(8, 8), Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))


class MarkerDialog(QDialog):
    resume_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Segnaposto")
        self.resize(900, 660)
        self.files: list[dict] = []
        self.paths: dict[str, str] = {}
        self.i = 0
        v = QVBoxLayout(self)
        v.setSpacing(10)
        self.head = QLabel()
        self.head.setObjectName("muted")
        self.title = QLabel()
        self.title.setObjectName("h2")
        v.addWidget(self.head)
        v.addWidget(self.title)

        nav = QHBoxLayout()
        self.prev_btn = QPushButton(svg_icon("M15 6l-6 6 6 6", "#16191D", 16), "")
        self.prev_btn.setToolTip("File precedente")
        self.prev_btn.clicked.connect(lambda: self.show_file(self.i - 1))
        self.next_btn = QPushButton(svg_icon("M9 6l6 6-6 6", "#16191D", 16), "")
        self.next_btn.setToolTip("File successivo")
        self.next_btn.clicked.connect(lambda: self.show_file(self.i + 1))
        self.chips = QHBoxLayout()
        self.chips.setSpacing(4)
        self.counter = muted("")
        nav.addWidget(self.prev_btn)
        nav.addLayout(self.chips, 1)
        nav.addWidget(self.counter)
        nav.addWidget(self.next_btn)
        v.addLayout(nav)

        self.stack = QStackedWidget()
        self.photo = _Photo()
        self.stack.addWidget(self.photo)
        self.media_box = QWidget()
        mb = QVBoxLayout(self.media_box)
        mb.setContentsMargins(0, 0, 0, 0)
        self.audio_lbl = QLabel()
        self.audio_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.audio_lbl.setStyleSheet("background: #F3F4F1; border-radius: 8px; font-size: 12pt;")
        self.audio_lbl.setMinimumHeight(120)
        if HAS_MEDIA:
            self.video = QVideoWidget()
            self.video.setStyleSheet("background: #000;")
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.player.setAudioOutput(self.audio)
            self.player.setVideoOutput(self.video)
            self.player.positionChanged.connect(self._pos_changed)
            self.player.durationChanged.connect(self._dur_changed)
            self.player.playbackStateChanged.connect(self._state_changed)
            self.player.errorOccurred.connect(self._media_error)
            mb.addWidget(self.video, 1)
        mb.addWidget(self.audio_lbl)
        ctr = QHBoxLayout()
        self.pp_btn = QPushButton()
        self.pp_btn.setFixedWidth(44)
        self.pp_btn.clicked.connect(self._toggle_media)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.sliderMoved.connect(lambda ms: HAS_MEDIA and self.player.setPosition(ms))
        self.time_lbl = muted("00:00 / 00:00")
        ctr.addWidget(self.pp_btn)
        ctr.addWidget(self.slider, 1)
        ctr.addWidget(self.time_lbl)
        mb.addLayout(ctr)
        self.stack.addWidget(self.media_box)
        self.other = QLabel()
        self.other.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.other.setWordWrap(True)
        self.stack.addWidget(self.other)
        v.addWidget(self.stack, 1)

        self.file_lbl = QLabel()
        self.file_lbl.setStyleSheet("font-family: Consolas, monospace; color: #3D434A;")
        self.desc_lbl = muted("")
        v.addWidget(self.file_lbl)
        v.addWidget(self.desc_lbl)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("background: #F7F7F5; border-radius: 6px; padding: 8px 10px;")
        v.addWidget(self.info)

        bot = QHBoxLayout()
        open_ext = QPushButton("Apri con il programma predefinito")
        open_ext.clicked.connect(self._open_external)
        bot.addWidget(open_ext)
        bot.addStretch(1)
        close = QPushButton("Chiudi")
        close.clicked.connect(self.close)
        cont = QPushButton("Continua animazione")
        cont.setObjectName("primary")
        cont.clicked.connect(self._resume)
        bot.addWidget(close)
        bot.addWidget(cont)
        v.addLayout(bot)
        self._state_changed()

    # ---- contenuto
    def show_marker(self, head: str, title: str, info: str, files: list[dict], paths: dict[str, str]):
        self.head.setText(head)
        self.title.setText(title)
        self.info.setText(info)
        self.info.setVisible(bool(info))
        self.files, self.paths = files, paths
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._chip_btns = []
        for k, f in enumerate(files):
            b = QPushButton(KIND_LABEL.get(f["kind"], "File"))
            b.setCheckable(True)
            b.setToolTip(f["name"])
            b.clicked.connect(lambda _=False, n=k: self.show_file(n))
            self.chips.addWidget(b)
            self._chip_btns.append(b)
        self.chips.addStretch(1)
        multi = len(files) > 1
        for w in (self.prev_btn, self.next_btn):
            w.setVisible(multi)
        if files:
            self.show_file(0)
        else:
            self._stop()
            self.other.setText("Nessun file allegato a questo segnaposto.")
            self.stack.setCurrentWidget(self.other)
            self.file_lbl.setText("")
            self.desc_lbl.setText("")
            self.counter.setText("")
        self.show()
        self.raise_()
        self.activateWindow()

    def show_file(self, k: int):
        if not self.files:
            return
        self.i = k % len(self.files)
        f = self.files[self.i]
        path = self.paths.get(f["id"], "")
        for n, b in enumerate(self._chip_btns):
            b.setChecked(n == self.i)
        self.counter.setText(f"{self.i + 1} di {len(self.files)}")
        self.file_lbl.setText(f["name"])
        self.desc_lbl.setText(f.get("desc", ""))
        self.desc_lbl.setVisible(bool(f.get("desc")))
        self._stop()
        if f["kind"] == KIND_PHOTO:
            self.photo.set_file(path)
            self.stack.setCurrentWidget(self.photo)
        elif f["kind"] in (KIND_VIDEO, KIND_AUDIO) and HAS_MEDIA:
            is_video = f["kind"] == KIND_VIDEO
            self.video.setVisible(is_video)
            self.audio_lbl.setVisible(not is_video)
            self.audio_lbl.setText(f"Audio · {f['name']}")
            self.player.setSource(QUrl.fromLocalFile(path))
            self.stack.setCurrentWidget(self.media_box)
            self.player.play()
        else:
            self.other.setText(f"{f['name']}\n\nQuesto file si apre con il programma predefinito di Windows.")
            self.stack.setCurrentWidget(self.other)

    # ---- lettore
    def _toggle_media(self):
        if not HAS_MEDIA:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _state_changed(self, *_):
        playing = HAS_MEDIA and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.pp_btn.setIcon(svg_icon("M6 5h4v14H6zM14 5h4v14h-4z" if playing else "M7 4v16l13-8z", "#16191D", 16))

    def _pos_changed(self, ms: int):
        if not self.slider.isSliderDown():
            self.slider.setValue(ms)
        self.time_lbl.setText(f"{_fmt_ms(ms)} / {_fmt_ms(self.player.duration())}")

    def _dur_changed(self, ms: int):
        self.slider.setRange(0, ms)

    def _media_error(self, *_):
        f = self.files[self.i] if self.files else {"name": ""}
        self.other.setText(f"Non riesco a riprodurre {f['name']} qui.\nUsa Apri con il programma predefinito.")
        self.stack.setCurrentWidget(self.other)

    def _stop(self):
        if HAS_MEDIA:
            self.player.stop()
            self.player.setSource(QUrl())

    def _open_external(self):
        if self.files:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.paths.get(self.files[self.i]["id"], "")))

    def _resume(self):
        self._stop()
        self.hide()
        self.resume_requested.emit()

    def closeEvent(self, e):
        self._stop()
        super().closeEvent(e)
