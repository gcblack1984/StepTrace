"""Sfondo per la mappa esportata, preparato con la stessa vista web della mappa del programma.

Così lo sfondo arriva con la stessa rete, gli stessi tile e la stessa cache che l'utente vede nell'editor.
Va chiamato nel thread dell'interfaccia, prima di avviare l'esportazione."""
from __future__ import annotations

import time
from urllib.parse import urlencode

from PySide6.QtCore import QEventLoop, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from .. import paths


def grab_basemap(request: dict, tile_template: str, timeout_s: float = 30.0, status=None) -> tuple[QImage | None, str]:
    """Restituisce l'immagine dello sfondo (o None) e una riga che spiega com'è andata."""
    w, h = int(request["width"]), int(request["height"])
    view = QWebEngineView()
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    view.setFixedSize(QSize(w, h))
    st = view.page().settings()
    st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
    st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
    query = urlencode({"lat": f"{request['lat']:.8f}", "lng": f"{request['lng']:.8f}", "zoom": request["zoom"],
                       "tiles": tile_template})
    url = QUrl.fromLocalFile(str(paths.web_dir() / "basemap.html"))
    url.setQuery(query)
    view.show()
    view.load(url)
    loop = QEventLoop()
    t0 = time.monotonic()
    title = ""
    while time.monotonic() - t0 < timeout_s:
        QTimer.singleShot(200, loop.quit)
        loop.exec()
        title = view.title()
        if title.startswith("pronto:"):
            break
        if status:
            status(int(time.monotonic() - t0))
    img = None
    note = ""
    if title.startswith("pronto:"):
        _, ok, bad = title.split(":")
        ok, bad = int(ok), int(bad)
        if ok:
            img = view.grab().toImage().scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation)
            note = f"sfondo della mappa: {ok} tile" + (f", {bad} non arrivati" if bad else "")
        else:
            note = "sfondo della mappa non disponibile: i tile non sono arrivati (connessione o indirizzo dei tile)"
    else:
        note = "sfondo della mappa non disponibile: tempo scaduto"
    view.close()
    view.deleteLater()
    return img, note
