"""Ricerca di indirizzi e luoghi con il servizio Nominatim di OpenStreetMap.

Il servizio è gratuito ma chiede un nome dell'applicazione nella richiesta e non più di una ricerca
al secondo: StepTrace fa una ricerca solo quando l'utente preme Cerca.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlencode

from . import paths

URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = f"{paths.APP_NAME}/{paths.APP_VERSION} (Windows desktop app)"


@dataclass
class Place:
    name: str
    lat: float
    lng: float
    bbox: list[float] | None = None     # [sud, nord, ovest, est]


def search_url(query: str, limit: int = 6) -> str:
    return URL + "?" + urlencode({"q": query, "format": "jsonv2", "limit": limit, "accept-language": "it"})


def parse(data: bytes | str) -> list[Place]:
    items = json.loads(data)
    out = []
    for it in items:
        try:
            bb = [float(x) for x in it.get("boundingbox", [])] or None
            out.append(Place(it.get("display_name", ""), float(it["lat"]), float(it["lon"]), bb))
        except (KeyError, ValueError, TypeError):
            continue
    return out
