"""Riepilogo della storia per l'esportazione: mappa disegnata e cronologia degli spostamenti.

Produce nella cartella di esportazione:
  Mappa dei percorsi.png               percorsi di tutte le pedine, segnaposti numerati, coni, legenda
  Cronologia degli spostamenti.pdf     la stessa mappa, il riepilogo per pedina e la tabella degli step
  Cronologia degli spostamenti.csv     la tabella degli step, da aprire con Excel

Usa solo Qt (QImage, QPainter, QTextDocument, QPdfWriter), quindi funziona anche nel thread
dell'esportazione. Lo sfondo della mappa arriva dagli stessi tile delle impostazioni; se non sono
raggiungibili la mappa si disegna su sfondo neutro.
"""
from __future__ import annotations

import csv
import html
import math
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPainterPath,
                           QPdfWriter, QPen, QPolygonF, QTextDocument)

from . import gps, paths, routes
from .model import BG_PLAN, LINK_HOOK, LINK_UNHOOK, SEG_DRAWN, Story
from .playback import build_playback, story_bounds
from .settings import MAP_LOCAL_TILES, OSM_URL, Settings
from .storage import StoryDocument

MAP_PNG = "Mappa dei percorsi.png"
REPORT_PDF = "Cronologia degli spostamenti.pdf"
REPORT_CSV = "Cronologia degli spostamenti.csv"

TILE = 256
MAX_SIDE = 2600
MIN_W, MIN_H = 1800, 1250
MARGIN = 90

Progress = Callable[[int, int, str], None]


# ---------------------------------------------------------------- dati comuni
def _tracks(doc: StoryDocument) -> dict:
    out = {}
    for p in doc.story.pawns:
        if p.gps_attachment_id and p.gps_attachment_id in doc.story.attachments:
            try:
                pts = gps.read_track(doc.attachment_path(p.gps_attachment_id))
            except gps.GpsError:
                pts = None
            if pts:
                out[p.id] = pts
    return out


def _fmt_dt(dt: datetime) -> str:
    return dt.strftime("%d/%m/%Y %H:%M:%S")


def _fmt_len(m: float) -> str:
    return f"{m / 1000:.2f} km".replace(".", ",") if m >= 1000 else f"{m:.0f} m"


def _fmt_pos(story: Story, p) -> str:
    if not p or not p.is_set():
        return ""
    if story.background.kind == BG_PLAN:
        return f"x {p.x:.1f} m, y {p.y:.1f} m".replace(".", ",")
    return f"{p.lat:.6f}, {p.lng:.6f}"


@dataclass
class Row:
    n: int
    when: str
    pawn: str
    position: str
    event: str
    marker: str
    next_leg: str


def chronology(story: Story, settings: Settings, tracks: dict,
               pawn_ids: Optional[set] = None) -> tuple[list[Row], list[dict], dict]:
    """Righe della tabella, riepilogo per pedina e numero di ogni segnaposto (step id -> n).

    pawn_ids limita tutto alle pedine scelte; None vuol dire tutte."""
    keep = (lambda pid: True) if not pawn_ids else (lambda pid: pid in pawn_ids)
    steps = [s for s in story.sorted_steps() if keep(s.pawn_id)]
    marker_no = {}
    for s in steps:
        if s.marker:
            marker_no[s.id] = len(marker_no) + 1
    legs = {}
    pawns_kept = [p for p in story.pawns if keep(p.id)]
    totals = {p.id: {"m": 0.0, "first": None, "last": None, "steps": 0} for p in pawns_kept}
    for p in pawns_kept:
        for info in routes.segments_of(story, p.id, tracks.get(p.id)):
            a, b = info.start, info.end
            length = routes.path_length_m(story, a, b, tracks.get(p.id))
            minutes = (b.dt - a.dt).total_seconds() / 60
            if info.status == routes.ST_HOOK:
                target = story.pawn(a.link_target)
                text = f"A bordo di {target.name if target else '?'} fino alle {b.dt:%H:%M}"
            elif info.status in (routes.ST_JUMP, routes.ST_GPS_EMPTY):
                text = f"Salto: nessun percorso fino alle {b.dt:%H:%M}"
            elif length < 3 and a.position == b.position:
                text = f"Sosta fino alle {b.dt:%H:%M} ({minutes:.0f} min)"
            else:
                speed = routes.speed_kmh(story, a, b, tracks.get(p.id))
                kind = {routes.ST_DRAWN: "a piedi" if _is_person(settings, p.type_id) else "su percorso",
                        routes.ST_STRAIGHT: "in linea retta", routes.ST_GPS: "da tracciato GPS"}.get(info.status, "")
                text = f"{_fmt_len(length)} {kind} in {minutes:.0f} min"
                if speed:
                    text += f", {speed:.1f} km/h".replace(".", ",")
                if info.status != routes.ST_HOOK:
                    totals[p.id]["m"] += length
            legs[a.id] = text
    rows = []
    for n, s in enumerate(steps, start=1):
        pawn = story.pawn(s.pawn_id)
        t = totals.get(s.pawn_id)
        if t is not None:
            t["first"] = t["first"] or s.dt
            t["last"] = s.dt
            t["steps"] += 1
        ev = []
        if s.link == LINK_HOOK and s.link_target:
            tg = story.pawn(s.link_target)
            ev.append(f"Sale su {tg.name if tg else '?'}")
        if s.link == LINK_UNHOOK:
            ev.append("Scende dal veicolo")
        if s.note:
            ev.append(s.note)
        mk = ""
        if s.marker:
            mt = settings.marker_type(s.marker.type_id)
            files = [story.attachments[a] for a in s.marker.attachment_ids if a in story.attachments]
            mk = f"S{marker_no[s.id]} {mt.name if mt else 'Segnaposto'}"
            if files:
                mk += f", {len(files)} file"
            if s.marker.info:
                mk += f". {s.marker.info}"
        rows.append(Row(n, _fmt_dt(s.dt), pawn.name if pawn else s.pawn_id, _fmt_pos(story, s.position),
                        " · ".join(ev), mk, legs.get(s.id, "Ultimo step")))
    summary = []
    for p in pawns_kept:
        t = totals[p.id]
        tp = settings.pawn_type(p.type_id)
        summary.append({"name": p.name, "type": tp.name if tp else "", "steps": t["steps"],
                        "first": _fmt_dt(t["first"]) if t["first"] else "", "last": _fmt_dt(t["last"]) if t["last"] else "",
                        "length": _fmt_len(t["m"])})
    return rows, summary, marker_no


