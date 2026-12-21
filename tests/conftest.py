"""Un'applicazione Qt senza finestre per i test che disegnano (mappa e PDF dell'esportazione)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["STEPTRACE_NO_TILES"] = "1"

from PySide6.QtGui import QGuiApplication  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
