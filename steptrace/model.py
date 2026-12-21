"""Modello dati di una storia StepTrace.

Una storia contiene pedine, step ordinati nel tempo, segnaposti con allegati,
i tratti tra gli step (disegnati, da GPS o a salto), annotazioni sulla mappa e
l'elenco degli allegati con il loro hash.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional

FORMAT_VERSION = 1

# Tipi di sfondo
BG_MAP = "map"
BG_PLAN = "plan"

# Azioni di aggancio su uno step
LINK_NONE = "none"
LINK_HOOK = "hook"      # da questo step la pedina si muove con un'altra
LINK_UNHOOK = "unhook"  # da questo step la pedina torna indipendente

# Modo del tratto che parte da uno step
SEG_JUMP = "jump"
SEG_DRAWN = "drawn"
SEG_GPS = "gps"

# Tipi di allegato
KIND_PHOTO = "foto"
KIND_VIDEO = "video"
KIND_AUDIO = "audio"
KIND_GPS = "gps"
KIND_PLAN = "planimetria"
KIND_ICON = "icona"
KIND_OTHER = "altro"

_EXT_KIND = {
    KIND_PHOTO: {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp", ".heic"},
    KIND_VIDEO: {".mp4", ".avi", ".mov", ".mkv", ".wmv", ".m4v", ".mpg", ".mpeg", ".webm"},
    KIND_AUDIO: {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".wma", ".amr"},
    KIND_GPS: {".gpx", ".csv", ".kml"},
}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def kind_from_name(name: str) -> str:
    """Ricava il tipo di allegato dall'estensione del file."""
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    for kind, exts in _EXT_KIND.items():
        if ext in exts:
            return kind
    return KIND_OTHER


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


@dataclass
class Position:
    """Posizione su mappa (lat, lng) o su planimetria (x, y in metri)."""
    lat: Optional[float] = None
    lng: Optional[float] = None
    x: Optional[float] = None
    y: Optional[float] = None

    def is_set(self) -> bool:
        return (self.lat is not None and self.lng is not None) or (self.x is not None and self.y is not None)

    def label(self) -> str:
        if self.lat is not None and self.lng is not None:
            return f"{self.lat:.5f}, {self.lng:.5f}"
        if self.x is not None and self.y is not None:
            return f"x {self.x:.1f} m, y {self.y:.1f} m"
        return "non impostata"

    @staticmethod
    def from_dict(d: Optional[dict]) -> "Position":
        d = d or {}
        return Position(d.get("lat"), d.get("lng"), d.get("x"), d.get("y"))


@dataclass
class Attachment:
    id: str
    filename: str          # nome originale
    stored: str            # nome dentro l'archivio (cartella attachments/)
    kind: str
    sha256: str
    size: int
    description: str = ""
    added_at: str = field(default_factory=now_iso)

    @staticmethod
    def from_dict(d: dict) -> "Attachment":
        return Attachment(**{k: d.get(k) for k in ("id", "filename", "stored", "kind", "sha256", "size")},
                          description=d.get("description", ""), added_at=d.get("added_at", now_iso()))


@dataclass
class Orientation:
    direction: float = 0.0   # gradi, 0 = nord, senso orario
    aperture: float = 60.0   # ampiezza del cono in gradi
    range_m: float = 50.0    # portata in metri

    @staticmethod
    def from_dict(d: Optional[dict]) -> Optional["Orientation"]:
        if not d:
            return None
        return Orientation(float(d.get("direction", 0)), float(d.get("aperture", 60)), float(d.get("range_m", 50)))


@dataclass
class Marker:
    type_id: str
    attachment_ids: list[str] = field(default_factory=list)
    info: str = ""
    position: Optional[Position] = None   # None = stessa posizione dello step
    orientation: Optional[Orientation] = None

    @staticmethod
    def from_dict(d: Optional[dict]) -> Optional["Marker"]:
        if not d:
            return None
        pos = d.get("position")
        return Marker(
            type_id=d["type_id"],
            attachment_ids=list(d.get("attachment_ids", [])),
            info=d.get("info", ""),
            position=Position.from_dict(pos) if pos else None,
            orientation=Orientation.from_dict(d.get("orientation")),
        )


