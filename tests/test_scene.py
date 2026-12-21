from steptrace.model import (LINK_HOOK, SEG_DRAWN, SEG_GPS, Marker, Orientation, Pawn, Position, Segment, Step,
                             Story)
from steptrace.scene import build_scene
from steptrace.settings import default_settings


def test_scene_segments_and_markers():
    s = Story(start="2026-03-12T08:00:00", end="2026-03-12T09:00:00")
    s.pawns = [Pawn("a", "A", "pedone"), Pawn("b", "B", "auto", gps_attachment_id="g")]
    s.steps = [
        Step("1", "a", "2026-03-12T08:00:00", Position(40.0, 17.0), segment=Segment(SEG_DRAWN, [[40.1, 17.1]])),
        Step("2", "a", "2026-03-12T08:10:00", Position(40.2, 17.2), link=LINK_HOOK, link_target="b",
             marker=Marker("telecamera", orientation=Orientation(90, 60, 40))),
        Step("3", "a", "2026-03-12T08:20:00", Position(40.3, 17.3)),
        Step("4", "b", "2026-03-12T08:05:00", Position(40.5, 17.5), segment=Segment(SEG_GPS)),
        Step("5", "b", "2026-03-12T08:15:00", Position(40.6, 17.6)),
    ]
    from datetime import datetime
    sc = build_scene(s, default_settings(), gps_points={"b": [[40.55, 17.55]]},
                     gps_times={"b": [datetime(2026, 3, 12, 8, 10)]})
    segs = {(g["pawnId"], g["mode"]): g for g in sc["segments"]}
    assert len(segs[("a", SEG_DRAWN)]["points"]) == 3        # inizio, punto disegnato, fine
    assert ("a", "jump") not in segs                          # il tratto agganciato non si disegna
    assert len(segs[("b", SEG_GPS)]["points"]) == 3
    labels = [st["label"] for st in sc["steps"]]
    assert labels == [1, 2, 3, 4, 5]
    cam = next(st for st in sc["steps"] if st["id"] == "2")["marker"]
    assert cam["orientation"]["direction"] == 90 and cam["color"] == "#1D4ED8"


def test_gps_without_points_becomes_jump():
    s = Story()
    s.pawns = [Pawn("b", "B", "auto")]
    s.steps = [Step("1", "b", "2026-03-12T08:00:00", Position(1, 1), segment=Segment(SEG_GPS)),
               Step("2", "b", "2026-03-12T08:05:00", Position(2, 2))]
    sc = build_scene(s, default_settings())
    assert sc["segments"][0]["mode"] == "jump"
