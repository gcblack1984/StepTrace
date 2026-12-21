"""Percorsi dell'applicazione: risorse incluse e dati dell'utente."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "StepTrace"
APP_VERSION = "1.2.0"
APP_AUTHOR = "Giovanni Ciccarese"
STORY_EXT = ".steptrace"


def resource_dir() -> Path:
    """Cartella delle risorse (web/, assets/), anche dentro l'eseguibile di PyInstaller."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "steptrace"
    return Path(__file__).resolve().parent


def web_dir() -> Path:
    return resource_dir() / "web"


def assets_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def data_dir() -> Path:
    """Cartella dei dati utente: %APPDATA%\\StepTrace su Windows."""
    override = os.environ.get("STEPTRACE_DATA_DIR")
    if override:
        root = Path(override)
    elif sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_NAME
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_NAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def icons_dir() -> Path:
    d = data_dir() / "icone"
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_stories_dir() -> Path:
    d = Path.home() / "Documents" / APP_NAME
    return d


def app_dir() -> Path:
    """Cartella del programma: quella dell'exe compilato, oppure la radice del progetto."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def examples_dir() -> Path:
    return app_dir() / "esempi"


def guide_path() -> Path | None:
    """La guida PDF distribuita accanto al programma (o in docs/ nel progetto)."""
    for p in (app_dir() / "Guida StepTrace.pdf", app_dir() / "docs" / "Guida StepTrace.pdf"):
        if p.is_file():
            return p
    return None


def is_packaged() -> bool:
    """Vero quando StepTrace gira dal pacchetto MSIX del Microsoft Store."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return rc != 15700                       # APPMODEL_ERROR_NO_PACKAGE
    except (AttributeError, OSError):
        return False


def install_examples(settings) -> list[Path]:
    """Al primo avvio copia le storie di esempio in Documenti\\StepTrace\\Esempi.

    Le storie incluse nel programma possono stare in una cartella di sola lettura (il pacchetto dello
    Store), quindi si lavora su una copia. Le copie entrano nelle storie recenti se l'elenco è vuoto.
    Restituisce i file copiati in questo avvio."""
    src = examples_dir()
    if not src.is_dir() or getattr(settings, "examples_installed", False):
        return []
    dest = default_stories_dir() / "Esempi"
    copied = []
    try:
        dest.mkdir(parents=True, exist_ok=True)
        import shutil
        for f in sorted(src.glob("*" + STORY_EXT)):
            target = dest / f.name
            if not target.exists():
                shutil.copy2(f, target)
                copied.append(target)
    except OSError:
        return copied
    settings.examples_installed = True
    if copied and not settings.recent_files:
        settings.recent_files = [str(p) for p in copied]
    return copied