@dataclass
class Segment:
    """Tratto che parte da uno step e arriva allo step successivo della stessa pedina."""
    mode: str = SEG_JUMP
    points: list[list[float]] = field(default_factory=list)  # punti intermedi [[lat,lng]] o [[x,y]]

    @staticmethod
    def from_dict(d: Optional[dict]) -> "Segment":
        d = d or {}
        return Segment(d.get("mode", SEG_JUMP), [list(p) for p in d.get("points", [])])


@dataclass
class Step:
    id: str
    pawn_id: str
    time: str                      # ISO 8601 senza fuso, ora locale della storia
    position: Position
    note: str = ""
    link: str = LINK_NONE
    link_target: Optional[str] = None   # pedina a cui si aggancia
    marker: Optional[Marker] = None
    segment: Segment = field(default_factory=Segment)

    @property
    def dt(self) -> datetime:
        return datetime.fromisoformat(self.time)

    @staticmethod
    def from_dict(d: dict) -> "Step":
        return Step(
            id=d["id"], pawn_id=d["pawn_id"], time=d["time"],
            position=Position.from_dict(d.get("position")),
            note=d.get("note", ""), link=d.get("link", LINK_NONE), link_target=d.get("link_target"),
            marker=Marker.from_dict(d.get("marker")), segment=Segment.from_dict(d.get("segment")),
        )


@dataclass
class Pawn:
    id: str
    name: str
    type_id: str
    color: str = ""                      # vuoto = colore del tipo
    gps_attachment_id: Optional[str] = None
    gps_as_route: bool = True

    @staticmethod
    def from_dict(d: dict) -> "Pawn":
        return Pawn(d["id"], d["name"], d["type_id"], d.get("color", ""),
                    d.get("gps_attachment_id"), bool(d.get("gps_as_route", True)))


@dataclass
class Annotation:
    id: str
    kind: str                     # "text" o "icon"
    position: Position
    text: str = ""
    icon_id: str = ""
    font: str = "Segoe UI"
    color: str = "#16191D"
    size: int = 16
    rotation: int = 0
    visibility: str = "always"    # "always" o "steps"
    step_ids: list[str] = field(default_factory=list)

    @staticmethod
    def from_dict(d: dict) -> "Annotation":
        return Annotation(
            id=d["id"], kind=d["kind"], position=Position.from_dict(d.get("position")),
            text=d.get("text", ""), icon_id=d.get("icon_id", ""), font=d.get("font", "Segoe UI"),
            color=d.get("color", "#16191D"), size=int(d.get("size", 16)), rotation=int(d.get("rotation", 0)),
            visibility=d.get("visibility", "always"), step_ids=list(d.get("step_ids", [])),
        )


@dataclass
class Background:
    kind: str = BG_MAP
    # mappa: area scelta [[sud, ovest], [nord, est]]
    bounds: Optional[list[list[float]]] = None
    # planimetria
    plan_attachment_id: Optional[str] = None
    meters_per_pixel: Optional[float] = None

    @staticmethod
    def from_dict(d: Optional[dict]) -> "Background":
        d = d or {}
        return Background(d.get("kind", BG_MAP), d.get("bounds"), d.get("plan_attachment_id"), d.get("meters_per_pixel"))