def _is_person(settings: Settings, type_id: str) -> bool:
    t = settings.pawn_type(type_id)
    return bool(t and t.category == "persona")


def write_csv(rows: list[Row], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["N.", "Data e ora", "Pedina", "Posizione", "Evento e note", "Segnaposto", "Verso lo step successivo"])
        for r in rows:
            w.writerow([r.n, r.when, r.pawn, r.position, r.event, r.marker, r.next_leg])


# ---------------------------------------------------------------- proiezione
class _Geo:
    """Web Mercator a zoom intero, in pixel dell'immagine."""

    def __init__(self, lat_min, lat_max, lng_min, lng_max):
        span_ok = None
        for z in range(18, 1, -1):
            x0, y1 = self._px(lat_min, lng_min, z)
            x1, y0 = self._px(lat_max, lng_max, z)
            if x1 - x0 <= MAX_SIDE - 2 * MARGIN and y1 - y0 <= MAX_SIDE - 2 * MARGIN - 160:
                span_ok = (z, x0, y0, x1, y1)
                break
        if not span_ok:
            z = 2
            x0, y1 = self._px(lat_min, lng_min, z)
            x1, y0 = self._px(lat_max, lng_max, z)
            span_ok = (z, x0, y0, x1, y1)
        self.z, x0, y0, x1, y1 = span_ok
        w = max(MIN_W, x1 - x0 + 2 * MARGIN)
        h = max(MIN_H, y1 - y0 + 2 * MARGIN + 160)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 - 80          # spazio per la legenda in basso
        self.ox, self.oy = cx - w / 2, cy - h / 2 + 80
        self.w, self.h = int(w), int(h)

    @staticmethod
    def _px(lat, lng, z):
        n = TILE * 2 ** z
        x = (lng + 180) / 360 * n
        s = math.sin(math.radians(max(-85, min(85, lat))))
        y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
        return x, y

    def pt(self, a, b) -> QPointF:
        x, y = self._px(a, b, self.z)
        return QPointF(x - self.ox, y - self.oy)

    def metres_px(self, lat: float) -> float:
        return TILE * 2 ** self.z / (40075016.686 * math.cos(math.radians(lat)))


class _Plan:
    def __init__(self, w_m, h_m, xs, ys):
        x_min, x_max = min(xs + [0.0]), max(xs + [w_m])
        y_min, y_max = min(ys + [0.0]), max(ys + [h_m])
        self.k = min((MAX_SIDE - 2 * MARGIN) / max(1e-6, x_max - x_min),
                     (MAX_SIDE - 2 * MARGIN - 160) / max(1e-6, y_max - y_min))
        self.w = int(max(MIN_W, (x_max - x_min) * self.k + 2 * MARGIN))
        self.h = int(max(MIN_H, (y_max - y_min) * self.k + 2 * MARGIN + 160))
        self.ox = (x_min + x_max) / 2 * self.k - self.w / 2
        self.oy = (y_min + y_max) / 2 * self.k - (self.h - 160) / 2

    def pt(self, a, b) -> QPointF:
        return QPointF(a * self.k - self.ox, b * self.k - self.oy)

    def metres_px(self, _lat=0.0) -> float:
        return self.k


