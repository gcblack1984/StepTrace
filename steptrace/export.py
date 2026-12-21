"""Esportazione: una cartella con la storia e un player che riproduce soltanto quella storia.

Contenuto della cartella:
  <titolo>.steptrace           copia della storia con tutti gli allegati
  storia_impostazioni.json     tipi di pedina e di segnaposto, icone, mappa: quanto serve a chi non ha StepTrace
  icone/                       icone caricate dall'utente e usate nella storia
  player.json                  dice al programma di partire in sola riproduzione su questa storia
  StepTracePlayer.exe, _internal/   il programma (copia di StepTrace, avviato in modalità player)
  Mappa dei percorsi.png, Cronologia degli spostamenti.pdf e .csv   riepilogo stampabile (report.py)
  LEGGIMI.txt, HASH_SHA256.txt
"""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from . import paths
from .settings import MAP_LOCAL_TILES, MAP_ONLINE_OSM, OSM_URL, MapIcon, Settings
from .storage import StoryDocument, sha256_file

PLAYER_CONFIG = "player.json"
SETTINGS_FILE = "storia_impostazioni.json"
ICONS_DIR = "icone"
PLAYER_EXE = "StepTracePlayer.exe"
APP_EXE = "StepTrace.exe"
_STORED = {".jpg", ".jpeg", ".png", ".mp4", ".mov", ".mkv", ".avi", ".mp3", ".m4a", ".zip", ".steptrace",
           ".dll", ".pyd", ".exe", ".pak", ".dat", ".bin"}

Progress = Callable[[int, int, str], None]     # fatti, totale, descrizione


class ExportError(Exception):
    pass


@dataclass
class ExportResult:
    folder: Path
    story_file: Path
    player_exe: Optional[Path]
    zip_file: Optional[Path]
    map_note: str = ""


def safe_name(text: str, fallback: str = "storia") -> str:
    name = re.sub(r"[^\w .\-]+", "", text or "", flags=re.UNICODE).strip(" .")
    return name[:80] or fallback


def unique_folder(parent: Path, name: str) -> Path:
    p = parent / name
    n = 2
    while p.exists():
        p = parent / f"{name} ({n})"
        n += 1
    return p


def running_app_dir() -> Optional[Path]:
    """Cartella dell'eseguibile StepTrace, se il programma gira come exe (PyInstaller)."""
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


def settings_snapshot(settings: Settings, doc: StoryDocument, icons_src: Path, icons_dest: Path) -> dict:
    """Impostazioni che servono al player; copia le icone caricate usate dalle annotazioni."""
    used = {a.icon_id for a in doc.story.annotations if a.kind == "icon"}
    icons: list[MapIcon] = []
    for ic in settings.map_icons:
        if ic.source.startswith("builtin:"):
            icons.append(ic)
        elif ic.id in used and (icons_src / ic.source).is_file():
            icons_dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(icons_src / ic.source, icons_dest / ic.source)
            icons.append(ic)
    online = settings.map_source != MAP_LOCAL_TILES
    return {
        "pawn_types": [asdict(t) for t in settings.pawn_types],
        "marker_types": [asdict(t) for t in settings.marker_types],
        "map_icons": [asdict(i) for i in icons],
        "map_source": MAP_ONLINE_OSM,                    # i tile offline restano sul PC di chi esporta
        "tile_url": settings.tile_url if online else OSM_URL,
        "overlap_distance_m": settings.overlap_distance_m,
        "overlap_minutes": settings.overlap_minutes,
        "splash_seconds": 3.0,
    }


def _copy_app(app_dir: Path, dest: Path, progress: Optional[Progress]) -> Path:
    exe = app_dir / APP_EXE
    if not exe.is_file():
        raise ExportError(f"Non trovo {APP_EXE} nella cartella del programma ({app_dir}).")
    files = [p for p in app_dir.rglob("*") if p.is_file() and p != exe and p.name != PLAYER_CONFIG]
    total = len(files) + 1
    for n, src in enumerate(files, start=1):
        rel = src.relative_to(app_dir)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)
        if progress and (n % 25 == 0 or n == total - 1):
            progress(n, total, "Copia del player")
    player = dest / PLAYER_EXE
    shutil.copy2(exe, player)
    if progress:
        progress(total, total, "Copia del player")
    return player


def _readme(title: str, story_name: str, has_player: bool, plan: bool) -> str:
    lines = [
        f"StepTrace - {title}",
        "",
        "Questa cartella contiene una storia ricostruita con StepTrace e il programma per riprodurla.",
        "",
        "Come si apre",
    ]
    if has_player:
        lines += ["  Fai doppio clic su StepTracePlayer.exe. La storia parte da sola, non serve installare nulla.",
                  "  Il player mostra soltanto questa storia e non permette di modificarla."]
    else:
        lines += [f"  Apri {story_name} con StepTrace (dalla dashboard, Riproduci o Modifica)."]
    lines += [
        "",
        "Comandi",
        "  Barra spaziatrice: avvia e mette in pausa.",
        "  Frecce destra e sinistra: step successivo o precedente.",
        "  Clic sulla timeline: va a quel momento.",
        "  Quando una pedina arriva a un segnaposto l'animazione si ferma: Visualizza tracce apre foto, video e audio,",
        "  Continua riproduzione riparte senza aprirli.",
        "",
        "Requisiti",
        "  Windows 10 o 11 a 64 bit.",
    ]
    if not plan:
        lines.append("  Connessione a internet per vedere lo sfondo della mappa (OpenStreetMap). Senza rete le pedine "
                     "e i percorsi si vedono comunque, su sfondo neutro.")
    lines += [
        "",
        "Contenuto",
        f"  {story_name}: la storia con tutti i file allegati.",
        "  Mappa dei percorsi.png: la mappa con i percorsi di tutte le pedine e i segnaposti numerati.",
        "  Cronologia degli spostamenti.pdf: la mappa, il riepilogo per pedina e la tabella di tutti gli step.",
        "  Cronologia degli spostamenti.csv: la stessa tabella, da aprire con Excel.",
        f"  {SETTINGS_FILE} (e la cartella {ICONS_DIR}, se presente): tipi di pedina, segnaposti e icone usati nella storia.",
        "  HASH_SHA256.txt: impronta SHA-256 di ogni file, per verificarne l'integrità.",
        "",
        f"Esportato con StepTrace {paths.APP_VERSION} di {paths.APP_AUTHOR}.",
    ]
    return "\r\n".join(lines) + "\r\n"


