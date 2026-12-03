"""Core tests: loaders, exporter and the voice-builder pipeline.

Runs without any speech engine installed — a tone-generating fake engine stands
in for TTS. Needs FFmpeg. Run with:  python -m pytest -q
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import pytest

from readby import config
from readby.core import ffmpeg


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    s = config.Settings(export_dir=str(tmp_path / "exports"), profiles_dir=str(tmp_path / "profiles"),
                        projects_dir=str(tmp_path / "projects"))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config.Settings, "cache_dir", property(lambda self: tmp_path / "cache"))
    monkeypatch.setattr(config, "_settings", s)
    s.ensure_dirs()
    yield s


from readby.core.tts import TTSEngine


class ToneEngine(TTSEngine):
    """Stand-in TTS: 60 ms of tone per word with 0.3 s of silence either side, 24 kHz mono."""
    id = "tone"

    def synth(self, text: str, out_wav: Path) -> Path:
        n = int(24000 * 0.06 * max(1, len(text.split())))
        pad = b"\x00\x00" * int(24000 * 0.3)
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
            w.writeframes(pad + b"".join(struct.pack("<h", int(8000 * math.sin(i / 10))) for i in range(n)) + pad)
        return out_wav


def make_m4b(path: Path) -> Path:
    meta = path.with_suffix(".meta")
    meta.write_text(";FFMETADATA1\ntitle=Test Book\nartist=A. Writer\nalbum=Test Book\n"
                    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=4000\ntitle=Opening\n"
                    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=4000\nEND=9000\ntitle=The Middle\n"
                    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=9000\nEND=12000\ntitle=The End\n")
    ffmpeg.run(["-y", "-f", "lavfi", "-i", "sine=f=330:d=12", "-i", str(meta), "-map", "0:a",
                "-map_metadata", "1", "-map_chapters", "1", "-c:a", "aac", "-b:a", "48k", "-f", "mp4", str(path)])
    return path


# --------------------------------------------------------------------------- books

def test_split_for_speech_limits_length():
    from readby.core.book import split_for_speech
    text = "One. Two! Three? " + ("long clause, " * 60) + "End."
    chunks = split_for_speech(text, 120)
    assert chunks[0].startswith("One.")
    assert all(len(c) <= 121 for c in chunks)
    assert "".join(chunks).replace(" ", "").startswith("One.Two!Three?")


def test_m4b_chapters(tmp_path):
    from readby.core.loaders import open_book
    book = open_book(make_m4b(tmp_path / "book.m4b"))
    assert book.is_audio and book.title == "Test Book" and book.author == "A. Writer"
    assert [c.title for c in book.chapters] == ["Opening", "The Middle", "The End"]
    assert abs(book.total_duration - 12) < 0.3


def test_audio_folder_natural_sort(tmp_path):
    from readby.core.loaders import open_book
    for n in (1, 2, 10):
        ffmpeg.run(["-y", "-f", "lavfi", "-i", "sine=d=1", str(tmp_path / f"Track {n}.mp3")])
    book = open_book(tmp_path)
    assert [c.title for c in book.chapters] == ["Track 1", "Track 2", "Track 10"]


def test_text_book_chapters(tmp_path):
    from readby.core.loaders import open_book
    p = tmp_path / "story.txt"
    p.write_text("Chapter 1\nIt began.\nIt went on.\n\nChapter 2\nIt ended. Truly.\n", encoding="utf-8")
    book = open_book(p)
    assert not book.is_audio
    assert [c.title for c in book.chapters] == ["Chapter 1", "Chapter 2"]
    assert "It began. It went on." in book.chapters[0].text


def test_epub(tmp_path):
    from ebooklib import epub
    from readby.core.loaders import open_book
    b = epub.EpubBook()
    b.set_title("E Title"); b.add_author("E Author"); b.set_language("en")
    chs = []
    for i in (1, 2):
        c = epub.EpubHtml(title=f"Part {i}", file_name=f"c{i}.xhtml")
        c.content = f"<h1>Part {i}</h1><p>This is the body of part {i}. It has enough words to count.</p>"
        b.add_item(c); chs.append(c)
    b.toc = chs
    b.add_item(epub.EpubNcx()); b.add_item(epub.EpubNav())
    b.spine = chs
    epub.write_epub(str(tmp_path / "t.epub"), b)
    book = open_book(tmp_path / "t.epub")
    assert book.title == "E Title" and book.author == "E Author"
    assert [c.title for c in book.chapters] == ["Part 1", "Part 2"]


DATA = Path(__file__).parent / "data"


@pytest.mark.parametrize("name", ["sample.azw3", "sample.mobi"])
def test_kindle(name):
    from readby.core.loaders import open_book
    book = open_book(DATA / name)
    assert book.title == "The Test Voyage" and book.author == "Jane Writer"
    assert [c.title for c in book.chapters] == ["Chapter 1", "Chapter 2", "Chapter 3"]
    assert "chapter number 2" in book.chapters[1].text
    assert book.path == DATA / name


def test_kindle_drm_and_kfx_are_explained(tmp_path):
    import struct
    from readby.core.loaders import KINDLE_DRM_MESSAGE, KINDLE_KFX_MESSAGE, UnsupportedFormat, open_book
    raw = bytearray((DATA / "sample.azw3").read_bytes())
    rec0 = struct.unpack(">L", raw[78:82])[0]
    raw[rec0 + 12:rec0 + 14] = struct.pack(">H", 2)          # Mobipocket encryption
    (tmp_path / "locked.azw3").write_bytes(raw)
    (tmp_path / "kfx.azw").write_bytes(b"\xeaDRMION\xee" + b"\0" * 100)
    (tmp_path / "new.azw3").write_bytes(b"CONT" + b"\0" * 100)
    with pytest.raises(UnsupportedFormat, match="copy-protected"):
        open_book(tmp_path / "locked.azw3")
    with pytest.raises(UnsupportedFormat) as e:
        open_book(tmp_path / "kfx.azw")
    assert str(e.value) == KINDLE_DRM_MESSAGE
    with pytest.raises(UnsupportedFormat) as e:
        open_book(tmp_path / "new.azw3")
    assert str(e.value) == KINDLE_KFX_MESSAGE


# --------------------------------------------------------------------------- export

def test_export_text_book_m4b(tmp_path):
    from readby.core import exporter
    from readby.core.loaders import open_book
    p = tmp_path / "s.txt"
    p.write_text("Chapter 1\nHello there. General words.\n\nChapter 2\nGoodbye now.\n", encoding="utf-8")
    book = open_book(p)
    job = exporter.ExportJob(book, [0, 1], "m4b", "single", tmp_path / "out", engine=ToneEngine())
    outs = exporter.run_export(job, lambda f, m: None, lambda: False)
    info = ffmpeg.probe(outs[0])
    assert outs[0].suffix == ".m4b" and len(info.chapters) == 2
    assert info.chapters[1].title == "Chapter 2"


def test_export_audio_split_mp3(tmp_path):
    from readby.core import exporter
    from readby.core.loaders import open_book
    book = open_book(make_m4b(tmp_path / "b.m4b"))
    job = exporter.ExportJob(book, [0, 2], "mp3", "split", tmp_path / "out")
    outs = exporter.run_export(job, lambda f, m: None, lambda: False)
    assert [o.name for o in outs] == ["001 - Opening.mp3", "002 - The End.mp3"]
    assert abs(ffmpeg.probe(outs[1]).duration - 3) < 0.3


def test_export_audio_merge(tmp_path):
    from readby.core import exporter
    from readby.core.loaders import open_book
    book = open_book(make_m4b(tmp_path / "b.m4b"))
    job = exporter.ExportJob(book, [1, 2], "m4b", "single", tmp_path / "out")
    out = exporter.run_export(job, lambda f, m: None, lambda: False)[0]
    info = ffmpeg.probe(out)
    assert abs(info.duration - 8) < 0.4 and [c.title for c in info.chapters] == ["The Middle", "The End"]


def test_export_cancel(tmp_path):
    from readby.core import exporter
    from readby.core.loaders import open_book
    book = open_book(make_m4b(tmp_path / "b.m4b"))
    job = exporter.ExportJob(book, [0, 1], "mp3", "split", tmp_path / "out")
    with pytest.raises(exporter.Cancelled):
        exporter.run_export(job, lambda f, m: None, lambda: True)


# --------------------------------------------------------------------------- voice builder

def make_speechlike(path: Path, seconds: int = 20) -> Path:
    """Tone bursts: 3 s on, 1 s off — splits cleanly at the pauses."""
    ffmpeg.run(["-y", "-f", "lavfi", "-i",
                f"aevalsrc='0.3*sin(2*PI*180*t)*sin(2*PI*3*t)*lt(mod(t\\,4)\\,3)':s=24000:d={seconds}",
                "-f", "lavfi", "-i", f"color=c=black:s=64x64:d={seconds}", "-shortest",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)])
    return path


def test_voice_pipeline(tmp_path):
    from readby.core.voice import processing
    from readby.core.voice.profile import build_profile, list_profiles
    from readby.core.voice.project import VoiceProject

    video = make_speechlike(tmp_path / "interview.mp4")
    (tmp_path / "interview.srt").write_text(
        "1\n00:00:00,000 --> 00:00:03,000\nFirst line.\n\n2\n00:00:04,000 --> 00:00:07,000\n<i>Second</i> line.\n",
        encoding="utf-8")
    proj = VoiceProject.create("Test Voice")
    src = processing.import_file(proj, video, processing.CleanOptions(denoise=False))
    assert src.kind == "video" and abs(src.duration - 20) < 0.5
    assert src.subtitles[1][2] == "Second line."            # sidecar .srt picked up

    clips = processing.segment_by_silence(proj, src)
    assert 4 <= len(clips) <= 6
    assert all(2.0 <= c.duration <= 12.5 for c in clips)

    sub_clips = processing.segment_by_subtitles(proj, src)
    assert [c.text for c in sub_clips] == ["First line.", "Second line."]

    with pytest.raises(PermissionError):
        build_profile(proj)
    proj.consent = True
    for c in proj.clips:
        c.keep = True
    prof = build_profile(proj, "Narrator")
    assert prof.reference_wav.exists() and prof.clip_count == 2
    rows = (prof.dataset_dir / "metadata.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0].endswith("|First line.|First line.")
    assert [p.name for p in list_profiles()] == ["Narrator"]

    proj.save()
    # Round-trip the project file.
    again = VoiceProject.load(proj.folder)
    assert again.consent and len(again.clips) == 2


def test_parse_vtt():
    from readby.core.voice.processing import parse_subtitles
    cues = parse_subtitles("WEBVTT\n\n00:01.500 --> 00:03.000\nHi &amp; bye\n")
    assert cues == [[1.5, 3.0, "Hi & bye"]]


# --------------------------------------------------------------------------- long-video workflow

def test_import_beginning_and_end_only(tmp_path):
    from readby.core.voice import processing
    from readby.core.voice.project import VoiceProject

    video = make_speechlike(tmp_path / "talk.mp4", 40)
    (tmp_path / "talk.srt").write_text(
        "1\n00:00:01,000 --> 00:00:03,000\nEarly line.\n\n"
        "2\n00:00:20,000 --> 00:00:22,000\nMiddle line.\n\n"
        "3\n00:00:33,000 --> 00:00:35,000\nLate line.\n", encoding="utf-8")
    proj = VoiceProject.create("Ranges")
    ranges = processing.head_tail_ranges(40, 10 / 60)          # first and last 10 s
    assert ranges == [(0.0, 10.0), (30.0, 40.0)]
    a, b = processing.import_parts(proj, video, ranges, processing.CleanOptions.natural())
    assert abs(a.duration - 10) < 0.3 and abs(b.duration - 10) < 0.3
    assert (b.range_start, b.range_end) == (30.0, 40.0) and "[0:30–0:40]" in b.name
    # Subtitles are clipped to each part and re-timed to it.
    assert [t for *_, t in a.subtitles] == ["Early line."]
    assert b.subtitles == [[3.0, 5.0, "Late line."]]
    # Re-cleaning keeps the same part of the original.
    processing.reclean(proj, b, processing.CleanOptions())
    assert abs(b.duration - 10) < 0.3


def test_parse_ranges():
    from readby.core.voice.processing import parse_ranges
    assert parse_ranges("0:00-2:30, 27:30 - end") == [(0, 150), (1650, float("inf"))]
    assert parse_ranges("1:00:00-1:02:00") == [(3600, 3720)]
    with pytest.raises(ValueError):
        parse_ranges("5:00-1:00")


def test_two_pass_normalize_hits_target(tmp_path):
    from readby.core.voice.processing import CleanOptions, extract_audio
    src = tmp_path / "quiet.wav"
    ffmpeg.run(["-y", "-f", "lavfi", "-i",
                "aevalsrc='0.02*sin(2*PI*200*t)*lt(mod(t\\,2)\\,1.5)':s=24000:d=12", str(src)])
    out = extract_audio(src, tmp_path / "out.wav", CleanOptions.natural())
    proc = ffmpeg.run(["-i", str(out), "-af", "ebur128", "-f", "null", "-"], check=False)
    import re as _re
    integrated = float(_re.findall(r"I:\s+(-?[\d.]+) LUFS", proc.stderr.decode())[-1])
    assert abs(integrated + 20) < 1.5


def test_segments_with_background_bed():
    """Pauses are found even when the 'silence' is a constant noise bed (room tone / music)."""
    import numpy as np
    from readby.core.voice.processing import find_segments
    sr = 16000
    t = np.arange(sr * 30) / sr
    bed = 0.03 * np.sin(2 * np.pi * 60 * t)                       # ~-33 dBFS: louder than -35 dB
    speech = 0.3 * np.sin(2 * np.pi * 180 * t) * ((t % 5) < 4)   # 4 s talk, 1 s pause
    segs = find_segments((bed + speech).astype(np.float32), sr)
    assert len(segs) == 6
    for s, e in segs:
        assert 3.9 <= e - s <= 4.5                               # cut inside the pauses


def test_long_speech_split_at_quietest_point():
    import numpy as np
    from readby.core.voice.processing import find_segments
    sr = 16000
    t = np.arange(sr * 20) / sr
    env = np.where(np.abs(t - 9.0) < 0.1, 0.2, 1.0)               # a dip at 9 s, never silent
    segs = find_segments((0.3 * env * np.sin(2 * np.pi * 180 * t)).astype(np.float32), sr, max_len=12)
    assert len(segs) == 2 and abs(segs[0][1] - 9.0) < 0.3


def test_whisper_words_grouping():
    from types import SimpleNamespace as W
    from readby.core.voice.transcribe import _words_to_rows
    words, t = [], 0.0
    for i in range(60):                                  # 60 words, 0.3 s each, no punctuation
        gap = 0.4 if i == 30 else 0.05                   # one real pause mid-way
        words.append(W(word=f" w{i}", start=t, end=t + 0.3))
        t += 0.3 + gap
    rows = _words_to_rows(words, min_len=2.0, max_len=12.0)
    assert all(e - s <= 12.0 for s, e, _ in rows)        # long run is split, not dropped
    assert sum(len(r[2].split()) for r in rows) == 60    # every word kept
    assert any(r[2].endswith("w30") for r in rows)       # cut at the real pause


def test_reference_is_about_ten_seconds_and_respects_pins(tmp_path):
    from readby.core.voice import processing
    from readby.core.voice.profile import build_profile
    from readby.core.voice.project import VoiceProject
    video = make_speechlike(tmp_path / "v.mp4", 40)
    proj = VoiceProject.create("Ref")
    src = processing.import_file(proj, video)
    clips = processing.segment_by_silence(proj, src)
    proj.consent = True
    for c in clips:
        c.keep = True
    auto = build_profile(proj, "Auto")
    assert 9.0 <= auto.reference_seconds <= 14.0
    clips[-1].ref = True
    pinned = build_profile(proj, "Pinned")
    assert abs(pinned.reference_seconds - clips[-1].duration) < 0.01


# --------------------------------------------------------------------------- pauses & pacing

def test_chunks_respect_paragraphs():
    from readby.core.book import Chapter
    ch = Chapter("c", text="Title.\n\nOne. Two.\n\nThree.")
    assert ch.chunks == ["Title.", "One. Two.", "Three."]
    assert ch.breaks == ["paragraph", "paragraph", "chapter"]


def test_measure_pauses_only_from_kept_speech():
    from readby.core import pacing
    words, t = [], 0.0
    for i in range(40):
        end_sentence = i % 5 == 4
        words.append([t, t + 0.3, f"w{i}" + ("." if end_sentence else "")])
        t += 0.3 + (0.6 if end_sentence else 0.08)
    # An unkept stretch with very long pauses (e.g. another speaker) must not count.
    words += [[t + 2.0, t + 2.3, "other."], [t + 4.9, t + 5.2, "speaker."]]
    keep = [(0.0, t)]
    p = pacing.measure([(words, keep)])
    assert p.measured and p.samples >= 7
    assert abs(p.sentence - 0.6) < 0.01
    assert p.paragraph >= p.sentence * 1.4
    assert 2.5 < p.words_per_sec < 3.5


def test_render_trims_model_silence_and_adds_pause(tmp_path):
    from readby.core import pacing
    from readby.core.exporter import wav_duration
    eng = ToneEngine()
    eng.pauses = pacing.PauseProfile(sentence=0.5, paragraph=1.2, chapter=2.0)
    raw = eng.synth_cached("five words in this chunk")
    a = eng.render("five words in this chunk", "sentence")
    b = eng.render("five words in this chunk", "paragraph")
    speech = 0.06 * 5
    assert abs(wav_duration(raw) - (speech + 0.6)) < 0.02                   # model's own 0.3 s + 0.3 s
    assert abs(wav_duration(a) - (speech + pacing.LEAD_IN + pacing.TAIL + 0.5)) < 0.03
    assert abs(wav_duration(b) - wav_duration(a) - 0.7) < 0.01


def test_reference_is_one_continuous_take_with_real_pauses(tmp_path):
    from readby.core.voice import processing
    from readby.core.voice.profile import build_profile, plan_reference
    from readby.core.voice.project import VoiceProject
    video = make_speechlike(tmp_path / "v.mp4", 40)                         # 3 s talk / 1 s pause
    proj = VoiceProject.create("Cont")
    src = processing.import_file(proj, video)
    clips = processing.segment_by_silence(proj, src)
    for c in clips:
        c.keep = True
    clips[3].keep = False                                                   # e.g. someone else talking
    spans = plan_reference(proj, proj.kept_clips())
    assert len(spans) == 1
    sid, a, b = spans[0]
    assert 6.0 <= b - a <= 12.0
    assert not (a < clips[3].end and b > clips[3].start)                    # never bridges a rejected clip
    # The span is original audio: it contains the real ~1 s pauses, not stitched 0.4 s joins.
    inside = [c for c in clips if c.keep and a <= c.start and c.end <= b]
    assert len(inside) >= 2

    proj.consent = True
    prof = build_profile(proj, "Cont")
    assert prof.reference_spans and len(prof.reference_spans) == 1
    assert abs(ffmpeg.probe(prof.reference_wav).duration - (b - a)) < 0.1


def test_profile_gets_measured_pauses_and_fast_talker_preset(tmp_path):
    from readby.core.voice import processing
    from readby.core.voice.profile import build_profile, load_profile
    from readby.core.voice.project import VoiceProject
    proj = VoiceProject.create("Fast")
    src = processing.import_file(proj, make_speechlike(tmp_path / "v.mp4", 20))
    processing.segment_by_silence(proj, src)
    # Pretend Whisper heard a fast talker: 0.2 s words, 0.04 s gaps, sentence pause 0.4 s.
    words, t = [], 0.0
    while t < 19:
        for k in range(8):
            words.append([t, t + 0.2, "w" + ("." if k == 7 else "")])
            t += 0.2 + (0.4 if k == 7 else 0.04)
    src.words = words
    proj.consent = True
    prof = build_profile(proj, "Fast")
    pp = prof.pause_profile
    assert pp.measured and abs(pp.sentence - 0.4) < 0.01 and pp.words_per_sec > 3.2
    assert prof.cfg_weight == 0.3
    prof.cfg_weight, prof.exaggeration = 0.45, 0.7                # user tweaks in the tester...
    prof.save()
    again = build_profile(proj, "Fast")                           # ...survive a rebuild
    assert (again.cfg_weight, again.exaggeration) == (0.45, 0.7)
    assert load_profile("fast").pause_profile.sentence == pp.sentence


# ---------------------------------------------------------------- natural voices library

def test_voice_catalogue_is_consistent():
    from readby.core import voice_library as lib
    ids = [v.id for p in lib.PACKS.values() for v in p.voices]
    assert len(ids) == len(set(ids))
    sids = sorted(v.sid for v in lib.KOKORO.voices)
    assert sids == list(range(28))                       # English speakers of Kokoro v1.0
    assert all(p.url.startswith("https://") and p.url.endswith(".tar.bz2") for p in lib.PACKS.values())
    assert lib.find_voice("af_heart").id == "kokoro:af_heart"    # setting saved by older versions
    assert lib.find_voice("piper-cori:0").accent == "UK"
    assert lib.find_voice("nope:1") is None


def test_voice_download_installs_and_lists(tmp_path, monkeypatch):
    import tarfile
    from readby.core import voice_library as lib
    from readby.core.tts import NaturalEngine
    pack = lib.PACKS["piper-cori"]
    src = tmp_path / "src" / pack.archive
    (src / "espeak-ng-data").mkdir(parents=True)
    (src / "tokens.txt").write_text("a 1\n")
    (src / "en_GB-cori-high.onnx").write_bytes(b"x" * 100)
    served = tmp_path / "served"
    served.mkdir()
    with tarfile.open(served / f"{pack.archive}.tar.bz2", "w:bz2") as tf:
        tf.add(src, arcname=pack.archive)
    monkeypatch.setattr(lib, "RELEASES", served.as_uri() + "/")

    assert not lib.is_installed(pack)
    assert not NaturalEngine.is_available()[0] or not lib.installed_voices()
    seen = []
    lib.download(pack, progress=lambda f, m="": seen.append(f))
    assert lib.is_installed(pack) and seen[-1] == 1.0
    assert [v.id for v in lib.installed_voices()] == ["piper-cori:0"]
    assert not (lib.voices_dir() / "_downloads" / f"{pack.archive}.tar.bz2").exists()


def test_voice_download_can_be_cancelled(tmp_path, monkeypatch):
    import threading
    from readby.core import voice_library as lib
    served = tmp_path / "served"
    served.mkdir()
    (served / f"{lib.KOKORO.archive}.tar.bz2").write_bytes(b"\0" * 3_000_000)
    monkeypatch.setattr(lib, "RELEASES", served.as_uri() + "/")
    ev = threading.Event()
    ev.set()
    with pytest.raises(lib.DownloadCancelled):
        lib.download(lib.KOKORO, cancel=ev)
    assert not lib.is_installed(lib.KOKORO)


def test_write_wav_roundtrip(tmp_path):
    import numpy as np
    from readby.core.tts import write_wav
    out = tmp_path / "a.wav"
    write_wav(out, np.sin(np.linspace(0, 100, 24000)).astype("float32") * 2, 24000)   # clipped, not wrapped
    with wave.open(str(out)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (24000, 1, 24000)


# --------------------------------------------------------------------------- reading naturally

@pytest.mark.parametrize("written, said", [
    ("Dr. Watson met Mr. and Mrs. Hudson.", "Doctor Watson met Mister and Missus Hudson."),
    ("She lived on Baker St. near St. Paul's.", "She lived on Baker Street near Saint Paul's."),
    ("See Ch. 3 on p. 45, item No. 7.", "See Chapter three on page forty-five, item Number seven."),
    ("CHAPTER XII", "Chapter twelve"),
    ("Henry VIII and Charles I of England.", "Henry the Eighth and Charles the First of England."),
    ("World War II ended in 1945.", "World War two ended in nineteen forty-five."),
    ("It cost $3.50, about 40% more.", "It cost three dollars and fifty cents, about forty percent more."),
    ("In the 1920s and the '60s.", "In the nineteen twenties and the sixties."),
    ("On July 4, 1776 at 3:30.", "On July fourth, seventeen seventy-six at three thirty."),
    ("The 21st time, 1,250 people.", "The twenty-first time, one thousand two hundred fifty people."),
    ("From 1914–18.", "From nineteen fourteen to nineteen eighteen."),
    ("I said no. I went home.", "I said no. I went home."),
    ("So I. Then I left.", "So I. Then I left."),
    ("Malcolm X and Appendix C.", "Malcolm X and Appendix C."),
    ("He was 6 ft. tall.", "He was six feet tall."),
])
def test_text_is_made_speakable(written, said):
    from readby.core.textnorm import for_speech
    assert for_speech(written) == said


def test_number_words():
    from readby.core.textnorm import number_words, ordinal_words, year_words
    assert number_words(0) == "zero"
    assert number_words(1_000_005) == "one million and five"
    assert ordinal_words(22) == "twenty-second" and ordinal_words(100) == "one hundredth"
    assert year_words(1905) == "nineteen oh five" and year_words(2005) == "two thousand and five"
    assert year_words(1900) == "nineteen hundred" and year_words(2024) == "twenty twenty-four"


def test_name_list_and_headings():
    from readby.core.textnorm import for_speech
    names = {"Hermione": "Her-my-oh-nee", "Siobhan": "Shiv-awn"}
    assert for_speech("Hermione's wand and SIOBHAN.", names) == "Her-my-oh-nee's wand and Shiv-awn."
    assert for_speech("The Boy Who Lived", heading=True) == "The Boy Who Lived."


def test_sentences_dont_break_at_abbreviations():
    from readby.core.book import sentences
    s = sentences('Dr. Watson met J. R. Hudson at No. 5 Baker St. on a Tuesday. It was late... and cold. '
                  '"Hello!" he said. Pi is 3.14. Done')
    assert s == ["Dr. Watson met J. R. Hudson at No. 5 Baker St. on a Tuesday.", "It was late... and cold.",
                 '"Hello!" he said.', "Pi is 3.14.", "Done"]


def test_headings_and_long_sentences_get_their_own_pauses():
    from readby.core import pacing
    from readby.core.book import Chapter
    long = "She waited, then left; " + "the night went on and on, " * 12 + "and finally ended."
    ch = Chapter("c", text=f"CHAPTER IV\n\nThe Return\n\nShort one. {long}\n\nLast.")
    assert ch.chunks[:2] == ["CHAPTER IV", "The Return"]
    assert ch.breaks[:2] == ["heading", "heading"]
    assert "phrase" in ch.breaks                       # the long sentence was split gently
    assert ch.breaks[-1] == "chapter"
    p = pacing.PauseProfile()
    assert p.after("phrase") < p.after("sentence") < p.after("paragraph") <= p.after("heading")


def test_render_speaks_the_cleaned_text(isolated_settings):
    said = []

    class Fake(ToneEngine):
        def synth(self, text, out_wav):
            said.append(text)
            return super().synth(text, out_wav)
    isolated_settings.pronunciations = {"Sherlock": "Sher-lock"}
    Fake().render("Dr. Sherlock read Ch. II.", "sentence")
    assert said == ["Doctor Sher-lock read Chapter two."]


def test_expressive_catalogue_and_resampling():
    import numpy as np

    from readby.core import expressive as ex
    assert all((ex.narrators_dir() / f"{n.key}.wav").exists() for n in ex.NARRATORS)
    assert {v for v, _ in ex.voices()} >= {n.id for n in ex.NARRATORS}
    assert len(ex.files()) == 9 and not ex.is_installed()
    x = ex.read_wav_24k(ex.narrators_dir() / "heart.wav")
    assert 5 < x.size / ex.SAMPLE_RATE < 15
    tone = np.sin(2 * np.pi * 440 * np.arange(16000) / 16000).astype(np.float32)
    up = ex.resample(tone, 16000, 24000)
    assert up.size == 24000 and abs(np.abs(up[1000:-1000]).max() - 1.0) < 0.05
    assert ex.tidy_for_model("hello there") == "Hello there."