# ---------------------------------------------------------------- sfondo
def _fetch_tile(template: str, z: int, x: int, y: int) -> Optional[QImage]:
    url = template.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y)).replace("{s}", "a")
    data = None
    if url.startswith("file:"):
        from urllib.parse import unquote, urlparse
        p = Path(unquote(urlparse(url).path.lstrip("/") if ":" in urlparse(url).path[1:3] else urlparse(url).path))
        if p.is_file():
            data = p.read_bytes()
    else:
        req = urllib.request.Request(url, headers={"User-Agent": f"{paths.APP_NAME}/{paths.APP_VERSION} (report)"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = r.read()
    if not data:
        return None
    img = QImage()
    return img if img.loadFromData(data) else None


def _draw_tiles(p: QPainter, geo: _Geo, settings: Settings, progress: Optional[Progress]) -> bool:
    template = settings.tile_template() if settings.map_source == MAP_LOCAL_TILES else (settings.tile_url or OSM_URL)
    tx0, ty0 = int(geo.ox // TILE), int(geo.oy // TILE)
    tx1, ty1 = int((geo.ox + geo.w) // TILE), int((geo.oy + geo.h) // TILE)
    tiles = [(x, y) for y in range(ty0, ty1 + 1) for x in range(tx0, tx1 + 1)]
    drawn, fails = 0, 0
    for n, (x, y) in enumerate(tiles, start=1):
        if fails >= 4 and drawn == 0:
            break
        try:
            img = _fetch_tile(template, geo.z, x % (2 ** geo.z), y)
        except Exception:
            img = None
        if img is None:
            fails += 1
            continue
        p.drawImage(QRectF(x * TILE - geo.ox, y * TILE - geo.oy, TILE, TILE), img)
        drawn += 1
        if progress and n % 8 == 0:
            progress(n, len(tiles), "Sfondo della mappa")
    return drawn > 0


# ---------------------------------------------------------------- disegno
def _wedge(proj, center, o, story: Story) -> QPolygonF:
    c = proj.pt(*center)
    if story.background.kind == BG_PLAN:
        r = o["range_m"] * proj.metres_px()
        ang = lambda d: QPointF(c.x() + r * math.sin(math.radians(d)), c.y() - r * math.cos(math.radians(d)))
    else:
        r = o["range_m"] * proj.metres_px(center[0])
        ang = lambda d: QPointF(c.x() + r * math.sin(math.radians(d)), c.y() - r * math.cos(math.radians(d)))
    pts = [c] + [ang(o["direction"] - o["aperture"] / 2 + o["aperture"] * i / 24) for i in range(25)]
    return QPolygonF(pts)


def _arrow(p: QPainter, a: QPointF, b: QPointF, color: QColor):
    dx, dy = b.x() - a.x(), b.y() - a.y()
    d = math.hypot(dx, dy)
    if d < 1:
        return
    ux, uy = dx / d, dy / d
    tip = QPointF((a.x() + b.x()) / 2 + ux * 6, (a.y() + b.y()) / 2 + uy * 6)
    left = QPointF(tip.x() - ux * 13 - uy * 7, tip.y() - uy * 13 + ux * 7)
    right = QPointF(tip.x() - ux * 13 + uy * 7, tip.y() - uy * 13 - ux * 7)
    p.setPen(QPen(QColor("#FFFFFF"), 1.5))
    p.setBrush(color)
    p.drawPolygon(QPolygonF([tip, left, right]))


def _filtered(data: dict, pawn_ids: Optional[set]) -> dict:
    if not pawn_ids:
        return data
    d = dict(data)
    d["pawns"] = [p for p in data["pawns"] if p["id"] in pawn_ids]
    d["frames"] = {k: v for k, v in data["frames"].items() if k in pawn_ids}
    d["markers"] = [m for m in data["markers"] if m["pawn"] in pawn_ids]
    # a bordo di un veicolo non esportato: il tratto si disegna con il colore della pedina
    d["hooks"] = {k: [h for h in v if h["target"] in pawn_ids] for k, v in data["hooks"].items() if k in pawn_ids}
    return d


@dataclass
class MapFrame:
    """Dove e come si disegna la mappa: serve anche all'interfaccia per preparare lo sfondo."""
    data: dict
    proj: object
    plan: bool
    plan_img: Optional[QImage]
    plan_wh: tuple

    def basemap_request(self) -> Optional[dict]:
        """Centro, zoom e misure per scaricare lo sfondo con la mappa del programma (solo mappe geografiche)."""
        if self.plan:
            return None
        g = self.proj
        n = TILE * 2 ** g.z
        cx, cy = g.ox + g.w / 2, g.oy + g.h / 2
        lng = cx / n * 360 - 180
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * cy / n))))
        return {"lat": lat, "lng": lng, "zoom": g.z, "width": g.w, "height": g.h}


