"""Voice projects: the workspace behind one voice profile.

A project is a folder::

    voice_projects/<slug>/
        project.json        sources, clips, settings (human-readable)
        sources/            cleaned, normalized WAV of every imported file
        clips/              per-clip WAVs (written when the profile is built)

Original media is never modified or copied; only the extracted audio is kept.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from readby.config import settings


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", name).strip().replace(" ", "-").lower()
    return s[:60] or "voice"


@dataclass
class Source:
    id: str
    name: str                 # display name (original file name)
    original: str             # original path on disk
    kind: str                 # audio | video | text
    wav: str = ""             # cleaned WAV inside the project (audio/video only)
    duration: float = 0.0
    transcript: str = ""      # attached text (script / subtitles as plain text)
    subtitles: list = field(default_factory=list)   # [[start, end, text], ...]
    cleaned_with: str = ""    # description of the filters applied
    range_start: float = 0.0  # part of the original that was imported (seconds);
    range_end: float = 0.0    # 0/0 = the whole file
    words: list = field(default_factory=list)   # [[start, end, "word"], ...] from transcription


@dataclass
class Clip:
    id: str
    source_id: str
    start: float
    end: float
    text: str = ""
    keep: bool = True
    level_db: float = 0.0     # RMS loudness
    peak: float = 0.0         # 0..1, ~1 means clipping
    score: float = 0.0        # 0..1 quality heuristic
    ref: bool = False         # user-pinned as reference audio for the profile

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class VoiceProject:
    folder: Path
    name: str
    created: float = field(default_factory=time.time)
    consent: bool = False     # "I have the right to use this voice"
    speaker_note: str = ""
    sources: list[Source] = field(default_factory=list)
    clips: list[Clip] = field(default_factory=list)

    # -- persistence -----------------------------------------------------------
    @property
    def file(self) -> Path:
        return self.folder / "project.json"

    @property
    def sources_dir(self) -> Path:
        return self.folder / "sources"

    @property
    def clips_dir(self) -> Path:
        return self.folder / "clips"

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        data = {
            "name": self.name, "created": self.created, "consent": self.consent,
            "speaker_note": self.speaker_note,
            "sources": [asdict(s) for s in self.sources],
            "clips": [asdict(c) for c in self.clips],
        }
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.file)

    @classmethod
    def load(cls, folder: str | Path) -> "VoiceProject":
        folder = Path(folder)
        data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
        return cls(
            folder=folder, name=data["name"], created=data.get("created", 0),
            consent=data.get("consent", False), speaker_note=data.get("speaker_note", ""),
            sources=[Source(**s) for s in data.get("sources", [])],
            clips=[Clip(**c) for c in data.get("clips", [])],
        )

    @classmethod
    def create(cls, name: str) -> "VoiceProject":
        root = Path(settings().projects_dir)
        folder = root / slugify(name)
        n = 2
        while folder.exists():
            folder = root / f"{slugify(name)}-{n}"
            n += 1
        p = cls(folder=folder, name=name)
        p.sources_dir.mkdir(parents=True, exist_ok=True)
        p.save()
        return p

    # -- helpers ---------------------------------------------------------------
    def source(self, sid: str) -> Source | None:
        return next((s for s in self.sources if s.id == sid), None)

    def clips_for(self, sid: str) -> list[Clip]:
        return [c for c in self.clips if c.source_id == sid]

    def kept_clips(self) -> list[Clip]:
        return [c for c in self.clips if c.keep]

    @property
    def kept_seconds(self) -> float:
        return sum(c.duration for c in self.kept_clips())

    def remove_source(self, sid: str) -> None:
        src = self.source(sid)
        if src and src.wav:
            Path(src.wav).unlink(missing_ok=True)
        self.sources = [s for s in self.sources if s.id != sid]
        self.clips = [c for c in self.clips if c.source_id != sid]


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def list_projects() -> list[VoiceProject]:
    out = []
    for f in sorted(Path(settings().projects_dir).glob("*/project.json")):
        try:
            out.append(VoiceProject.load(f.parent))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out
