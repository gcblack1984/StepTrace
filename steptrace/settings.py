"""Impostazioni dell'applicazione, salvate in impostazioni.json nella cartella dati."""
from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from . import paths
from .model import new_id

# Icone predefinite (tracciati SVG 24x24) per tipi di pedina, segnaposto e mappa
BUILTIN_ICONS = {
    "pedone": "M12 2.5a2.5 2.5 0 110 5 2.5 2.5 0 010-5zM12 8v7M12 15l-3 6M12 15l3 6M8 11h8",
    "auto": "M3 16v-4l2-5h14l2 5v4H3zM7 15a2 2 0 100 4 2 2 0 000-4zM17 15a2 2 0 100 4 2 2 0 000-4z",
    "moto": "M6 14a3 3 0 100 6 3 3 0 000-6zM18 14a3 3 0 100 6 3 3 0 000-6zM6 17l4-8h5l3 8M10 9H8",
    "furgone": "M2 7h13v9H2zM15 10h4l3 3v3h-7M6 16a2 2 0 100 4 2 2 0 000-4zM18 16a2 2 0 100 4 2 2 0 000-4z",
    "telecamera": "M3 7h12v10H3zM15 10l6-3v10l-6-3",
    "testimone": "M9 3h6v11H9zM5 11a7 7 0 0014 0M12 18v3",
    "punto": "M5 21V4h11l-2 4 2 4H5",
    "cella": "M5 12a7 7 0 0114 0M2 12h3M19 12h3M12 5V2M12 10a2 2 0 100 4 2 2 0 000-4z",
    "casa": "M3 11l9-7 9 7v9h-6v-6H9v6H3z",
    "negozio": "M4 9h16l-1-5H5zM5 9v11h14V9M9 20v-6h6v6",
    "bancomat": "M3 6h18v12H3zM3 10h18M7 15h4",
    "benzina": "M5 21V4h9v17M5 11h9M14 8l4 3v7a1.5 1.5 0 003 0v-7",
    "parcheggio": "M5 3h14v18H5zM10 17V7h3a3 3 0 010 6h-3",
    "scuola": "M2 9l10-5 10 5-10 5zM6 11v5c2 2 10 2 12 0v-5",
}

CATEGORY_PERSON = "persona"
CATEGORY_VEHICLE = "veicolo"

MAP_ONLINE_OSM = "osm"
MAP_LOCAL_TILES = "local"

OSM_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


@dataclass
class PawnType:
    id: str
    name: str
    category: str
    color: str
    icon: str        # chiave di BUILTIN_ICONS o nome file in icons_dir()


@dataclass
class MarkerType:
    id: str
    name: str
    icon: str
    orientable: bool = False
    default_aperture: float = 60.0
    default_range_m: float = 50.0
    allowed_kinds: list[str] = field(default_factory=lambda: ["foto", "video", "audio"])


@dataclass
class MapIcon:
    id: str
    name: str
    source: str      # "builtin:<chiave>" oppure nome file in icons_dir()


@dataclass
class Settings:
    pawn_types: list[PawnType] = field(default_factory=list)
    marker_types: list[MarkerType] = field(default_factory=list)
    map_icons: list[MapIcon] = field(default_factory=list)
    map_source: str = MAP_ONLINE_OSM
    tile_url: str = OSM_URL
    local_tiles_dir: str = ""
    attachments_dir: str = ""
    overlap_distance_m: float = 30.0
    overlap_minutes: float = 2.0
    splash_seconds: float = 3.0
    recent_files: list[str] = field(default_factory=list)
    examples_installed: bool = False

    # ---- consultazione
    def pawn_type(self, type_id: str) -> Optional[PawnType]:
        return next((t for t in self.pawn_types if t.id == type_id), None)

    def marker_type(self, type_id: str) -> Optional[MarkerType]:
        return next((t for t in self.marker_types if t.id == type_id), None)

    def add_recent(self, path: str, limit: int = 10) -> None:
        p = str(Path(path))
        self.recent_files = [p] + [r for r in self.recent_files if r != p]
        del self.recent_files[limit:]

    def tile_template(self) -> str:
        if self.map_source == MAP_LOCAL_TILES and self.local_tiles_dir:
            return Path(self.local_tiles_dir).as_uri() + "/{z}/{x}/{y}.png"
        return self.tile_url or OSM_URL

    def import_icon(self, source_file: str, name: str) -> MapIcon:
        """Copia un'icona SVG o PNG nella cartella dati e la aggiunge all'elenco."""
        src = Path(source_file)
        if src.suffix.lower() not in {".svg", ".png"}:
            raise ValueError("Sono ammesse solo icone SVG o PNG.")
        icon_id = new_id()
        dest = paths.icons_dir() / f"{icon_id}{src.suffix.lower()}"
        shutil.copy2(src, dest)
        icon = MapIcon(icon_id, name or src.stem, dest.name)
        self.map_icons.append(icon)
        return icon

    # ---- persistenza
    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Settings":
        base = default_settings()
        s = Settings(
            pawn_types=[PawnType(**t) for t in d.get("pawn_types", [])] or base.pawn_types,
            marker_types=[MarkerType(**t) for t in d.get("marker_types", [])] or base.marker_types,
            map_icons=[MapIcon(**t) for t in d.get("map_icons", [])] or base.map_icons,
        )
        for key in ("map_source", "tile_url", "local_tiles_dir", "attachments_dir", "overlap_distance_m",
                    "overlap_minutes", "splash_seconds", "recent_files", "examples_installed"):
            if key in d:
                setattr(s, key, d[key])
        return s


def default_settings() -> Settings:
    return Settings(
        pawn_types=[
            PawnType("pedone", "Pedone", CATEGORY_PERSON, "#1D4ED8", "pedone"),
            PawnType("auto", "Autovettura", CATEGORY_VEHICLE, "#C2410C", "auto"),
            PawnType("moto", "Motociclo", CATEGORY_VEHICLE, "#6D28D9", "moto"),
            PawnType("furgone", "Furgone", CATEGORY_VEHICLE, "#047857", "furgone"),
        ],
        marker_types=[
            MarkerType("telecamera", "Telecamera", "telecamera", True, 60, 40, ["foto", "video"]),
            MarkerType("testimone", "Testimone", "testimone", allowed_kinds=["audio", "foto", "video"]),
            MarkerType("punto", "Punto di interesse", "punto"),
            MarkerType("cella", "Cella telefonica", "cella", True, 120, 800, ["audio", "foto"]),
        ],
        map_icons=[MapIcon(k, k.capitalize(), f"builtin:{k}") for k in
                   ("casa", "negozio", "bancomat", "benzina", "parcheggio", "scuola")],
    )


def settings_path() -> Path:
    return paths.data_dir() / "impostazioni.json"


def load_settings() -> Settings:
    p = settings_path()
    if p.exists():
        try:
            return Settings.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except (ValueError, TypeError, KeyError):
            # file rovinato: si tiene una copia e si riparte dai predefiniti
            p.replace(p.with_suffix(".json.bak"))
    s = default_settings()
    save_settings(s)
    return s


def save_settings(s: Settings) -> None:
    p = settings_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
