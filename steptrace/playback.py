"""Prepara i dati della riproduzione: movimento di ogni pedina, eventi, segnaposti, note, GPS.

Il tempo è espresso in secondi dall'inizio della storia. Il movimento di una pedina è un elenco di
fotogrammi chiave [t, a, b, salto]: (a, b) sono lat/lng sulla mappa o x/y in metri sulla
planimetria; salto=1 vuol dire che la pedina arriva in quel punto senza percorso, cioè resta ferma
sul punto precedente fino a quell'istante e poi compare lì.
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Optional

from . import gps, routes
from .model import BG_PLAN, KIND_AUDIO, KIND_PHOTO, KIND_VIDEO, LINK_HOOK, SEG_DRAWN, SEG_GPS, Position, Step, Story
from .scene import icon_path, pawn_color
from .settings import BUILTIN_ICONS, Settings

Frame = list   # [t, a, b, jump]


def _xy(story: Story, p: Position) -> list[float]:
    return [p.x, p.y] if story.background.kind == BG_PLAN else [p.lat, p.lng]


def story_bounds(story: Story) -> tuple[datetime, datetime]:
    steps = story.sorted_steps()
    t0 = datetime.fromisoformat(story.start) if story.start else steps[0].dt
    t1 = datetime.fromisoformat(story.end) if story.end else steps[-1].dt
    if steps:
        t0 = min(t0, steps[0].dt)
        t1 = max(t1, steps[-1].dt)
    if t1 <= t0:
        t1 = t0.replace(microsecond=0) if t1 < t0 else t1
    return t0, t1


def _dist_m(story: Story, a: list[float], b: list[float]) -> float:
    if story.background.kind == BG_PLAN:
        return math.hypot(b[0] - a[0], b[1] - a[1])
    return gps.haversine_m(a[0], a[1], b[0], b[1])


def position_at(frames: list[Frame], t: float) -> Optional[list[float]]:
    """Posizione interpolata all'istante t (None prima del primo fotogramma)."""
    if not frames or t < frames[0][0]:
        return None
    for i in range(1, len(frames)):
        f0, f1 = frames[i - 1], frames[i]
        if t < f1[0]:
            if f1[3]:                         # arrivo a salto: resta fermo sul punto precedente
                return [f0[1], f0[2]]
            k = (t - f0[0]) / (f1[0] - f0[0]) if f1[0] > f0[0] else 1.0
            return [f0[1] + (f1[1] - f0[1]) * k, f0[2] + (f1[2] - f0[2]) * k]
    return [frames[-1][1], frames[-1][2]]


def build_frames(story: Story, tracks: dict[str, list[gps.GpsPoint]], t0: datetime) -> dict[str, list[Frame]]:
    """Fotogrammi chiave per ogni pedina. Le pedine agganciate seguono quelle a cui sono legate."""
    sec = lambda dt: (dt - t0).total_seconds()
    out: dict[str, list[Frame]] = {}
    pending = [p.id for p in story.pawns]
    for _ in range(len(pending) + 1):          # più passate per risolvere gli agganci a catena
        progressed = False
        for pid in list(pending):
            seq = [s for s in story.steps_of(pid) if s.position.is_set()]
            needs = {s.link_target for s in seq if s.link == LINK_HOOK and s.link_target}
            if any(n in pending and n != pid for n in needs):
                continue
            out[pid] = _frames_for(story, seq, tracks.get(pid), out, sec)
            pending.remove(pid)
            progressed = True
        if not pending or not progressed:
            break
    for pid in pending:                         # agganci circolari: si trattano come salti
        seq = [s for s in story.steps_of(pid) if s.position.is_set()]
        out[pid] = _frames_for(story, seq, tracks.get(pid), {}, sec)
    return out


def _frames_for(story, seq: list[Step], track, done: dict, sec) -> list[Frame]:
    frames: list[Frame] = []
    jump_next = False
    for i, a in enumerate(seq):
        ta = sec(a.dt)
        pa = _xy(story, a.position)
        frames.append([ta, pa[0], pa[1], 1 if (jump_next and frames) else 0])
        jump_next = False
        if i == len(seq) - 1:
            break
        b = seq[i + 1]
        tb = sec(b.dt)
        pb = _xy(story, b.position)
        if a.link == LINK_HOOK:
            target = done.get(a.link_target)
            if target:
                for f in target:
                    if ta < f[0] < tb:
                        frames.append([f[0], f[1], f[2], f[3]])
            else:
                jump_next = True
            continue
        mode = a.segment.mode
        if mode == SEG_DRAWN:
            pts = [pa] + [list(p) for p in a.segment.points] + [pb]
            lengths = [_dist_m(story, p, q) for p, q in zip(pts, pts[1:])]
            total = sum(lengths)
            acc = 0.0
            for p, l in zip(pts[1:-1], lengths):
                acc += l
                frames.append([ta + (tb - ta) * (acc / total if total else 0), p[0], p[1], 0])
        elif mode == SEG_GPS and track and story.background.kind != BG_PLAN:
            inside = [q for q in track if a.dt < q.time < b.dt]
            if inside:
                for q in inside:
                    frames.append([sec(q.time), q.lat, q.lng, 0])
            else:
                jump_next = True
        else:
            jump_next = True
    return frames


