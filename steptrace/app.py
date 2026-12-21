"""Avvio di StepTrace: splash, poi finestra principale al centro dello schermo."""
from __future__ import annotations

import sys


def main() -> int:
    # QtWebEngine va importato prima di creare QApplication
    from PySide6 import QtWebEngineWidgets  # noqa: F401
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import paths
    from .ui.main_window import MainWindow
    from .ui.splash import Splash
    from .ui.style import QSS

    if sys.platform == "win32" and not paths.is_packaged():   # nel pacchetto MSIX l'identità la dà Windows
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CiccareseGiovanni.StepTrace")
        except (AttributeError, OSError):
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(paths.APP_NAME)
    app.setApplicationVersion(paths.APP_VERSION)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    ico = paths.assets_dir() / "steptrace.ico"
    if ico.is_file():
        app.setWindowIcon(QIcon(str(ico)))

    holder = {}
    from .export import find_player_folder
    player_dir = find_player_folder(sys.argv)
    if player_dir:
        return _run_player(app, player_dir, holder)
    splash = Splash()

    def open_main(settings):
        from .settings import save_settings
        if paths.install_examples(settings) or not settings.examples_installed:
            settings.examples_installed = True
            try:
                save_settings(settings)
            except OSError:
                pass
        win = MainWindow(settings)
        holder["win"] = win
        win.show_centered()
        if splash.problems:
            QMessageBox.warning(win, paths.APP_NAME, "\n".join(splash.problems))
        # un file .steptrace passato da riga di comando (doppio clic) si apre subito
        args = [a for a in sys.argv[1:] if a.lower().endswith(paths.STORY_EXT)]
        if args:
            win.open_story(args[0])

    splash.done.connect(open_main)
    splash.start()
    return app.exec()


def _run_player(app, folder, holder) -> int:
    """Player esportato: splash, poi la storia della cartella in sola riproduzione."""
    from PySide6.QtWidgets import QMessageBox

    from .export import ExportError, load_player_config, player_story_path
    from .storage import StoryDocument, StoryFileError
    from .ui.player_window import PlayerWindow
    from .ui.splash import Splash

    try:
        cfg, settings = load_player_config(folder)
    except (OSError, ValueError) as e:
        QMessageBox.critical(None, "StepTrace Player", f"Configurazione del player illeggibile: {e}")
        return 1
    title = cfg.get("title", "")
    splash = Splash(loader=lambda: settings, subtitle=title or "Riproduzione della storia")

    def open_player(_):
        try:
            doc = StoryDocument.open(player_story_path(folder, cfg), verify=False)
        except (StoryFileError, ExportError) as e:
            QMessageBox.critical(None, "StepTrace Player", str(e))
            app.quit()
            return
        win = PlayerWindow(doc, settings, folder / cfg.get("icons", "icone"))
        holder["win"] = win
        win.show_centered()

    splash.done.connect(open_player)
    splash.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
