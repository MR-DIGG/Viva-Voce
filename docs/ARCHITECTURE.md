# Architecture

Viva Voce has two layers. **`readby/core`** holds all the logic and has no UI imports, so it can be tested and scripted on its own. **`readby/ui`** is a thin PySide6 (Qt 6) front end over it.

```
readby/
├── __main__.py           python -m readby
├── app.py                MainWindow: sidebar, page stack, status bar, shortcuts
├── config.py             Settings dataclass ⇄ data/settings.json; data folder paths
├── core/
│   ├── ffmpeg.py         locate/run FFmpeg; probe (duration, tags, chapters); decode; silence detection
│   ├── book.py           Book / Chapter model; text cleanup; sentence chunking; format sets
│   ├── loaders.py        open_book(path) → Book, for every input format
│   ├── tts.py            TTSEngine interface + System / Natural / Clone engines; synthesis cache;
│   │                     render() = synthesize → trim model silence → append the right pause
│   ├── voice_library.py  catalogue of downloadable natural voices (Kokoro, Piper), download +
│   │                     unpack into data/voices/<pack>, and sherpa-onnx synthesis
│   ├── pacing.py         PauseProfile; measure a speaker's pauses/pace from word timings; pace_wav()
│   ├── exporter.py       ExportJob → M4B/MP3/M4A/WAV files with chapters and cover art
│   └── voice/
│       ├── project.py    VoiceProject / Source / Clip ⇄ project.json
│       ├── processing.py import + clean (FFmpeg filter chain), subtitle parsing,
│       │                 silence/subtitle segmentation, clip scoring, clip export
│       ├── transcribe.py faster-whisper → sentence-aligned clips with text
│       └── profile.py    build/list/load/delete VoiceProfile (reference.wav + dataset)
└── ui/
    ├── theme.py          palette + Qt stylesheet
    ├── icons.py          inline-SVG line icons, tinted at runtime
    ├── tasks.py          run_task(): background QRunnables with progress → status bar
    ├── reader.py         Reader: playback/position model for audio and narrated books
    ├── waveform.py       Waveform widget (regions, playhead, drag-select)
    ├── player_page.py    Listen page + ExportDialog
    ├── voices_page.py    Voices page: browse, download, try and use natural voices
    ├── voice_page.py     Voice Builder page + CleanDialog
    └── settings_page.py  Settings page + engine status
```

## Key design decisions

**One Book model for every format.** A `Chapter` is either a span of an audio file (`file`, `start`, `end`) or a piece of text (`text`, read as `chunks`). The player, exporter and UI never branch on file type, only on `book.is_audio`.

**FFmpeg as the only media dependency.** Probing, decoding, filtering, chapter reading (FFMETADATA) and encoding all go through the `ffmpeg` binary. `ffprobe` isn't needed, which lets the pip-installable `imageio-ffmpeg` binary act as a zero-setup fallback. Playback uses Qt Multimedia, which has its own FFmpeg backend.

**Every TTS engine has the same contract.** An engine implements `voices()` and `synth(text, wav_path)`. `synth_cached()` keys a WAV cache on engine + voice + rate + text (and, for clones, the profile build stamp), so:
- live reading synthesizes about 3 chunks ahead on a background thread (`reader.SpeechWorker`), so playback starts within a second or two
- export re-uses everything already heard
- changing voice or rate never serves stale audio

**Pauses are data, not guesses.** `Chapter.chunks` never crosses a paragraph, and `Chapter.breaks` says what follows each chunk (sentence, paragraph or chapter). `TTSEngine.render(text, brk)` trims the model's leading and trailing silence and appends `PauseProfile.after(brk)`. For a voice profile, those values are measured at build time from Whisper word timings inside kept clips (`pacing.measure`). The reader and the exporter both call `render`, so live and exported narration are identical.

**Exports don't need a WAV round-trip.** Audiobook merges use FFmpeg's concat demuxer with `inpoint`/`outpoint`, and narrated books concatenate the rendered (already paced) chunk WAVs. Chapter markers are written from computed times through an FFMETADATA file.

**Voice projects are plain folders with JSON.** They're easy to inspect, back up or repair by hand. Writes are atomic (`.tmp` then replace).

**Background work.** `ui/tasks.run_task(fn, …, on_done, on_error)` runs `fn` on Qt's thread pool. If `fn` takes a `progress` argument, its `(fraction, message)` updates feed the status bar. Only signals cross threads, and UI objects are only touched on the main thread.

## Extending

### Add an input format
1. Write `load_xyz(path) -> Book` in `core/loaders.py`.
2. Register its extension in the dispatch table in `open_book()` and in `AUDIO_EXTS`/`TEXT_EXTS` (`core/book.py`).
3. Add a test in `tests/test_core.py`.

### Add a voice engine
```python
class MyEngine(TTSEngine):
    id, label, description = "mine", "My Engine", "What it is."

    @classmethod
    def is_available(cls):
        try:
            import my_tts; return True, ""
        except ImportError:
            return False, "pip install my-tts"

    def voices(self):
        return [("v1", "Voice One")]

    def synth(self, text, out_wav):
        ...  # write a mono 16-bit WAV to out_wav
        return out_wav
```
Add it to `ENGINES` in `core/tts.py`, add a voice setting in `config.Settings` and a prefix in `PlayerPage.refresh_voices`. It then appears in the Voice menu, in export and in the Settings status list.

Keep the WAV format identical for every chunk an engine produces (sample rate and channels), because exports concatenate chunks directly.

## Testing

```bat
.venv\Scripts\python -m pytest -q
```
The suite builds its own fixtures with FFmpeg (an M4B with chapters, a folder of MP3s, an EPUB, a video with a sidecar SRT). A tone-generating fake engine stands in for TTS, so no voice models are needed. It covers the loaders, all export paths including cancellation, and the full voice pipeline from import to built profile.
