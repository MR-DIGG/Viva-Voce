# Roadmap

## v0.1 (this release)
- [x] Audiobook playback: M4B/MP3/M4A/FLAC/OGG/WAV/folders, chapters, covers, resume, speed
- [x] Read-aloud for EPUB/PDF/DOCX/HTML/TXT with live sentence highlighting and click-to-read
- [x] System (SAPI), Natural (Kokoro) and cloned (Chatterbox) voice engines behind one interface
- [x] Voices page: download Kokoro and Piper voices on demand (sherpa-onnx, CPU, bundled in the exe)
- [x] Export to M4B/MP3 with chapters and cover, or per-chapter MP3/M4A/WAV; convert, merge and split audiobooks
- [x] Voice Builder: import video/audio/subtitles/transcripts, cleaning, split by pauses / subtitles / Whisper, clip scoring and review, profile + LJSpeech dataset
- [x] Test suite for core logic

## Next
- [ ] **Library view**: a grid of covers for a watched books folder, with progress bars
- [ ] **Narration tuning in the UI**: per-profile expression and pace sliders (Chatterbox `exaggeration` / `cfg_weight`)
- [ ] **Pronunciation dictionary**: per-book word → spoken-form overrides (names, made-up words)
- [ ] **Sleep timer** and bookmarks with notes
- [ ] **Speaker isolation**: separate voice from music/background (Demucs) before cleaning
- [ ] **Speaker filtering**: automatically drop clips that don't match the main speaker (speaker embeddings)
- [ ] **Fine-tuning**: train a dedicated model (e.g. XTTS or Piper) from a profile's dataset, for steadier long-form narration
- [ ] **Multi-voice books**: assign different voices to dialogue and narration
- [ ] **Portable build**: single-folder distribution with PyInstaller, plus a Storm shell pin