@dataclass
class Story:
    title: str = "Nuova storia"
    start: str = ""
    end: str = ""
    background: Background = field(default_factory=Background)
    pawns: list[Pawn] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    attachments: dict[str, Attachment] = field(default_factory=dict)
    annotations: list[Annotation] = field(default_factory=list)
    id: str = field(default_factory=new_id)
    created_at: str = field(default_factory=now_iso)
    modified_at: str = field(default_factory=now_iso)

    # ---- consultazione
    def pawn(self, pawn_id: str) -> Optional[Pawn]:
        return next((p for p in self.pawns if p.id == pawn_id), None)

    def step(self, step_id: str) -> Optional[Step]:
        return next((s for s in self.steps if s.id == step_id), None)

    def sorted_steps(self) -> list[Step]:
        return sorted(self.steps, key=lambda s: (s.time, self._pawn_order(s.pawn_id)))

    def steps_of(self, pawn_id: str) -> list[Step]:
        return [s for s in self.sorted_steps() if s.pawn_id == pawn_id]

    def next_step(self, step: Step) -> Optional[Step]:
        seq = self.steps_of(step.pawn_id)
        i = next((k for k, s in enumerate(seq) if s.id == step.id), -1)
        return seq[i + 1] if 0 <= i < len(seq) - 1 else None

    def _pawn_order(self, pawn_id: str) -> int:
        return next((i for i, p in enumerate(self.pawns) if p.id == pawn_id), 999)

    # ---- controlli
    def validate(self) -> list[str]:
        """Restituisce i problemi trovati, in italiano, pronti da mostrare."""
        problems: list[str] = []
        if not self.title.strip():
            problems.append("Manca il titolo della storia.")
        if self.start and self.end and self.start > self.end:
            problems.append("L'inizio della storia è successivo alla fine.")
        ids = {p.id for p in self.pawns}
        for s in self.sorted_steps():
            name = self.pawn(s.pawn_id).name if s.pawn_id in ids else "?"
            when = s.time.replace("T", " ")
            if s.pawn_id not in ids:
                problems.append(f"Lo step delle {when} usa una pedina che non esiste più.")
            if self.start and s.time < self.start or self.end and s.time > self.end:
                problems.append(f"Lo step di {name} delle {when} è fuori dal periodo della storia.")
            if not s.position.is_set():
                problems.append(f"Lo step di {name} delle {when} non ha una posizione.")
            if s.link == LINK_HOOK and (not s.link_target or s.link_target not in ids or s.link_target == s.pawn_id):
                problems.append(f"Lo step di {name} delle {when} è agganciato a una pedina non valida.")
            if s.marker:
                for aid in s.marker.attachment_ids:
                    if aid not in self.attachments:
                        problems.append(f"Il segnaposto delle {when} cita un file che non è nella storia.")
        seen = set()
        for s in self.steps:
            key = (s.pawn_id, s.time)
            if key in seen:
                name = self.pawn(s.pawn_id).name if s.pawn_id in ids else "?"
                problems.append(f"{name} ha due step alla stessa ora ({s.time.replace('T', ' ')}).")
            seen.add(key)
        return problems

    # ---- serializzazione
    def to_dict(self) -> dict:
        d = asdict(self)
        d["format_version"] = FORMAT_VERSION
        d["attachments"] = [asdict(a) for a in self.attachments.values()]
        return d

    @staticmethod
    def from_dict(d: dict) -> "Story":
        if d.get("format_version", 1) > FORMAT_VERSION:
            raise ValueError("La storia è stata creata con una versione più recente di StepTrace.")
        atts = {a["id"]: Attachment.from_dict(a) for a in d.get("attachments", [])}
        return Story(
            title=d.get("title", ""), start=d.get("start", ""), end=d.get("end", ""),
            background=Background.from_dict(d.get("background")),
            pawns=[Pawn.from_dict(p) for p in d.get("pawns", [])],
            steps=[Step.from_dict(s) for s in d.get("steps", [])],
            attachments=atts,
            annotations=[Annotation.from_dict(a) for a in d.get("annotations", [])],
            id=d.get("id", new_id()), created_at=d.get("created_at", now_iso()), modified_at=d.get("modified_at", now_iso()),
        )
