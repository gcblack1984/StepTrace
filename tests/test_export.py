import json
import zipfile

from steptrace import export
from steptrace.model import Annotation, Position
from steptrace.settings import default_settings
from steptrace.storage import StoryDocument

from test_core import sample_story


def fake_app(tmp_path):
    app = tmp_path / "app"
    (app / "_internal" / "sub").mkdir(parents=True)
    (app / "StepTrace.exe").write_bytes(b"MZ finto")
    (app / "_internal" / "lib.dll").write_bytes(b"x" * 100)
    (app / "_internal" / "sub" / "dati.pak").write_bytes(b"y")
    return app


def test_export_folder_player_and_zip(tmp_path):
    photo = tmp_path / "f.jpg"
    photo.write_bytes(b"foto")
    icons = tmp_path / "icone_utente"
    icons.mkdir()
    (icons / "abc.svg").write_text("<svg/>")
    s = default_settings()
    from steptrace.settings import MapIcon
    s.map_icons.append(MapIcon("abc", "Mia", "abc.svg"))
    s.map_icons.append(MapIcon("zzz", "Non usata", "zzz.svg"))
    doc = StoryDocument(sample_story())
    att = doc.add_attachment(photo)
    doc.story.step("s3").marker.attachment_ids = [att.id]
    doc.story.annotations = [Annotation("n1", "icon", Position(40.6, 17.9), icon_id="abc")]
    doc.dirty = True
    steps = []
    res = export.export_story(doc, s, tmp_path / "out", make_zip=True, app_dir=fake_app(tmp_path),
                              progress=lambda a, b, t: steps.append(t), icons_src=icons)
    f = res.folder
    assert f.name == "Prova - StepTrace"
    assert (f / "StepTracePlayer.exe").read_bytes() == b"MZ finto" and not (f / "StepTrace.exe").exists()
    assert (f / "_internal" / "sub" / "dati.pak").is_file()
    assert (f / "icone" / "abc.svg").is_file() and not (f / "icone" / "zzz.svg").exists()
    cfg, settings = export.load_player_config(f)
    assert cfg["story"] == "Prova.steptrace" and settings.pawn_type("auto")
    assert export.player_story_path(f, cfg) == res.story_file
    hashes = (f / "HASH_SHA256.txt").read_text(encoding="utf-8-sig")
    assert att.sha256 in hashes and "StepTracePlayer.exe" in hashes
    assert "doppio clic su StepTracePlayer.exe" in (f / "LEGGIMI.txt").read_text(encoding="utf-8-sig")
    assert doc.path is None and doc.dirty            # l'esportazione non tocca il file aperto
    with zipfile.ZipFile(res.zip_file) as z:
        assert "Prova - StepTrace/StepTracePlayer.exe" in z.namelist()
    reopened = StoryDocument.open(res.story_file, verify=False)
    assert reopened.story.annotations[0].icon_id == "abc"
    reopened.close()
    # seconda esportazione: cartella con nome diverso
    res2 = export.export_story(doc, s, tmp_path / "out", icons_src=icons)
    assert res2.folder.name == "Prova - StepTrace (2)" and res2.player_exe is None and res2.zip_file is None
    doc.close()


def test_missing_exe_cleans_up(tmp_path):
    doc = StoryDocument(sample_story())
    bad = tmp_path / "vuota"
    bad.mkdir()
    try:
        export.export_story(doc, default_settings(), tmp_path / "out", app_dir=bad, icons_src=tmp_path)
        assert False
    except export.ExportError as e:
        assert "StepTrace.exe" in str(e)
    assert not any((tmp_path / "out").iterdir())
    doc.close()


def test_find_player_folder(tmp_path):
    (tmp_path / "player.json").write_text(json.dumps({"story": "x.steptrace"}))
    assert export.find_player_folder(["StepTrace", "--player", str(tmp_path)]) == tmp_path
    assert export.find_player_folder(["StepTrace"]) is None