def map_frame(doc: StoryDocument, settings: Settings, tracks: Optional[dict] = None,
              pawn_ids: Optional[set] = None) -> MapFrame:
    story = doc.story
    tracks = _tracks(doc) if tracks is None else tracks
    data = _filtered(build_playback(story, settings, tracks), pawn_ids)
    plan = story.background.kind == BG_PLAN

    pts = [(f[1], f[2]) for fr in data["frames"].values() for f in fr] + [tuple(m["pos"]) for m in data["markers"]]
    if not pts:
        pts = [(0.0, 0.0)]
    plan_img, plan_wh = None, (0.0, 0.0)
    if plan:
        bg = story.background
        if bg.plan_attachment_id in story.attachments:
            plan_img = QImage(str(doc.attachment_path(bg.plan_attachment_id)))
            mpp = bg.meters_per_pixel or 0.02
            if not plan_img.isNull():
                plan_wh = (plan_img.width() * mpp, plan_img.height() * mpp)
        proj = _Plan(plan_wh[0], plan_wh[1], [p[0] for p in pts], [p[1] for p in pts])
    else:
        lats, lngs = [p[0] for p in pts], [p[1] for p in pts]
        pad_lat = max(0.0008, (max(lats) - min(lats)) * 0.06)
        pad_lng = max(0.0010, (max(lngs) - min(lngs)) * 0.06)
        proj = _Geo(min(lats) - pad_lat, max(lats) + pad_lat, min(lngs) - pad_lng, max(lngs) + pad_lng)
    return MapFrame(data, proj, plan, plan_img, plan_wh)