def hook_intervals(story: Story, t0: datetime) -> dict[str, list[dict]]:
    sec = lambda dt: (dt - t0).total_seconds()
    out: dict[str, list[dict]] = {}
    for p in story.pawns:
        seq = story.steps_of(p.id)
        for a, b in zip(seq, seq[1:]):
            if a.link == LINK_HOOK and a.link_target:
                out.setdefault(p.id, []).append({"t0": sec(a.dt), "t1": sec(b.dt), "target": a.link_target})
    return out


def find_overlaps(story: Story, frames: dict[str, list[Frame]], hooks: dict[str, list[dict]],
                  distance_m: float, tolerance_s: float, step_s: float = 5.0) -> list[dict]:
    """Momenti in cui due pedine sono più vicine della soglia (agganci esclusi, che sono voluti)."""
    events = []
    ids = [p.id for p in story.pawns if frames.get(p.id)]

    def hooked(a, b, t):
        return any(h["t0"] <= t < h["t1"] and h["target"] == b for h in hooks.get(a, [])) or \
            any(h["t0"] <= t < h["t1"] and h["target"] == a for h in hooks.get(b, []))

    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            fa, fb = frames[a], frames[b]
            start = max(fa[0][0], fb[0][0])
            end = min(fa[-1][0], fb[-1][0])
            if end < start:
                continue
            cur = None
            t = start
            while t <= end + 1e-6:
                pa, pb = position_at(fa, t), position_at(fb, t)
                close = pa and pb and not hooked(a, b, t) and _dist_m(story, pa, pb) <= distance_m
                if close:
                    if cur and t - cur["t1"] <= max(step_s, tolerance_s):
                        cur["t1"] = t
                    else:
                        cur = {"t0": t, "t1": t, "pawns": [a, b], "pos": [(pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2],
                               "kind": "incontro"}
                        events.append(cur)
                t += step_s
    # aggancio e sgancio sono sempre eventi da mostrare
    t0, _ = story_bounds(story)
    sec = lambda st: (st.dt - t0).total_seconds()
    for p in story.pawns:
        seq = story.steps_of(p.id)
        for k, s in enumerate(seq):
            if s.link == LINK_HOOK and s.link_target:
                events.append({"t0": sec(s), "t1": sec(s), "pawns": [p.id, s.link_target],
                               "pos": _xy(story, s.position), "kind": "aggancio"})
                if k + 1 < len(seq):
                    n = seq[k + 1]
                    events.append({"t0": sec(n), "t1": sec(n), "pawns": [p.id, s.link_target],
                                   "pos": _xy(story, n.position), "kind": "sgancio"})
    events.sort(key=lambda e: e["t0"])
    # un incontro che coincide con un aggancio o sgancio è lo stesso fatto
    kept = []
    for e in events:
        if e["kind"] == "incontro" and any(x["kind"] != "incontro" and set(x["pawns"]) == set(e["pawns"])
                                           and x["t0"] - tolerance_s - step_s <= e["t0"] <= x["t0"] + tolerance_s + step_s
                                           for x in events):
            continue
        kept.append(e)
    return kept


def lanes(story: Story, tracks, t0: datetime) -> dict[str, list[dict]]:
    """Per la timeline: tratti di ogni pedina con il loro modo (percorso, gps, salto, agganciato)."""
    sec = lambda dt: (dt - t0).total_seconds()
    out = {}
    for p in story.pawns:
        segs = []
        for info in routes.segments_of(story, p.id, tracks.get(p.id)):
            mode = {routes.ST_DRAWN: "drawn", routes.ST_STRAIGHT: "drawn", routes.ST_GPS: "gps",
                    routes.ST_HOOK: "hook"}.get(info.status, "jump")
            seg = {"t0": sec(info.start.dt), "t1": sec(info.end.dt), "mode": mode}
            if mode == "hook":
                seg["target"] = info.start.link_target
            segs.append(seg)
        out[p.id] = segs
    return out


def build_playback(story: Story, settings: Settings, tracks: dict[str, list[gps.GpsPoint]],
                   plan: Optional[dict] = None, icon_url=None) -> dict:
    """Tutti i dati che la pagina di riproduzione usa. icon_url(nome_file) -> url per le icone caricate."""
    t0, t1 = story_bounds(story)
    sec = lambda dt: (dt - t0).total_seconds()
    frames = build_frames(story, tracks, t0)
    hooks = hook_intervals(story, t0)
    overlaps = find_overlaps(story, frames, hooks, settings.overlap_distance_m, settings.overlap_minutes * 60)

    pawns = []
    for p in story.pawns:
        t = settings.pawn_type(p.type_id)
        pawns.append({"id": p.id, "name": p.name, "color": pawn_color(story, settings, p.id),
                      "type": t.name if t else "", "category": t.category if t else "",
                      "icon": BUILTIN_ICONS.get(t.icon, "") if t else "", "hasGps": p.id in tracks})

    order = {s.id: n for n, s in enumerate(story.sorted_steps(), start=1)}
    steps, markers, notes = [], [], []
    for s in story.sorted_steps():
        steps.append({"id": s.id, "n": order[s.id], "pawn": s.pawn_id, "t": sec(s.dt), "pos": _xy(story, s.position),
                      "link": s.link, "linkTarget": s.link_target, "hasMarker": bool(s.marker), "note": s.note})
        if s.note:
            notes.append({"t": sec(s.dt), "pawn": s.pawn_id, "text": s.note})
        m = s.marker
        if m:
            mt = settings.marker_type(m.type_id)
            files = []
            for aid in m.attachment_ids:
                a = story.attachments.get(aid)
                if a and a.kind in (KIND_PHOTO, KIND_VIDEO, KIND_AUDIO):
                    files.append({"id": a.id, "kind": a.kind, "name": a.filename, "desc": a.description})
                elif a:
                    files.append({"id": a.id, "kind": "altro", "name": a.filename, "desc": a.description})
            markers.append({
                "stepId": s.id, "pawn": s.pawn_id, "t": sec(s.dt),
                "pos": _xy(story, m.position) if m.position and m.position.is_set() else _xy(story, s.position),
                "type": mt.name if mt else "Segnaposto", "icon": icon_path(mt.icon if mt else ""),
                "cone": "#7C3AED" if m.type_id == "cella" else "#2563EB",
                "orientation": vars(m.orientation) if (m.orientation and mt and mt.orientable) else None,
                "info": m.info, "files": files,
            })

    gps_out = {}
    for pid, pts in tracks.items():
        gps_out[pid] = [[sec(q.time), q.lat, q.lng, q.speed_kmh] for q in pts if t0 <= q.time <= t1]

    icons = []
    for ic in settings.map_icons:
        if ic.source.startswith("builtin:"):
            icons.append({"id": ic.id, "name": ic.name, "path": BUILTIN_ICONS.get(ic.source[8:], "")})
        elif icon_url:
            icons.append({"id": ic.id, "name": ic.name, "url": icon_url(ic.source)})

    bg = story.background
    background = {"kind": bg.kind, "bounds": bg.bounds}
    if plan:
        background.update(plan)

    return {
        "title": story.title, "start": t0.isoformat(), "duration": max(1.0, (t1 - t0).total_seconds()),
        "background": background, "pawns": pawns, "frames": frames, "hooks": hooks,
        "lanes": lanes(story, tracks, t0), "steps": steps, "markers": markers, "notes": notes,
        "overlaps": overlaps, "gps": gps_out, "icons": icons,
        "annotations": [_annot(story, a) for a in story.annotations],
    }


def _annot(story: Story, a) -> dict:
    return {"id": a.id, "kind": a.kind, "pos": _xy(story, a.position), "text": a.text, "icon": a.icon_id,
            "font": a.font, "color": a.color, "size": a.size, "rotation": a.rotation,
            "visibility": a.visibility, "steps": list(a.step_ids)}


def annotations_from_js(story: Story, items: list[dict]):
    """Riporta nella storia testi e icone modificati nella riproduzione."""
    from .model import Annotation
    plan = story.background.kind == BG_PLAN
    out = []
    for d in items:
        p = d.get("pos") or [0, 0]
        pos = Position(x=p[0], y=p[1]) if plan else Position(lat=p[0], lng=p[1])
        out.append(Annotation(id=d["id"], kind=d["kind"], position=pos, text=d.get("text", ""),
                              icon_id=d.get("icon", ""), font=d.get("font", "Segoe UI"),
                              color=d.get("color", "#16191D"), size=int(d.get("size", 16)),
                              rotation=int(d.get("rotation", 0)), visibility=d.get("visibility", "always"),
                              step_ids=list(d.get("steps", []))))
    story.annotations = out