def _hash_list(doc: StoryDocument, story_file: Path, player: Optional[Path], extra: tuple = ()) -> str:
    rows = ["Impronte SHA-256", "", f"{sha256_file(story_file)}  {story_file.name}"]
    if player:
        rows.append(f"{sha256_file(player)}  {player.name}")
    for f in extra:
        rows.append(f"{sha256_file(f)}  {f.name}")
    rows += ["", f"File allegati dentro {story_file.name}:"]
    for a in sorted(doc.story.attachments.values(), key=lambda x: x.filename.lower()):
        rows.append(f"{a.sha256}  {a.filename}")
    return "\r\n".join(rows) + "\r\n"


def _zip_folder(folder: Path, progress: Optional[Progress]) -> Path:
    target = folder.parent / (folder.name + ".zip")
    files = [p for p in folder.rglob("*") if p.is_file()]
    tmp = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", allowZip64=True) as z:
        for n, p in enumerate(files, start=1):
            ctype = zipfile.ZIP_STORED if p.suffix.lower() in _STORED else zipfile.ZIP_DEFLATED
            z.write(p, f"{folder.name}/{p.relative_to(folder).as_posix()}", compress_type=ctype)
            if progress and (n % 25 == 0 or n == len(files)):
                progress(n, len(files), "Creazione dello zip")
    tmp.replace(target)
    return target


def export_story(doc: StoryDocument, settings: Settings, parent: Path, make_zip: bool = False,
                 app_dir: Optional[Path] = None, progress: Optional[Progress] = None,
                 icons_src: Optional[Path] = None, pawn_ids: Optional[set] = None,
                 basemap=None) -> ExportResult:
    """pawn_ids: pedine da mettere nella mappa e nella cronologia (None = tutte).
    basemap: sfondo della mappa già preparato dall'interfaccia (QImage), se c'è."""
    title = doc.story.title or "Storia"
    folder = unique_folder(Path(parent), safe_name(title) + " - StepTrace")
    folder.mkdir(parents=True)
    try:
        if progress:
            progress(0, 1, "Copia della storia")
        story_name = safe_name(title) + paths.STORY_EXT
        story_file = doc.save_copy(folder / story_name)
        snap = settings_snapshot(settings, doc, icons_src or paths.icons_dir(), folder / ICONS_DIR)
        (folder / SETTINGS_FILE).write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            from . import report
            extra, map_note = report.write_report(doc, settings, folder, progress, pawn_ids=pawn_ids, basemap=basemap)
        except Exception as e:                   # il riepilogo non deve far fallire l'esportazione
            extra, map_note = [], "mappa e cronologia non create"
            (folder / "Riepilogo non creato.txt").write_text(f"Mappa e cronologia non create: {e}\r\n", encoding="utf-8-sig")
        player = _copy_app(app_dir, folder, progress) if app_dir else None
        cfg = {"story": story_name, "settings": SETTINGS_FILE, "icons": ICONS_DIR, "title": title,
               "app_version": paths.APP_VERSION}
        (folder / PLAYER_CONFIG).write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        plan = doc.story.background.kind == "plan"
        (folder / "LEGGIMI.txt").write_text(_readme(title, story_name, bool(player), plan), encoding="utf-8-sig")
        (folder / "HASH_SHA256.txt").write_text(_hash_list(doc, story_file, player, extra), encoding="utf-8-sig")
        zip_file = _zip_folder(folder, progress) if make_zip else None
    except (OSError, ExportError) as e:
        shutil.rmtree(folder, ignore_errors=True)
        if isinstance(e, ExportError):
            raise
        raise ExportError(f"Esportazione non riuscita: {getattr(e, 'strerror', None) or e}") from e
    return ExportResult(folder, story_file, player, zip_file, map_note)


# ---------------------------------------------------------------- lato player
def find_player_folder(argv: list[str]) -> Optional[Path]:
    """Cartella di esportazione da riprodurre, se il programma deve partire come player.

    Da exe: player.json accanto all'eseguibile. Da sorgente: --player <cartella>."""
    import sys
    if "--player" in argv:
        i = argv.index("--player")
        if i + 1 < len(argv):
            p = Path(argv[i + 1])
            return p if (p / PLAYER_CONFIG).is_file() else None
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        if (base / PLAYER_CONFIG).is_file():
            return base
    return None


def load_player_config(folder: Path) -> tuple[dict, Settings]:
    cfg = json.loads((folder / PLAYER_CONFIG).read_text(encoding="utf-8"))
    sfile = folder / cfg.get("settings", SETTINGS_FILE)
    settings = Settings.from_dict(json.loads(sfile.read_text(encoding="utf-8"))) if sfile.is_file() else Settings.from_dict({})
    return cfg, settings


def player_story_path(folder: Path, cfg: dict) -> Path:
    p = folder / cfg.get("story", "")
    if p.is_file():
        return p
    found = sorted(folder.glob("*" + paths.STORY_EXT))
    if not found:
        raise ExportError("Nella cartella non c'è nessuna storia da riprodurre.")
    return found[0]