def render_map(doc: StoryDocument, settings: Settings, progress: Optional[Progress] = None,
               tracks: Optional[dict] = None, use_tiles: bool = True, pawn_ids: Optional[set] = None,
               basemap: Optional[QImage] = None, frame: Optional[MapFrame] = None) -> tuple[QImage, str]:
    """Disegna la mappa. Restituisce l'immagine e una riga sullo sfondo usato.

    basemap: sfondo già pronto (preparato dall'interfaccia con la stessa mappa del programma).
    Senza basemap prova a scaricare i tile; se non ci riesce disegna su fondo neutro."""
    story = doc.story
    tracks = _tracks(doc) if tracks is None else tracks
    frame = frame or map_frame(doc, settings, tracks, pawn_ids)
    data, proj, plan, plan_img, plan_wh = frame.data, frame.proj, frame.plan, frame.plan_img, frame.plan_wh
    rows, summary, marker_no = chronology(story, settings, tracks, pawn_ids)

    img = QImage(proj.w, proj.h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#ECEEEA"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    tiles_ok = False
    bg_note = "senza sfondo"
    if plan and plan_img is not None and not plan_img.isNull():
        tl, br = proj.pt(0, 0), proj.pt(plan_wh[0], plan_wh[1])
        p.drawImage(QRectF(tl, br), plan_img)
        bg_note = "sfondo: planimetria"
    elif not plan and basemap is not None and not basemap.isNull():
        p.drawImage(QRectF(0, 0, proj.w, proj.h), basemap)
        tiles_ok = True
    elif not plan and use_tiles:
        tiles_ok = _draw_tiles(p, proj, settings, progress)
    if tiles_ok:
        bg_note = "sfondo: mappa"
    if tiles_ok or plan_img is not None:
        p.fillRect(QRectF(0, 0, proj.w, proj.h), QColor(255, 255, 255, 70))   # schiarisce lo sfondo

    pawns = {x["id"]: x for x in data["pawns"]}
    order = [x["id"] for x in data["pawns"]]

    # coni di telecamere e celle
    for m in data["markers"]:
        if m["orientation"]:
            c = QColor(m["cone"])
            fill = QColor(c)
            fill.setAlpha(34)
            p.setPen(QPen(c, 2))
            p.setBrush(fill)
            p.drawPolygon(_wedge(proj, m["pos"], m["orientation"], story))

    # percorsi: una linea per pedina, senza i tratti in cui è a bordo di un veicolo
    hooks = data["hooks"]
    for k, pid in enumerate(order):
        fr = data["frames"].get(pid) or []
        color = QColor(pawns[pid]["color"])
        off = (k - (len(order) - 1) / 2) * 3.0
        on_board = lambda t: any(h["t0"] < t < h["t1"] for h in hooks.get(pid, []))
        parts, jumps, cur = [], [], []
        for i, f in enumerate(fr):
            q = proj.pt(f[1], f[2])
            q = QPointF(q.x() + off, q.y() + off)
            if on_board(f[0]) or (i and f[3]):
                if f[3] and cur:
                    jumps.append((cur[-1], q))
                if len(cur) > 1:
                    parts.append(cur)
                cur = [] if on_board(f[0]) else [q]
                continue
            cur.append(q)
        if len(cur) > 1:
            parts.append(cur)
        for a, b in jumps:
            p.setPen(QPen(QColor("#5B6168"), 2.5, Qt.PenStyle.DashLine))
            p.drawLine(a, b)
        for part in parts:
            path = QPainterPath(part[0])
            for q in part[1:]:
                path.lineTo(q)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 230), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
            p.setPen(QPen(color, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
            # frecce di direzione ogni 220 px circa
            acc = 0.0
            for a, b in zip(part, part[1:]):
                d = math.hypot(b.x() - a.x(), b.y() - a.y())
                acc += d
                if acc > 220 and d > 18:
                    _arrow(p, a, b, color)
                    acc = 0.0

    obstacles: list[QRectF] = []
    later: list[tuple] = []      # etichette da sistemare alla fine: (priorità, punto, testo, colore, corpo, riquadro)
    # step: punti piccoli; inizio e fine di ogni pedina in evidenza
    font = QFont("Segoe UI", 11)
    font.setBold(True)
    p.setFont(font)
    for pid in order:
        seq = [s for s in story.steps_of(pid) if s.position.is_set()]
        color = QColor(pawns[pid]["color"])
        for s in seq:
            q = proj.pt(*(([s.position.x, s.position.y]) if plan else ([s.position.lat, s.position.lng])))
            p.setPen(QPen(QColor("#FFFFFF"), 2))
            p.setBrush(color)
            p.drawEllipse(q, 5, 5)
        if seq:
            for s, label in ((seq[0], "Partenza"), (seq[-1], "Arrivo")):
                q = proj.pt(*(([s.position.x, s.position.y]) if plan else ([s.position.lat, s.position.lng])))
                p.setPen(QPen(QColor("#FFFFFF"), 3))
                p.setBrush(color)
                p.drawRect(QRectF(q.x() - 9, q.y() - 9, 18, 18)) if label == "Arrivo" else p.drawEllipse(q, 10, 10)
                obstacles.append(QRectF(q.x() - 11, q.y() - 11, 22, 22))
                later.append((2, q, f"{label} {pawns[pid]['name']} {s.dt:%H:%M}", color, 11, True))

    # segnaposti numerati come nella tabella
    for m in data["markers"]:
        q = proj.pt(*m["pos"])
        color = QColor(pawns.get(m["pawn"], {}).get("color", "#16191D"))
        p.setPen(QPen(QColor("#FFFFFF"), 3))
        p.setBrush(QColor("#16191D"))
        p.drawEllipse(q, 17, 17)
        p.setPen(QPen(color, 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(q, 13, 13)
        p.setPen(QColor("#FFFFFF"))
        f = QFont("Segoe UI", 10)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(q.x() - 17, q.y() - 17, 34, 34), Qt.AlignmentFlag.AlignCenter, f"S{marker_no.get(m['stepId'], '')}")
        st = story.step(m["stepId"])
        obstacles.append(QRectF(q.x() - 19, q.y() - 19, 38, 38))
        later.append((1, q, f"{m['type']} {st.dt:%H:%M}" if st else m["type"], QColor("#16191D"), 10, True))

    # testi della storia (annotazioni di tipo testo)
    for a in story.annotations:
        if a.kind != "text" or not a.text or not a.position.is_set():
            continue
        q = proj.pt(*(([a.position.x, a.position.y]) if plan else ([a.position.lat, a.position.lng])))
        later.append((3, q, a.text, QColor(a.color or "#16191D"), max(10, min(22, a.size)), False))

    placed = list(obstacles)
    for _, q, text, color, size, boxed in sorted(later, key=lambda x: x[0]):
        _place_label(p, q, text, color, size, boxed, placed, proj.w, proj.h - 150)

    _legend(p, proj, story, data, summary, tiles_ok, plan, partial=bool(pawn_ids))
    p.end()
    return img, bg_note


def _place_label(p: QPainter, q: QPointF, text: str, color: QColor, size: int, boxed: bool,
                 placed: list[QRectF], max_w: float, max_h: float):
    """Mette l'etichetta vicino al punto, nel primo posto libero da altre etichette e simboli."""
    f = QFont("Segoe UI", size)
    f.setBold(True)
    p.setFont(f)
    fm = p.fontMetrics()
    w, h = fm.horizontalAdvance(text) + 12, fm.height() + 4
    tries = []
    for k in range(0, 7):
        for dy in ((0,) if k == 0 else (k * (h + 3), -k * (h + 3))):
            tries.append((q.x() + 22, q.y() - h / 2 + dy))
            tries.append((q.x() - 22 - w, q.y() - h / 2 + dy))
    best = None
    for x, y in tries:
        r = QRectF(x, y, w, h)
        if r.left() < 4 or r.top() < 4 or r.right() > max_w - 4 or r.bottom() > max_h - 4:
            continue
        if not any(r.intersects(o) for o in placed):
            best = r
            break
    if best is None:
        best = QRectF(q.x() + 22, q.y() - h / 2, w, h)
    if (best.center().x() - q.x()) ** 2 + (best.center().y() - q.y()) ** 2 > (w / 2 + 40) ** 2:
        p.setPen(QPen(QColor(22, 25, 29, 120), 1.2))           # filo verso il punto se l'etichetta si è allontanata
        anchor = QPointF(best.left() if best.left() > q.x() else best.right(), best.center().y())
        p.drawLine(q, anchor)
    placed.append(best.adjusted(-2, -2, 2, 2))
    _label(p, QPointF(best.left(), best.bottom() - 4), text, color, size, boxed)


def _label(p: QPainter, at: QPointF, text: str, color: QColor, size: int = 11, boxed: bool = True):
    f = QFont("Segoe UI", size)
    f.setBold(True)
    p.setFont(f)
    fm = p.fontMetrics()
    w, h = fm.horizontalAdvance(text) + 12, fm.height() + 4
    r = QRectF(at.x(), at.y() - h + 4, w, h)
    if boxed:
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(r, 4, 4)
    else:
        p.setPen(QColor(255, 255, 255, 220))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            p.drawText(r.translated(dx, dy), Qt.AlignmentFlag.AlignCenter, text)
    p.setPen(color)
    p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)


settings_tile_hint = [""]


def _legend(p: QPainter, proj, story: Story, data: dict, summary: list[dict], tiles_ok: bool, plan: bool,
            partial: bool = False):
    W, H = proj.w, proj.h
    band = QRectF(0, H - 150, W, 150)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 245))
    p.drawRect(band)
    p.setPen(QPen(QColor("#C9CDC6"), 1))
    p.drawLine(QPointF(0, H - 150), QPointF(W, H - 150))
    t0, t1 = story_bounds(story)
    f = QFont("Segoe UI", 20)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#16191D"))
    p.drawText(QRectF(40, H - 140, W * 0.5, 40), Qt.AlignmentFlag.AlignVCenter, story.title or "Storia")
    p.setFont(QFont("Segoe UI", 12))
    p.setPen(QColor("#3B4148"))
    p.drawText(QRectF(40, H - 100, W * 0.5, 26), Qt.AlignmentFlag.AlignVCenter,
               f"Dal {_fmt_dt(t0)} al {_fmt_dt(t1)}" + ("  ·  solo le pedine scelte" if partial else ""))
    foot = f"Disegnata con {paths.APP_NAME} {paths.APP_VERSION}"
    if tiles_ok:
        foot += " · Sfondo © OpenStreetMap contributors" if "openstreetmap" in (settings_tile_hint[0] or "openstreetmap") else " · Sfondo della mappa impostata"
    p.setFont(QFont("Segoe UI", 10))
    p.setPen(QColor("#5B6168"))
    p.drawText(QRectF(40, H - 44, W * 0.5, 22), Qt.AlignmentFlag.AlignVCenter, foot)

    # pedine
    x = W * 0.42
    f = QFont("Segoe UI", 12)
    p.setFont(f)
    for i, pw in enumerate(data["pawns"]):
        y = H - 128 + i * 26
        if y > H - 30:
            break
        p.setPen(QPen(QColor(pw["color"]), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x, y + 10), QPointF(x + 36, y + 10))
        s = next((s for s in summary if s["name"] == pw["name"]), None)
        p.setPen(QColor("#16191D"))
        txt = pw["name"] + (f"  ({s['length']})" if s and s["length"] != "0 m" else "")
        p.drawText(QRectF(x + 48, y, W * 0.22, 22), Qt.AlignmentFlag.AlignVCenter, txt)

    # simboli
    x2 = W * 0.66
    p.setFont(QFont("Segoe UI", 11))
    items = [("route", "Percorso, con freccia di direzione"), ("jump", "Salto senza percorso"),
             ("marker", "Segnaposto, numerato come nella cronologia"), ("cone", "Campo di telecamera o cella"),
             ("start", "Partenza (cerchio) e arrivo (quadrato)")]
    for i, (kind, text) in enumerate(items):
        y = H - 132 + i * 24
        c = QPointF(x2 + 18, y + 11)
        if kind == "route":
            p.setPen(QPen(QColor("#16191D"), 4))
            p.drawLine(QPointF(x2, y + 11), QPointF(x2 + 36, y + 11))
        elif kind == "jump":
            p.setPen(QPen(QColor("#5B6168"), 2.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x2, y + 11), QPointF(x2 + 36, y + 11))
        elif kind == "marker":
            p.setPen(QPen(QColor("#FFFFFF"), 2))
            p.setBrush(QColor("#16191D"))
            p.drawEllipse(c, 10, 10)
        elif kind == "cone":
            fill = QColor("#2563EB")
            fill.setAlpha(40)
            p.setPen(QPen(QColor("#2563EB"), 1.5))
            p.setBrush(fill)
            p.drawPolygon(QPolygonF([QPointF(x2 + 4, y + 20), QPointF(x2 + 32, y + 2), QPointF(x2 + 36, y + 18)]))
        else:
            p.setPen(QPen(QColor("#FFFFFF"), 2))
            p.setBrush(QColor("#16191D"))
            p.drawEllipse(QPointF(x2 + 8, y + 11), 7, 7)
            p.drawRect(QRectF(x2 + 22, y + 4, 14, 14))
        p.setPen(QColor("#16191D"))
        p.drawText(QRectF(x2 + 48, y, W * 0.3, 22), Qt.AlignmentFlag.AlignVCenter, text)

    # scala e nord, in alto a destra
    mpp = proj.metres_px(data["markers"][0]["pos"][0] if (data["markers"] and not plan) else 0)
    target = 160 / mpp if mpp else 100
    nice = next((v for v in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000) if v >= target * 0.7), 10000)
    px = nice * mpp
    x0, y0 = W - 60 - px, 50
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 230))
    p.drawRoundedRect(QRectF(x0 - 16, y0 - 34, px + 32, 56), 6, 6)
    p.setPen(QPen(QColor("#16191D"), 3))
    p.drawLine(QPointF(x0, y0), QPointF(x0 + px, y0))
    p.drawLine(QPointF(x0, y0 - 7), QPointF(x0, y0 + 7))
    p.drawLine(QPointF(x0 + px, y0 - 7), QPointF(x0 + px, y0 + 7))
    p.setFont(QFont("Segoe UI", 11))
    p.drawText(QRectF(x0, y0 - 32, px, 22), Qt.AlignmentFlag.AlignCenter, _fmt_len(nice))
    if not plan:
        nx, ny = W - 60 - px - 70, 40
        p.setBrush(QColor(255, 255, 255, 230))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(nx, ny + 6), 26, 26)
        p.setBrush(QColor("#16191D"))
        p.drawPolygon(QPolygonF([QPointF(nx, ny - 14), QPointF(nx - 9, ny + 12), QPointF(nx, ny + 6), QPointF(nx + 9, ny + 12)]))
        p.setPen(QColor("#16191D"))
        f = QFont("Segoe UI", 10)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(nx - 10, ny + 12, 20, 18), Qt.AlignmentFlag.AlignCenter, "N")


