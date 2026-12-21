from datetime import datetime

from steptrace import routes
from steptrace.gps import GpsPoint
from steptrace.model import BG_PLAN, LINK_HOOK, SEG_DRAWN, SEG_GPS, Pawn, Position, Segment, Step, Story


def story():
    s = Story(start="2026-03-12T08:00:00", end="2026-03-12T09:00:00")
    s.pawns = [Pawn("a", "A", "pedone"), Pawn("b", "B", "auto")]
    s.steps = [
        Step("1", "a", "2026-03-12T08:00:00", Position(40.0000, 17.0000)),
        Step("2", "a", "2026-03-12T08:10:00", Position(40.0090, 17.0000), segment=Segment(SEG_DRAWN, [[40.005, 17.001]])),
        Step("3", "a", "2026-03-12T08:20:00", Position(40.0100, 17.0100), link=LINK_HOOK, link_target="b"),
        Step("4", "a", "2026-03-12T08:30:00", Position(40.0200, 17.0200)),
        Step("5", "b", "2026-03-12T08:00:00", Position(40.0000, 17.0000), segment=Segment(SEG_GPS)),
        Step("6", "b", "2026-03-12T08:10:00", Position(40.0100, 17.0000)),
    ]
    return s


def track():
    t = lambda m: datetime(2026, 3, 12, 8, m)
    return [GpsPoint(t(m), 40.0 + m * 0.001, 17.0 + (0.00001 if m % 2 else 0)) for m in range(0, 11)]


def test_status_of_each_segment():
    s = story()
    segs = routes.segments_of(s, "a")
    assert [x.status for x in segs] == [routes.ST_JUMP, routes.ST_DRAWN, routes.ST_HOOK]
    assert not segs[2].editable
    b = routes.segments_of(s, "b", track())
    assert b[0].status == routes.ST_GPS and "9 punti" in b[0].note
    assert routes.segments_of(s, "b", [])[0].status == routes.ST_GPS_EMPTY


def test_set_modes():
    s = story()
    st = s.step("1")
    routes.set_drawn(st, [[40.003, 17.0], [40.006, 17.0]])
    assert st.segment.mode == SEG_DRAWN and len(st.segment.points) == 2
    routes.set_drawn(st, [])
    assert routes.segment_status(s, st, s.step("2")).status == routes.ST_STRAIGHT
    routes.set_gps(st)
    assert st.segment.points == []
    routes.set_jump(st)
    assert routes.segment_status(s, st, s.step("2")).status == routes.ST_JUMP


def test_simplify_keeps_corners():
    line = [[40.0, 17.0], [40.0005, 17.0], [40.001, 17.0], [40.001, 17.0005], [40.001, 17.001]]
    out = routes.simplify(line, 2.0)
    assert out == [[40.0, 17.0], [40.001, 17.0], [40.001, 17.001]]
    plan = [[0, 0], [5, 0.1], [10, 0], [10, 10]]
    assert routes.simplify(plan, 1.0, geographic=False) == [[0, 0], [10, 0], [10, 10]]


def test_gps_to_drawn_is_simplified():
    s = story()
    tr = track()
    tr[5] = GpsPoint(tr[5].time, tr[5].lat, 17.001)                  # deviazione di circa 85 m
    pts = routes.gps_as_drawn_points(s, s.step("5"), s.step("6"), tr, tolerance_m=3)
    # restano solo i tre angoli della deviazione, gli altri punti allineati spariscono
    assert pts == [[tr[4].lat, 17.0], [tr[5].lat, 17.001], [tr[6].lat, 17.0]]


def test_length_and_speed():
    s = story()
    a, b = s.step("2"), s.step("3")    # tratto disegnato di circa 1,3 km in 10 minuti
    length = routes.path_length_m(s, a, b)
    assert 1200 < length < 1500
    assert 7 < routes.speed_kmh(s, a, b) < 9
    assert routes.speed_kmh(s, s.step("1"), a) is None          # salto
    s.background.kind = BG_PLAN
    p1 = Step("x", "a", "2026-03-12T08:00:00", Position(x=0, y=0), segment=Segment(SEG_DRAWN, [[3, 0]]))
    p2 = Step("y", "a", "2026-03-12T08:00:10", Position(x=3, y=4))
    assert routes.path_length_m(s, p1, p2) == 7
