"""Tratti tra gli step: elenco, stato e modifiche.

Un tratto parte da uno step e arriva allo step successivo della stessa pedina.
Il modo del tratto è salvato sullo step di partenza (Step.segment).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from . import gps
from .model import BG_PLAN, LINK_HOOK, SEG_DRAWN, SEG_GPS, SEG_JUMP, Step, Story

ST_DRAWN = "Percorso disegnato"
ST_STRAIGHT = "Linea retta"
ST_GPS = "Da tracciato GPS"
ST_JUMP = "Salto"
ST_HOOK = "Agganciato"
ST_GPS_EMPTY = "GPS senza punti"


@dataclass
class SegmentInfo:
    start: Step
    end: Step
    status: str
    note: str
    editable: bool


def segment_status(story: Story, a: Step, b: Step, track: Optional[list[gps.GpsPoint]] = None) -> SegmentInfo:
    if a.link == LINK_HOOK:
        target = story.pawn(a.link_target)
        return SegmentInfo(a, b, ST_HOOK, f"segue il percorso di {target.name if target else '?'}", False)
    mode = a.segment.mode
    if mode == SEG_GPS:
        n = len(gps.points_between(track, a.dt, b.dt)) if track else 0
        if n == 0:
            return SegmentInfo(a, b, ST_GPS_EMPTY, "nel tracciato non ci sono punti in questo intervallo: salto", True)
        return SegmentInfo(a, b, ST_GPS, "1 punto dal tracciato" if n == 1 else f"{n} punti dal tracciato", True)
    if mode == SEG_DRAWN:
        n = len(a.segment.points)
        if n == 0:
            return SegmentInfo(a, b, ST_STRAIGHT, "movimento in linea retta", True)
        return SegmentInfo(a, b, ST_DRAWN, "1 punto intermedio" if n == 1 else f"{n} punti intermedi", True)
    return SegmentInfo(a, b, ST_JUMP, "nessun percorso: la pedina salta allo step successivo", True)


def segments_of(story: Story, pawn_id: str, track: Optional[list[gps.GpsPoint]] = None) -> list[SegmentInfo]:
    seq = story.steps_of(pawn_id)
    return [segment_status(story, a, b, track) for a, b in zip(seq, seq[1:])]


def set_drawn(step: Step, points: list[list[float]]) -> None:
    step.segment.mode = SEG_DRAWN
    step.segment.points = [[round(p[0], 7), round(p[1], 7)] for p in points]


def set_jump(step: Step) -> None:
    step.segment.mode = SEG_JUMP
    step.segment.points = []


def set_gps(step: Step) -> None:
    step.segment.mode = SEG_GPS
    step.segment.points = []


def gps_as_drawn_points(story: Story, a: Step, b: Step, track: list[gps.GpsPoint], tolerance_m: float = 3.0) -> list[list[float]]:
    """Punti GPS del tratto, semplificati, pronti da ritoccare a mano."""
    pts = gps.points_between(track, a.dt, b.dt)
    if not pts:
        return []
    ends = [[a.position.lat, a.position.lng]] + pts + [[b.position.lat, b.position.lng]]
    simple = simplify(ends, tolerance_m, geographic=True)
    return simple[1:-1]


# ---------------------------------------------------------------- geometria
def _to_xy(points: list[list[float]], geographic: bool) -> list[tuple[float, float]]:
    """Coordinate in metri su un piano locale (per mappa) o già in metri (planimetria)."""
    if not geographic:
        return [(p[0], p[1]) for p in points]
    lat0 = math.radians(sum(p[0] for p in points) / len(points))
    k = 111320.0
    return [(p[1] * k * math.cos(lat0), p[0] * k) for p in points]


def simplify(points: list[list[float]], tolerance_m: float, geographic: bool = True) -> list[list[float]]:
    """Douglas-Peucker: toglie i punti che si discostano meno di tolerance_m dalla linea."""
    if len(points) < 3:
        return [list(p) for p in points]
    xy = _to_xy(points, geographic)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        (x1, y1), (x2, y2) = xy[i], xy[j]
        dx, dy = x2 - x1, y2 - y1
        seg2 = dx * dx + dy * dy
        best, idx = -1.0, -1
        for k in range(i + 1, j):
            px, py = xy[k]
            if seg2 == 0:
                d = math.hypot(px - x1, py - y1)
            else:
                t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg2))
                d = math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
            if d > best:
                best, idx = d, k
        if best > tolerance_m and idx > 0:
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return [list(p) for p, k in zip(points, keep) if k]


def path_length_m(story: Story, a: Step, b: Step, track: Optional[list[gps.GpsPoint]] = None) -> float:
    """Lunghezza del tratto come verrà percorso, in metri (salto e aggancio: 0)."""
    if a.link == LINK_HOOK or a.segment.mode == SEG_JUMP:
        return 0.0
    plan = story.background.kind == BG_PLAN
    start = [a.position.x, a.position.y] if plan else [a.position.lat, a.position.lng]
    end = [b.position.x, b.position.y] if plan else [b.position.lat, b.position.lng]
    if a.segment.mode == SEG_GPS:
        mid = gps.points_between(track, a.dt, b.dt) if track else []
        if not mid:
            return 0.0
    else:
        mid = a.segment.points
    pts = _to_xy([start] + mid + [end], geographic=not plan)
    return sum(math.hypot(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(pts, pts[1:]))


def speed_kmh(story: Story, a: Step, b: Step, track: Optional[list[gps.GpsPoint]] = None) -> Optional[float]:
    secs = (b.dt - a.dt).total_seconds()
    length = path_length_m(story, a, b, track)
    if secs <= 0 or length == 0:
        return None
    return length / secs * 3.6