# ---------------------------------------------------------------- PDF
def _png_bytes(img: QImage) -> QByteArray:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return ba


def write_pdf(story: Story, map_img: QImage, rows: list[Row], summary: list[dict], path: Path,
              partial_names: Optional[list[str]] = None) -> None:
    from PySide6.QtCore import QUrl
    t0, t1 = story_bounds(story)
    e = html.escape
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 8))
    doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl("mappa.png"), map_img)
    page_w_px = 1050                     # larghezza utile in pixel del documento (A4 orizzontale)
    img_w = page_w_px
    img_h = int(map_img.height() * img_w / map_img.width())
    if img_h > 640:
        img_h = 640
        img_w = int(map_img.width() * img_h / map_img.height())
    parts = [
        f"<h2 style='margin:0'>{e(story.title or 'Storia')}</h2>",
        f"<p style='color:#5B6168;margin:2px 0 8px 0'>Cronologia degli spostamenti dal {_fmt_dt(t0)} al {_fmt_dt(t1)}"
        f" · {len(rows)} step · creata con {paths.APP_NAME} {paths.APP_VERSION}</p>",
        (f"<p style='margin:0 0 8px 0'>Solo le pedine scelte: {e(', '.join(partial_names))}</p>" if partial_names else ""),
        f"<p align='center'><img src='mappa.png' width='{img_w}' height='{img_h}'></p>",
        "<p style='page-break-before:always'></p>",
        "<h3>Riepilogo per pedina</h3>",
        "<table border='1' cellspacing='0' cellpadding='4' width='100%' style='border-color:#C9CDC6'>",
        "<tr style='background:#EEF2F1'><th align='left'>Pedina</th><th align='left'>Tipo</th><th align='left'>Step</th>"
        "<th align='left'>Primo step</th><th align='left'>Ultimo step</th><th align='left'>Distanza percorsa</th></tr>",
    ]
    for s in summary:
        parts.append(f"<tr><td>{e(s['name'])}</td><td>{e(s['type'])}</td><td>{s['steps']}</td><td>{s['first']}</td>"
                     f"<td>{s['last']}</td><td>{s['length']}</td></tr>")
    parts += [
        "</table><p style='color:#5B6168'>La distanza conta i tratti percorsi dalla pedina con i propri mezzi; "
        "i tratti a bordo di un veicolo sono nella distanza del veicolo.</p>",
        "<h3>Cronologia</h3>",
        "<table border='1' cellspacing='0' cellpadding='3' width='100%' style='border-color:#C9CDC6'>",
        "<thead><tr style='background:#EEF2F1'><th align='left' width='4%'>N.</th><th align='left' width='12%'>Data e ora</th>"
        "<th align='left' width='10%'>Pedina</th><th align='left' width='13%'>Posizione</th>"
        "<th align='left' width='20%'>Evento e note</th><th align='left' width='21%'>Segnaposto</th>"
        "<th align='left' width='20%'>Verso lo step successivo</th></tr></thead>",
    ]
    for r in rows:
        bg = " style='background:#FAFAF8'" if r.n % 2 == 0 else ""
        parts.append(f"<tr{bg}><td>{r.n}</td><td>{r.when}</td><td>{e(r.pawn)}</td><td>{e(r.position)}</td>"
                     f"<td>{e(r.event)}</td><td>{e(r.marker)}</td><td>{e(r.next_leg)}</td></tr>")
    parts.append("</table>")
    doc.setHtml("".join(parts))
    tables = [f for f in doc.rootFrame().childFrames()]
    from PySide6.QtGui import QTextTable
    for fr in tables:
        if isinstance(fr, QTextTable) and fr.rows() == len(rows) + 1:
            fmt = fr.format()
            fmt.setHeaderRowCount(1)
            fr.setFormat(fmt)

    writer = QPdfWriter(str(path))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape,
                                     QMarginsF(12, 12, 12, 12), QPageLayout.Unit.Millimeter))
    writer.setResolution(110)
    writer.setTitle(f"{story.title} - cronologia degli spostamenti")
    writer.setCreator(f"{paths.APP_NAME} {paths.APP_VERSION}")
    doc.setPageSize(QSizeF(writer.width(), writer.height()))
    doc.print_(writer)


