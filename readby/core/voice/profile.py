"""Voice profiles: the finished, reusable output of the Voice Builder.

::

    voice_profiles/<slug>/
        profile.json      name, stats, build time, consent, source project
        reference.wav     ~10 s of *continuous* speech from the original recording
                          (real pauses intact) — the prompt for zero-shot cloning.
                          Chatterbox reads the first 10 s for timbre and the first
                          6 s for speaking style, so how the speaker pauses matters.
        dataset/
            wavs/*.wav    every kept clip
            metadata.csv  LJSpeech format (id|text|text) for fine-tuning
                          engines such as XTTS, Piper or StyleTTS2 later

A profile is self-contained: deleting the project afterwards is safe.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from readby.config import settings
from readby.core import ffmpeg
from readby.core import pacing
from readby.core.voice.processing import export_clip
from readby.core.voice.project import Clip, VoiceProject, slugify

FAST_TALKER_WPS = 3.2      # ~190 wpm and up: Chatterbox paces better with cfg_weight ≈ 0.3


@dataclass
class VoiceProfile:
    folder: Path
    name: str
    built_at: str = ""
    source_project: str = ""
    clip_count: int = 0
    dataset_seconds: float = 0.0
    reference_seconds: float = 0.0
    consent: bool = False
    note: str = ""
    reference_spans: list | None = None    # [[source name, start, end], ...] used for reference.wav
    pauses: dict | None = None             # PauseProfile as JSON
    exaggeration: float = 0.5              # Chatterbox: expressiveness
    cfg_weight: float = 0.5                # Chatterbox: lower = slower, more deliberate pacing

    @property
    def pause_profile(self) -> pacing.PauseProfile:
        return pacing.PauseProfile.from_json(self.pauses)

    def save(self) -> None:
        (self.folder / "profile.json").write_text(json.dumps(self.to_json(), indent=2), encoding="utf-8")

    @property
    def reference_wav(self) -> Path:
        return self.folder / "reference.wav"

    @property
    def dataset_dir(self) -> Path:
        return self.folder / "dataset"

    def to_json(self) -> dict:
        d = asdict(self)
        d.pop("folder")
        return d


def list_profiles() -> list[VoiceProfile]:
    out = []
    for f in sorted(Path(settings().profiles_dir).glob("*/profile.json")):
        try:
            out.append(load_profile(f.parent))
        except (OSError, ValueError, TypeError):
            continue
    return out


def load_profile(name_or_folder: str | Path) -> VoiceProfile:
    folder = Path(name_or_folder)
    if not folder.is_absolute():
        folder = Path(settings().profiles_dir) / str(name_or_folder)
    data = json.loads((folder / "profile.json").read_text(encoding="utf-8"))
    known = VoiceProfile.__dataclass_fields__.keys()
    return VoiceProfile(folder=folder, **{k: v for k, v in data.items() if k in known})


def plan_reference(project: VoiceProject, clips: list[Clip], target: float = 10.0, max_span: float = 12.0,
                   join_gap: float = 2.5) -> list[tuple[str, float, float]]:
    """Choose reference audio as spans of the *original* recording: [(source_id, start, end), ...].

    Neighbouring clips are taken together with the real pause between them
    instead of being stitched, so the model hears how this person actually
    pauses. A gap is only bridged if no rejected clip (another speaker, noise)
    sits inside it.

    * Pinned (★) clips: merged with their pinned neighbours; longest span first.
    * Otherwise: the best continuous 6–12 s window of kept clips. If the
      material is too choppy for that, the best clips are joined end to end.
    """
    order = {s.id: i for i, s in enumerate(project.sources)}
    rejected = [c for c in project.clips if not c.keep]

    def bridgeable(a: Clip, b: Clip) -> bool:
        if a.source_id != b.source_id or b.start - a.end > join_gap:
            return False
        return not any(r.source_id == a.source_id and r.start < b.start and r.end > a.end for r in rejected)

    def runs(cs: list[Clip]) -> list[list[Clip]]:
        cs = sorted(cs, key=lambda c: (order.get(c.source_id, 0), c.start))
        out: list[list[Clip]] = []
        for c in cs:
            if out and bridgeable(out[-1][-1], c):
                out[-1].append(c)
            else:
                out.append([c])
        return out

    pinned = [c for c in clips if c.ref]
    if pinned:
        spans = [(r[0].source_id, r[0].start, r[-1].end) for r in runs(pinned)]
        return sorted(spans, key=lambda s: -(s[2] - s[1]))

    best, best_val = None, -1.0
    for run in runs(clips):
        for i in range(len(run)):
            for j in range(i, len(run)):
                span = run[j].end - run[i].start
                if span > max_span:
                    break
                if span < 6.0:
                    continue
                seg = run[i:j + 1]
                quality = sum(c.score * c.duration for c in seg) / sum(c.duration for c in seg)
                fit = 1.0 - min(abs(span - target) / target, 1.0)
                val = 0.75 * quality + 0.25 * fit
                if val > best_val:
                    best, best_val = (run[i].source_id, run[i].start, run[j].end), val
    if best:
        return [best]

    ranked = sorted(clips, key=lambda c: -c.score)
    lead = next((c for c in ranked if c.duration >= 5.0), ranked[0])
    ranked = [lead] + [c for c in ranked if c is not lead]
    spans, total = [], 0.0
    for c in ranked:
        if total >= target:
            break
        spans.append((c.source_id, c.start, c.end))
        total += c.duration
    return spans


def build_profile(project: VoiceProject, name: str | None = None, reference_target: float = 10.0,
                  progress: Callable[[float, str], None] | None = None) -> VoiceProfile:
    if not project.consent:
        raise PermissionError("Confirm you have the right to use this voice before building a profile.")
    clips = project.kept_clips()
    if not clips:
        raise ValueError("No clips are marked Keep. Segment a source and keep at least one clip.")
    name = name or project.name
    folder = Path(settings().profiles_dir) / slugify(name)
    previous = None
    if folder.exists():
        try:
            previous = load_profile(folder)       # keep the user's expression/pace settings
        except (OSError, ValueError, TypeError):
            previous = None
        shutil.rmtree(folder)                      # rebuild in place
    wavs = folder / "dataset" / "wavs"
    wavs.mkdir(parents=True)

    steps = len(clips) + 3
    rows = []
    for i, c in enumerate(clips, 1):
        if progress:
            progress(i / steps, f"Exporting clip {i}/{len(clips)}")
        dst = wavs / f"{slugify(name)}_{i:04d}.wav"
        export_clip(project, c, dst)
        text = " ".join(c.text.split()).replace("|", " ")
        rows.append(f"{dst.stem}|{text}|{text}")
    (folder / "dataset" / "metadata.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    # Reference audio: continuous spans of the original recording.
    if progress:
        progress((len(clips) + 1) / steps, "Choosing reference audio")
    spans = plan_reference(project, clips, reference_target)
    parts = []
    for k, (sid, a, b) in enumerate(spans):
        part = folder / f"_ref{k}.wav"
        export_clip(project, Clip(id="ref", source_id=sid, start=a, end=b), part)
        parts.append(part)
    if len(parts) == 1:
        parts[0].replace(folder / "reference.wav")
    else:
        ffmpeg.concat_wavs(parts, folder / "reference.wav")
        for part in parts:
            part.unlink(missing_ok=True)
    ref_seconds = sum(b - a for _, a, b in spans)

    # The speaker's own pauses and pace, from transcribed word timings in kept clips.
    if progress:
        progress((len(clips) + 2) / steps, "Measuring pauses and pace")
    measured = pacing.measure([
        (s.words, [(c.start, c.end) for c in clips if c.source_id == s.id])
        for s in project.sources if s.words
    ])

    prof = VoiceProfile(
        folder=folder, name=name, built_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        source_project=project.folder.name, clip_count=len(clips),
        dataset_seconds=round(sum(c.duration for c in clips), 1), reference_seconds=round(ref_seconds, 1),
        consent=project.consent, note=project.speaker_note,
        reference_spans=[[project.source(sid).name if project.source(sid) else sid, round(a, 2), round(b, 2)]
                         for sid, a, b in spans],
        pauses=measured.to_json(),
    )
    if previous is not None:
        prof.exaggeration, prof.cfg_weight = previous.exaggeration, previous.cfg_weight
    elif measured.words_per_sec >= FAST_TALKER_WPS:
        prof.cfg_weight = 0.3                      # Chatterbox's advice for fast-talking references
    prof.save()
    if progress:
        progress(1.0, "Profile ready")
    return prof


def delete_profile(name: str) -> None:
    shutil.rmtree(Path(settings().profiles_dir) / name, ignore_errors=True)
