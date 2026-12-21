from datetime import datetime

from steptrace import playback
from steptrace.gps import GpsPoint
from steptrace.model import (LINK_HOOK, LINK_UNHOOK, SEG_DRAWN, SEG_GPS, Marker, Orientation, Pawn, Position,
                             Segment, Step, Story)
from steptrace.settings import default_settings


def story():
    s = Story(title="T", start="2026-03-12T08:00:00", end="2026-03-12T09:00:00")
    s.pawns = [Pawn("a", "A", "pedone"), Pawn("b", "Auto", "auto", gps_attachment_id="g")]
    s.steps = [
        Step("a1", "a", "2026-03-12T08:00:00", Position(40.000, 17.000), note="esce",
             segment=Segment(SEG_DRAWN, [[40.000, 17.010]])),
        Step("a2", "a", "2026-03-12T08:10:00", Position(40.010, 17.010)),                 # tratto successivo: salto
        Step("a3", "a", "2026-03-12T08:20:00", Position(40.020, 17.020), link=LINK_HOOK, link_target="b",
             marker=Marker("telecamera", ["f1"], "info", Position(40.021, 17.021), Orientation(90, 60, 40))),
        Step("a4", "a", "2026-03-12T08:40:00", Position(40.040, 17.040), link=LINK_UNHOOK),
        Step("b1", "b", "2026-03-12T08:20:00", Position(40.020, 17.020), segment=Segment(SEG_GPS)),
        Step("b2", "b", "2026-03-12T08:40:00", Position(40.040, 17.040)),
    ]
    return s


def track():
    return [GpsPoint(datetime(2026, 3, 12, 8, m), 40.0 + m * 0.001 - 0.000, 17.0 + m * 0.001, 30.0) for m in range(21, 40)]


def test_frames_drawn_jump_hook_and_gps():
    s = story()
    t0 = datetime(2026, 3, 12, 8, 0)
    fr = playback.build_frames(s, {"b": track()}, t0)
    a = fr["a"]
    # tratto disegnato: il punto intermedio cade a metà tempo (i due lati sono lunghi uguali in gradi)
    assert a[0][:3] == [0, 40.0, 17.0] and 250 < a[1][0] < 350
    # il salto: a3 arriva con salto=1 e prima resta fermo su a2
    a3 = next(f for f in a if f[0] == 1200)
    assert a3[3] == 1
    assert playback.position_at(a, 1100) == [40.010, 17.010]
    # agganciato: segue i punti GPS dell'auto
    assert playback.position_at(a, 1800) == playback.position_at(fr["b"], 1800)
    assert len(fr["b"]) == 2 + 19
    assert playback.position_at(a, -5) is None


def test_overlaps_exclude_hook_but_report_hook_events():
    s = story()
    data = playback.build_playback(s, default_settings(), {"b": track()})
    kinds = [e["kind"] for e in data["overlaps"]]
    assert "aggancio" in kinds and "sgancio" in kinds
    assert "incontro" not in kinds        # vicini solo perché agganciati


def test_build_playback_contents():
    s = story()
    s.attachments = {}
    data = playback.build_playback(s, default_settings(), {"b": track()})
    assert data["duration"] == 3600
    assert [st["n"] for st in data["steps"]] == [1, 2, 3, 4, 5, 6]
    m = data["markers"][0]
    assert m["pos"] == [40.021, 17.021] and m["orientation"]["direction"] == 90 and m["files"] == []
    assert data["notes"] == [{"t": 0.0, "pawn": "a", "text": "esce"}]
    assert len(data["gps"]["b"]) == 19
    lanes = {p: [x["mode"] for x in v] for p, v in data["lanes"].items()}
    assert lanes["a"] == ["drawn", "jump", "hook"] and lanes["b"] == ["gps"]
    assert data["hooks"]["a"][0]["target"] == "b"


def test_meeting_detected():
    s = Story(start="2026-03-12T08:00:00", end="2026-03-12T08:10:00")
    s.pawns = [Pawn("a", "A", "pedone"), Pawn("c", "C", "pedone")]
    s.steps = [Step("1", "a", "2026-03-12T08:00:00", Position(40.0, 17.0), segment=Segment(SEG_DRAWN)),
               Step("2", "a", "2026-03-12T08:10:00", Position(40.0, 17.01)),
               Step("3", "c", "2026-03-12T08:00:00", Position(40.0, 17.01), segment=Segment(SEG_DRAWN)),
               Step("4", "c", "2026-03-12T08:10:00", Position(40.0, 17.0))]
    ev = playback.build_playback(s, default_settings(), {})["overlaps"]
    assert len(ev) == 1 and ev[0]["kind"] == "incontro" and 250 < ev[0]["t0"] < 310


def test_annotations_roundtrip():
    s = story()
    playback.annotations_from_js(s, [{"id": "x", "kind": "text", "pos": [40.1, 17.1], "text": "Ciao", "size": 20,
                                      "visibility": "steps", "steps": ["a1"]}])
    d = playback.build_playback(s, default_settings(), {})["annotations"][0]
    assert d["pos"] == [40.1, 17.1] and d["steps"] == ["a1"] and d["size"] == 20
