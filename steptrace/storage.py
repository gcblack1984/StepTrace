"""Apertura e salvataggio dei file .steptrace.

Un file .steptrace è un archivio zip con:
  story.json        dati della storia
  manifest.json     hash SHA-256 di ogni file dell'archivio
  attachments/...   copie degli allegati (foto, video, audio, GPS, planimetrie)

Mentre la storia è aperta, i file stanno in una cartella di lavoro temporanea.
Il salvataggio scrive prima un file temporaneo e poi sostituisce quello vecchio,
così un'interruzione non lascia mai un archivio a metà.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Optional

from . import paths
from .model import Attachment, Story, kind_from_name, new_id, now_iso

STORY_FILE = "story.json"
MANIFEST_FILE = "manifest.json"
ATT_DIR = "attachments"
_CHUNK = 1024 * 1024
_COMPRESSED_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".mp4", ".avi", ".mov", ".mkv",
                   ".wmv", ".m4v", ".webm", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".wma", ".amr", ".zip"}


class StoryFileError(Exception):
    """Errore di apertura o salvataggio, con messaggio pronto per l'utente."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^\w.\- ]+", "_", name, flags=re.UNICODE).strip(" .")
    return stem[:120] or "file"


def peek(path: str | Path) -> Optional[dict]:
    """Legge solo titolo, periodo e numero di pedine, per l'elenco delle storie recenti."""
    try:
        with zipfile.ZipFile(path) as z:
            d = json.loads(z.read(STORY_FILE).decode("utf-8"))
        return {"title": d.get("title", ""), "start": d.get("start", ""), "end": d.get("end", ""),
                "pawns": len(d.get("pawns", [])), "steps": len(d.get("steps", []))}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


@dataclass
class IntegrityIssue:
    filename: str
    problem: str


