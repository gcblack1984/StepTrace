import json
import zipfile
from datetime import datetime

import pytest

from steptrace import gps
from steptrace.model import (LINK_HOOK, SEG_DRAWN, Marker, Orientation, Pawn, Position, Segment, Step, Story,
                             kind_from_name)
from steptrace.settings import Settings, default_settings, load_settings, save_settings
from steptrace.storage import StoryDocument, StoryFileError


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("STEPTRACE_DATA_DIR", str(tmp_path / "data"))


def sample_story() -> Story:
    s = Story(title="Prova", start="2026-03-12T08:00:00", end="2026-03-12T09:00:00")
    s.pawns = [Pawn("a", "Soggetto A", "pedone"), Pawn("b", "Auto 1", "auto")]
    s.steps = [
        Step("s1", "a", "2026-03-12T08:00:00", Position(40.63, 17.93), segment=Segment(SEG_DRAWN, [[40.631, 17.931]])),
        Step("s2", "b", "2026-03-12T08:05:00", Position(40.632, 17.95)),
        Step("s3", "a", "2026-03-12T08:32:00", Position(40.635, 17.94), link=LINK_HOOK, link_target="b",
             marker=Marker("telecamera", info="Telecamera 4", orientation=Orientation(225, 60, 40))),
    ]
    return s


def test_kind_from_name():
    assert kind_from_name("A.JPG") == "foto"
    assert kind_from_name("x.mp4") == "video"
    assert kind_from_name("t.m4a") == "audio"
    assert kind_from_name("track.gpx") == "gps"
    assert kind_from_name("senza") == "altro"


def test_roundtrip_and_hashes(tmp_path):
    photo = tmp_path / "foto.jpg"
    photo.write_bytes(b"\xff\xd8 finta foto")
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video" * 1000)
    doc = StoryDocument(sample_story())
    a1 = doc.add_attachment(photo, description="Fotogramma")
    a2 = doc.add_attachment(video)
    assert doc.add_attachment(photo).id == a1.id          # stesso contenuto, nessun doppione
    doc.story.step("s3").marker.attachment_ids = [a1.id, a2.id]
    out = doc.save(tmp_path / "storia")
    assert out.suffix == ".steptrace"
    doc.close()

    with zipfile.ZipFile(out) as z:
        manifest = json.loads(z.read("manifest.json"))
    assert len(manifest["files"]) == 3

    doc2 = StoryDocument.open(out)
    assert doc2.integrity_issues == []
    m = doc2.story.step("s3").marker
    assert m.orientation.direction == 225 and len(m.attachment_ids) == 2
    assert doc2.attachment_path(a2.id).read_bytes() == video.read_bytes()
    assert doc2.story.step("s1").segment.points == [[40.631, 17.931]]
    doc2.close()


def test_tampering_detected(tmp_path):
    photo = tmp_path / "foto.jpg"
    photo.write_bytes(b"originale")
    doc = StoryDocument(sample_story())
    att = doc.add_attachment(photo)
    doc.story.step("s3").marker.attachment_ids = [att.id]
    out = doc.save(tmp_path / "s.steptrace")
    doc.close()
    # riscrive l'archivio cambiando la foto
    tampered = tmp_path / "t.steptrace"
    with zipfile.ZipFile(out) as zin, zipfile.ZipFile(tampered, "w") as zout:
        for n in zin.namelist():
            data = b"alterata" if n.startswith("attachments/") else zin.read(n)
            zout.writestr(n, data)
    doc2 = StoryDocument.open(tampered)
    assert any("alterato" in i.problem for i in doc2.integrity_issues)
    doc2.close()


def test_rejects_unsafe_archive(tmp_path):
    bad = tmp_path / "bad.steptrace"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("story.json", json.dumps(Story().to_dict()))
        z.writestr("../evil.txt", "x")
    with pytest.raises(StoryFileError):
        StoryDocument.open(bad)


def test_unused_attachments_pruned(tmp_path):
    f = tmp_path / "a.wav"
    f.write_bytes(b"audio")
    doc = StoryDocument(sample_story())
    doc.add_attachment(f)
    doc.save(tmp_path / "x.steptrace")
    assert doc.story.attachments == {}
    doc.close()


