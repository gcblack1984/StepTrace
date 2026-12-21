"""Lettura dei tracciati GPS (GPX e CSV)."""
from __future__ import annotations

import csv
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class GpsPoint:
    time: datetime       # ora locale senza fuso, come gli step
    lat: float
    lng: float
    speed_kmh: Optional[float] = None


class GpsError(Exception):
    pass


def _parse_time(text: str) -> datetime:
    text = text.strip().replace("Z", "+00:00")
    for fmt in (None, "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M:%S"):
        try:
            dt = datetime.fromisoformat(text) if fmt is None else datetime.strptime(text, fmt)
        except ValueError:
            continue
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)   # converte in ora locale del PC
        return dt
    raise GpsError(f"Orario non riconosciuto: {text}")


def _float(text: str) -> float:
    return float(text.strip().replace(",", "."))


def read_gpx(path: Path) -> list[GpsPoint]:
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        raise GpsError(f"File GPX non leggibile: {e}") from e
    pts = []
    for el in root.iter():
        if el.tag.split("}")[-1] != "trkpt":
            continue
        t = next((c.text for c in el if c.tag.split("}")[-1] == "time"), None)
        if not t:
            continue
        pts.append(GpsPoint(_parse_time(t), float(el.attrib["lat"]), float(el.attrib["lon"])))
    return pts


_COLS = {
    "time": ("time", "ora", "data_ora", "datetime", "timestamp", "data ora", "date time"),
    "lat": ("lat", "latitude", "latitudine"),
    "lng": ("lon", "lng", "long", "longitude", "longitudine"),
    "speed": ("speed", "velocita", "velocità", "kmh", "speed_kmh"),
}


def read_csv(path: Path) -> list[GpsPoint]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    dialect = csv.Sniffer().sniff(raw.splitlines()[0] if raw else ",", delimiters=",;\t")
    rows = list(csv.reader(raw.splitlines(), dialect))
    if not rows:
        raise GpsError("Il file CSV è vuoto.")
    header = [h.strip().lower() for h in rows[0]]
    idx = {}
    for key, names in _COLS.items():
        idx[key] = next((i for i, h in enumerate(header) if h in names), None)
    if idx["time"] is None or idx["lat"] is None or idx["lng"] is None:
        raise GpsError("Il CSV deve avere le colonne ora, latitudine e longitudine (per esempio time, lat, lon).")
    pts = []
    for n, r in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in r):
            continue
        try:
            sp = _float(r[idx["speed"]]) if idx["speed"] is not None and r[idx["speed"]].strip() else None
            pts.append(GpsPoint(_parse_time(r[idx["time"]]), _float(r[idx["lat"]]), _float(r[idx["lng"]]), sp))
        except (ValueError, IndexError, GpsError) as e:
            raise GpsError(f"Riga {n} del CSV non valida: {e}") from e
    return pts


def read_track(path: str | Path) -> list[GpsPoint]:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".gpx":
        pts = read_gpx(path)
    elif ext == ".csv":
        pts = read_csv(path)
    else:
        raise GpsError("Formato non supportato: usa GPX o CSV.")
    if not pts:
        raise GpsError("Nel file non ci sono punti con orario.")
    pts.sort(key=lambda p: p.time)
    fill_speeds(pts)
    return pts


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def fill_speeds(pts: list[GpsPoint]) -> None:
    """Calcola la velocità dove il file non la riporta."""
    for i, p in enumerate(pts):
        if p.speed_kmh is not None:
            continue
        if i == 0:
            p.speed_kmh = 0.0
            continue
        q = pts[i - 1]
        secs = (p.time - q.time).total_seconds()
        p.speed_kmh = round(haversine_m(q.lat, q.lng, p.lat, p.lng) / secs * 3.6, 1) if secs > 0 else 0.0


def points_between(pts: list[GpsPoint], start: datetime, end: datetime) -> list[list[float]]:
    """Punti del tracciato tra due orari, come percorso di un tratto."""
    return [[p.lat, p.lng] for p in pts if start < p.time < end]


def position_at(pts: list[GpsPoint], when: datetime) -> Optional[tuple[float, float]]:
    """Posizione interpolata del tracciato a un orario; None se l'orario è fuori dal tracciato."""
    if not pts or when < pts[0].time or when > pts[-1].time:
        return None
    for a, b in zip(pts, pts[1:]):
        if a.time <= when <= b.time:
            span = (b.time - a.time).total_seconds()
            k = (when - a.time).total_seconds() / span if span else 0.0
            return a.lat + (b.lat - a.lat) * k, a.lng + (b.lng - a.lng) * k
    return pts[-1].lat, pts[-1].lng
