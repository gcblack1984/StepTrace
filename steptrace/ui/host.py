"""Ciò che il player chiede a chi lo ospita: storia aperta, impostazioni, tracciati, planimetria, icone.

L'editor fa da ospite nell'app completa; StoryHost fa lo stesso nel player esportato."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtGui import QImageReader

from .. import gps
from ..model import BG_PLAN
from ..settings import Settings
from ..storage import StoryDocument


def read_track(doc: StoryDocument, pawn_id: str):
    p = doc.story.pawn(pawn_id)
    if not p or not p.gps_attachment_id or p.gps_attachment_id not in doc.story.attachments:
        return None
    try:
        return gps.read_track(doc.attachment_path(p.gps_attachment_id))
    except gps.GpsError:
        return None


def plan_info(doc: StoryDocument) -> Optional[dict]:
    s = doc.story
    if s.background.kind != BG_PLAN or s.background.plan_attachment_id not in s.attachments:
        return None
    path = doc.attachment_path(s.background.plan_attachment_id)
    sz = QImageReader(str(path)).size()
    if not sz.isValid():
        return None
    mpp = s.background.meters_per_pixel or 0.02
    return {"planUrl": path.as_uri(), "planW": sz.width() * mpp, "planH": sz.height() * mpp}


class StoryHost:
    def __init__(self, doc: StoryDocument, settings: Settings, icons_dir: Path):
        self.doc = doc
        self.settings = settings
        self.icons_dir = icons_dir
        self._tracks: dict = {}

    def track_for(self, pawn_id: str):
        if pawn_id not in self._tracks:
            self._tracks[pawn_id] = read_track(self.doc, pawn_id)
        return self._tracks[pawn_id]

    def plan_info(self):
        return plan_info(self.doc)

    def icon_url(self, name: str) -> str:
        return (self.icons_dir / name).as_uri()