def test_validate():
    s = sample_story()
    assert s.validate() == []
    s.steps.append(Step("s4", "a", "2026-03-12T10:00:00", Position()))
    probs = " ".join(s.validate())
    assert "fuori dal periodo" in probs and "posizione" in probs


def test_settings_persist():
    s = load_settings()
    assert s.pawn_type("auto").name == "Autovettura"
    s.add_recent("C:/a.steptrace")
    s.overlap_distance_m = 45
    save_settings(s)
    s2 = load_settings()
    assert s2.recent_files[0].endswith("a.steptrace") and s2.overlap_distance_m == 45
    assert isinstance(Settings.from_dict({}), Settings)
    assert default_settings().marker_type("cella").orientable


def test_gps_csv_and_gpx(tmp_path):
    c = tmp_path / "t.csv"
    c.write_text("time;lat;lon\n2026-03-12 08:05:00;40,6320;17,9526\n2026-03-12 08:06:00;40.6330;17.9500\n",
                 encoding="utf-8")
    pts = gps.read_track(c)
    assert len(pts) == 2 and pts[1].speed_kmh > 0
    g = tmp_path / "t.gpx"
    g.write_text('<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
                 '<trkpt lat="40.1" lon="17.1"><time>2026-03-12T08:00:00</time></trkpt>'
                 '<trkpt lat="40.2" lon="17.2"><time>2026-03-12T08:10:00</time></trkpt>'
                 '</trkseg></trk></gpx>', encoding="utf-8")
    pts = gps.read_track(g)
    assert len(pts) == 2
    mid = gps.points_between(pts, datetime(2026, 3, 12, 7, 0), datetime(2026, 3, 12, 8, 5))
    assert mid == [[40.1, 17.1]]
    bad = tmp_path / "b.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(gps.GpsError):
        gps.read_track(bad)


def test_geocode_parse_and_url():
    from steptrace import geocode
    url = geocode.search_url("Via Roma 1, Brindisi")
    assert "q=Via+Roma+1%2C+Brindisi" in url and "format=jsonv2" in url
    data = '[{"display_name": "Via Roma, Brindisi", "lat": "40.63", "lon": "17.94", "boundingbox": ["40.62","40.64","17.93","17.95"]}, {"bad": 1}]'
    places = geocode.parse(data)
    assert len(places) == 1 and places[0].lat == 40.63 and places[0].bbox[1] == 40.64


def test_marker_allowed_kinds_roundtrip():
    s = default_settings()
    assert s.marker_type("telecamera").allowed_kinds == ["foto", "video"]
    old = {"marker_types": [{"id": "x", "name": "Vecchio", "icon": "punto", "orientable": False,
                             "default_aperture": 60, "default_range_m": 50}]}
    assert Settings.from_dict(old).marker_type("x").allowed_kinds == ["foto", "video", "audio"]


def test_gps_position_at():
    from datetime import datetime
    pts = [gps.GpsPoint(datetime(2026, 1, 1, 8, 0), 40.0, 17.0), gps.GpsPoint(datetime(2026, 1, 1, 8, 10), 40.1, 17.2)]
    assert gps.position_at(pts, datetime(2026, 1, 1, 8, 5)) == pytest.approx((40.05, 17.1))
    assert gps.position_at(pts, datetime(2026, 1, 1, 9, 0)) is None


def test_install_examples(tmp_path, monkeypatch):
    from steptrace import paths
    from steptrace.settings import Settings
    src = tmp_path / "app" / "esempi"
    src.mkdir(parents=True)
    (src / "Uno.steptrace").write_bytes(b"x")
    monkeypatch.setattr(paths, "examples_dir", lambda: src)
    monkeypatch.setattr(paths, "default_stories_dir", lambda: tmp_path / "Documenti" / "StepTrace")
    s = Settings.from_dict({})
    copied = paths.install_examples(s)
    assert [p.name for p in copied] == ["Uno.steptrace"]
    assert s.recent_files == [str(copied[0])] and s.examples_installed
    assert paths.install_examples(s) == []          # una volta sola
    assert Settings.from_dict(s.to_dict()).examples_installed
