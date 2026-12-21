"""Traduce una storia nella descrizione che la mappa web sa disegnare."""
from __future__ import annotations

from dataclasses import asdict
from typing import Optional

from .model import BG_PLAN, LINK_HOOK, SEG_GPS, SEG_JUMP, Position, Story
from .settings import BUILTIN_ICONS, Settings

DEFAULT_PIN = "M12 21s7-6.5 7-12a7 7 0 10-14 0c0 5.5 7 12 7 12zM12 7a2.5 2.5 0 100 5 2.5 2.5 0 000-5z"


def pawn_color(story: Story, settings: Settings, pawn_id: str) -> str:
    p = story.pawn(pawn_id)
    if p and p.color:
        return p.color
    t = settings.pawn_type(p.type_id) if p else None
    return t.color if t else "#3D434A"


def icon_path(settings_icon: str) -> str:
    return BUILTIN_ICONS.get(settings_icon, DEFAULT_PIN)


def _pos(p: Optional[Position]) -> Optional[dict]:
    if p is None or not p.is_set():
        return None
    return {k: v for k, v in asdict(p).items() if v is not None}


def _pt(story: Story, xy: list[float]) -> dict:
    return {"x": xy[0], "y": xy[1]} if story.background.kind == BG_PLAN else {"lat": xy[0], "lng": xy[1]}


def build_scene(story: Story, settings: Settings, selected_step_id: Optional[str] = None, fit: bool = False,
                plan_url: str = "", plan_size_px: Optional[tuple[int, int]] = None,
                gps_points: Optional[dict[str, list[list[float]]]] = None,
                gps_times: Optional[dict[str, list]] = None, focus_pawn_id: Optional[str] = None,
                selected_segment: Optional[str] = None, hidden_segment: Optional[str] = None) -> dict:
    """gps_points/gps_times: per ogni pedina con tracciato, punti [lat,lng] e orari corrispondenti.
    focus_pawn_id attenua le altre pedine; selected_segment e hidden_segment sono id dello step di partenza."""
    dim = (lambda pid: 1.0 if not focus_pawn_id or pid == focus_pawn_id else 0.3)
    bg = story.background
    bgd: dict = {"kind": bg.kind}
    if bg.kind == BG_PLAN:
        if plan_url and plan_size_px and bg.meters_per_pixel:
            bgd.update(planUrl=plan_url, planW=plan_size_px[0] * bg.meters_per_pixel,
                       planH=plan_size_px[1] * bg.meters_per_pixel)
    else:
        bgd["bounds"] = bg.bounds

    ordered = story.sorted_steps()
    steps = []
    for n, s in enumerate(ordered, start=1):
        pawn = story.pawn(s.pawn_id)
        color = pawn_color(story, settings, s.pawn_id)
        item = {"id": s.id, "label": n, "color": color, "pos": _pos(s.position), "opacity": dim(s.pawn_id),
                "title": f"{n}. {pawn.name if pawn else '?'} {s.time[11:16]}"}
        if s.marker:
            mt = settings.marker_type(s.marker.type_id)
            item["marker"] = {
                "color": color,
                "icon": icon_path(mt.icon if mt else ""),
                "title": f"{mt.name if mt else 'Segnaposto'} {s.time[11:16]}",
                "pos": _pos(s.marker.position),
                "cone": "#7C3AED" if s.marker.type_id == "cella" else "#2563EB",
                "orientation": asdict(s.marker.orientation) if (s.marker.orientation and mt and mt.orientable) else None,
            }
        steps.append(item)

    segments = []
    gps_points = gps_points or {}
    gps_times = gps_times or {}
    for pawn in story.pawns:
        seq = story.steps_of(pawn.id)
        color = pawn_color(story, settings, pawn.id)
        for a, b in zip(seq, seq[1:]):
            if a.link == LINK_HOOK or a.id == hidden_segment or not a.position.is_set() or not b.position.is_set():
                continue
            mode = a.segment.mode
            mid = [_pt(story, p) for p in a.segment.points]
            if mode == SEG_GPS and pawn.id in gps_points:
                times = gps_times.get(pawn.id, [])
                mid = [{"lat": p[0], "lng": p[1]} for p, t in zip(gps_points[pawn.id], times) if a.dt < t < b.dt]
            if mode == SEG_GPS and not mid:
                mode = SEG_JUMP    # tracciato senza punti in quell'intervallo: si riproduce come salto
            segments.append({"pawnId": pawn.id, "stepId": a.id, "color": color, "mode": mode,
                             "opacity": dim(pawn.id), "selected": a.id == selected_segment,
                             "points": [_pos(a.position)] + mid + [_pos(b.position)]})

    return {"background": bgd, "steps": steps, "segments": segments,
            "selectedStepId": selected_step_id, "fit": fit}