class StoryDocument:
    """Una storia aperta, con la sua cartella di lavoro."""

    def __init__(self, story: Optional[Story] = None, path: Optional[Path] = None):
        self.story = story or Story()
        self.path: Optional[Path] = Path(path) if path else None
        self._tmp = tempfile.TemporaryDirectory(prefix="steptrace_")
        self.workspace = Path(self._tmp.name)
        (self.workspace / ATT_DIR).mkdir(exist_ok=True)
        self.dirty = path is None
        self.integrity_issues: list[IntegrityIssue] = []

    # ---- allegati
    def attachment_path(self, att_id: str) -> Path:
        att = self.story.attachments[att_id]
        return self.workspace / ATT_DIR / att.stored

    def add_attachment(self, source: str | Path, kind: Optional[str] = None, description: str = "") -> Attachment:
        src = Path(source)
        if not src.is_file():
            raise StoryFileError(f"Il file {src.name} non esiste o non è leggibile.")
        digest = sha256_file(src)
        for att in self.story.attachments.values():
            if att.sha256 == digest:
                if description and not att.description:
                    att.description = description
                return att
        att_id = new_id()
        stored = f"{att_id}_{_safe_name(src.name)}"
        shutil.copy2(src, self.workspace / ATT_DIR / stored)
        att = Attachment(att_id, src.name, stored, kind or kind_from_name(src.name), digest,
                         src.stat().st_size, description)
        self.story.attachments[att_id] = att
        self.dirty = True
        return att

    def referenced_attachment_ids(self) -> set[str]:
        s = self.story
        ids = {p.gps_attachment_id for p in s.pawns if p.gps_attachment_id}
        if s.background.plan_attachment_id:
            ids.add(s.background.plan_attachment_id)
        for st in s.steps:
            if st.marker:
                ids.update(st.marker.attachment_ids)
        return ids

    def prune_attachments(self) -> list[str]:
        """Toglie gli allegati che nessuna parte della storia usa più."""
        used = self.referenced_attachment_ids()
        removed = []
        for att_id in list(self.story.attachments):
            if att_id not in used:
                att = self.story.attachments.pop(att_id)
                (self.workspace / ATT_DIR / att.stored).unlink(missing_ok=True)
                removed.append(att.filename)
        return removed

    # ---- salvataggio
    def save(self, path: Optional[str | Path] = None) -> Path:
        target = Path(path) if path else self.path
        if target is None:
            raise StoryFileError("Scegli dove salvare la storia.")
        target = self._write(target)
        self.path = target
        self.dirty = False
        return target

    def save_copy(self, path: str | Path) -> Path:
        """Scrive una copia della storia senza cambiare il file aperto né lo stato di modifica."""
        dirty = self.dirty
        out = self._write(Path(path))
        self.dirty = dirty
        return out

    def _write(self, target: Path) -> Path:
        if target.suffix.lower() != paths.STORY_EXT:
            target = target.with_suffix(paths.STORY_EXT)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.prune_attachments()
        self.story.modified_at = now_iso()

        story_bytes = json.dumps(self.story.to_dict(), ensure_ascii=False, indent=2).encode("utf-8")
        files = {STORY_FILE: hashlib.sha256(story_bytes).hexdigest()}
        for att in self.story.attachments.values():
            p = self.workspace / ATT_DIR / att.stored
            if not p.is_file():
                raise StoryFileError(f"Manca il file {att.filename} nella cartella di lavoro.")
            files[f"{ATT_DIR}/{att.stored}"] = att.sha256
        manifest = {"app": paths.APP_NAME, "app_version": paths.APP_VERSION, "saved_at": now_iso(),
                    "algorithm": "SHA-256", "files": files}

        tmp = target.with_name(target.name + ".tmp")
        try:
            with zipfile.ZipFile(tmp, "w") as z:
                z.writestr(STORY_FILE, story_bytes, compress_type=zipfile.ZIP_DEFLATED)
                for att in self.story.attachments.values():
                    p = self.workspace / ATT_DIR / att.stored
                    ctype = zipfile.ZIP_STORED if p.suffix.lower() in _COMPRESSED_EXT else zipfile.ZIP_DEFLATED
                    z.write(p, f"{ATT_DIR}/{att.stored}", compress_type=ctype)
                z.writestr(MANIFEST_FILE, json.dumps(manifest, ensure_ascii=False, indent=2),
                           compress_type=zipfile.ZIP_DEFLATED)
            tmp.replace(target)
        except OSError as e:
            tmp.unlink(missing_ok=True)
            raise StoryFileError(f"Non riesco a salvare il file: {e.strerror or e}") from e
        return target

    # ---- apertura
    @classmethod
    def open(cls, path: str | Path, verify: bool = True) -> "StoryDocument":
        path = Path(path)
        if not path.is_file():
            raise StoryFileError(f"Il file {path.name} non esiste.")
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile as e:
            raise StoryFileError(f"{path.name} non è un file StepTrace valido.") from e
        with z:
            names = z.namelist()
            if STORY_FILE not in names:
                raise StoryFileError(f"{path.name} non contiene una storia.")
            for n in names:
                pp = PurePosixPath(n)
                if pp.is_absolute() or ".." in pp.parts or (n not in (STORY_FILE, MANIFEST_FILE)
                                                            and pp.parts[0] != ATT_DIR):
                    raise StoryFileError(f"{path.name} contiene un percorso non ammesso ({n}).")
            story_bytes = z.read(STORY_FILE)
            try:
                story = Story.from_dict(json.loads(story_bytes.decode("utf-8")))
            except (ValueError, KeyError, TypeError) as e:
                raise StoryFileError(f"I dati della storia sono illeggibili: {e}") from e
            manifest = json.loads(z.read(MANIFEST_FILE)) if MANIFEST_FILE in names else {"files": {}}
            doc = cls(story, path)
            for n in names:
                if n.startswith(ATT_DIR + "/") and not n.endswith("/"):
                    dest = doc.workspace / ATT_DIR / PurePosixPath(n).name
                    with z.open(n) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out, _CHUNK)
        if verify:
            doc.integrity_issues = doc._verify(story_bytes, manifest.get("files", {}))
        doc.dirty = False
        return doc

    def _verify(self, story_bytes: bytes, manifest_files: dict) -> list[IntegrityIssue]:
        issues: list[IntegrityIssue] = []
        expected = manifest_files.get(STORY_FILE)
        if expected and expected != hashlib.sha256(story_bytes).hexdigest():
            issues.append(IntegrityIssue(STORY_FILE, "i dati della storia sono stati modificati fuori da StepTrace"))
        if not manifest_files:
            issues.append(IntegrityIssue(MANIFEST_FILE, "manca l'elenco degli hash: integrità non verificabile"))
        for att in self.story.attachments.values():
            p = self.workspace / ATT_DIR / att.stored
            if not p.is_file():
                issues.append(IntegrityIssue(att.filename, "file mancante nell'archivio"))
                continue
            actual = sha256_file(p)
            if actual != att.sha256 or manifest_files.get(f"{ATT_DIR}/{att.stored}", actual) != actual:
                issues.append(IntegrityIssue(att.filename, "l'hash non corrisponde: il file è stato alterato"))
        return issues

    def close(self) -> None:
        self._tmp.cleanup()
