"""Riepilogo dell'esportazione: mappa, cronologia in PDF e CSV."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "esempi" / "Esempio 19 dicembre.steptrace"


@pytest.fixture
def doc():
    if not EXAMPLE.is_file():
        pytest.skip("storia di esempio non presente")
    from steptrace.storage import StoryDocument
    d = StoryDocument.open(EXAMPLE)
    yield d
    d.close()


def test_chronology_rows(doc):
    from steptrace import report
    from steptrace.settings import Settings
    rows, summary, markers = report.chronology(doc.story, Settings.from_dict({}), report._tracks(doc))
    assert len(rows) == len(doc.story.steps)
    assert [r.n for r in rows] == list(range(1, len(rows) + 1))
    assert len(markers) == sum(1 for s in doc.story.steps if s.marker)
    assert any(r.marker.startswith("S1 ") for r in rows)
    assert any("A bordo di" in r.next_leg for r in rows)
    assert {s["name"] for s in summary} == {p.name for p in doc.story.pawns}


def test_write_report(doc, tmp_path):
    from steptrace import report
    from steptrace.settings import Settings
    files, note = report.write_report(doc, Settings.from_dict({}), tmp_path, use_tiles=False)
    assert note == "senza sfondo"
    assert [f.name for f in files] == [report.MAP_PNG, report.REPORT_PDF, report.REPORT_CSV]
    assert all(f.stat().st_size > 1000 for f in files)
    assert files[1].read_bytes()[:4] == b"%PDF"
    lines = files[2].read_text(encoding="utf-8-sig").splitlines()
    assert lines[0].startswith("N.;Data e ora")
    assert len(lines) == len(doc.story.steps) + 1


def test_report_only_selected_pawns(doc, tmp_path):
    from steptrace import report
    from steptrace.settings import Settings
    st = Settings.from_dict({})
    tracks = report._tracks(doc)
    rows, summary, markers = report.chronology(doc.story, st, tracks, {"a"})
    assert {r.pawn for r in rows} == {"Soggetto A"}
    assert [s["name"] for s in summary] == ["Soggetto A"]
    frame = report.map_frame(doc, st, tracks, {"a"})
    assert [p["id"] for p in frame.data["pawns"]] == ["a"]
    assert all(m["pawn"] == "a" for m in frame.data["markers"])
    req = frame.basemap_request()
    assert req and req["width"] == frame.proj.w and 40.6 < req["lat"] < 40.65
    files, _ = report.write_report(doc, st, tmp_path, use_tiles=False, pawn_ids={"a"})
    lines = files[2].read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) == len(rows) + 1