# ---------------------------------------------------------------- tutto insieme
def write_report(doc: StoryDocument, settings: Settings, folder: Path, progress: Optional[Progress] = None,
                 use_tiles: Optional[bool] = None, pawn_ids: Optional[set] = None,
                 basemap: Optional[QImage] = None) -> tuple[list[Path], str]:
    """Scrive mappa, PDF e CSV. Restituisce i file creati e una riga sullo sfondo della mappa."""
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.instance() is None:
        raise RuntimeError("serve l'interfaccia grafica di StepTrace per disegnare la mappa")
    if use_tiles is None:                      # i test impostano STEPTRACE_NO_TILES per non andare in rete
        import os
        use_tiles = not os.environ.get("STEPTRACE_NO_TILES")
    settings_tile_hint[0] = settings.tile_template()
    pawn_ids = set(pawn_ids) if pawn_ids else None
    if pawn_ids and pawn_ids >= {p.id for p in doc.story.pawns}:
        pawn_ids = None
    tracks = _tracks(doc)
    if progress:
        progress(0, 1, "Disegno della mappa")
    img, bg_note = render_map(doc, settings, progress, tracks, use_tiles=use_tiles and basemap is None,
                              pawn_ids=pawn_ids, basemap=basemap)
    out_png = folder / MAP_PNG
    img.save(str(out_png), "PNG")
    if progress:
        progress(0, 1, "Cronologia degli spostamenti")
    rows, summary, _ = chronology(doc.story, settings, tracks, pawn_ids)
    out_csv = folder / REPORT_CSV
    write_csv(rows, out_csv)
    out_pdf = folder / REPORT_PDF
    names = [p.name for p in doc.story.pawns if pawn_ids and p.id in pawn_ids] or None
    write_pdf(doc.story, img, rows, summary, out_pdf, names)
    return [out_png, out_pdf, out_csv], bg_note
