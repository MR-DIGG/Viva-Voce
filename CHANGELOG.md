# Changelog

## 0.4.0 — 2026-12-03
- **Books read the way a narrator would say them.** Before speaking, each sentence is cleaned up (the book on screen is unchanged): Dr. → Doctor, Mr./Mrs., St. → Saint or Street, Ch. 3 / No. 5 / p. 12, Chapter XII → Chapter twelve, Henry VIII → Henry the Eighth, numbers, money, percentages, years ("nineteen eighty-four"), decades, dates, times, ordinals, units, ALL-CAPS headings, scene-break rows and footnote markers.
- **Smoother pacing.** Sentences no longer break at "Dr.", initials, "No. 5" or `"Hello!" he said`. Headings get a clear pause and a falling tone. Very long sentences are split at ; : or — before commas, with only a breath between the parts instead of a full sentence pause. Tiny fades at every join stop clicks.
- **How names are said** (Settings): a list of names and how to say them ("Hermione → Her-my-oh-nee"), with a *Hear it* button.
- **Expressive narrator (Chatterbox Turbo, MIT licence)**: a one-time 1.4 GB download on the Voices page. It reads with much more feeling than Kokoro, with six built-in narrators, and can also read in any voice made in the Voice Builder, without installing PyTorch. Runs on the CPU via ONNX Runtime (bundled, ~25 MB); the model is not bundled.

## 0.3.0 — 2026-12-02
- **Voices page: download natural voices.** A new page lists free, open-source neural voices that sound far more human than the Windows ones: Kokoro (28 US and UK voices in one download) and 15 Piper voices (US, British, Scottish, Irish). Download, try a sample, and use a voice with one click. They run offline on the CPU, no GPU or extra setup needed, and the exe now includes the engine (sherpa-onnx). Licences are shown for each voice.
- The *Voice* menu ends with *Get more natural voices…*.
- The old Kokoro-via-PyTorch setup option is gone; setup.bat now has two choices (Core, Everything).

## 0.2.1 — 2026-12-02
- **Kindle books**: opens AZW3 (and older AZW / MOBI) files and reads them aloud, with chapters and cover art. Only DRM-free files work. A copy-protected book, or one in Amazon's newer KFX format, shows a plain message explaining why it can't be opened.

## 0.2.0 — 2026-12-02
- **Renamed to Viva Voce.**
- **Ready-to-run `VivaVoce.exe`**: every change is built automatically on GitHub into a single exe with Qt, the icons and FFmpeg bundled, and the build starts the exe to check it works (`--smoke-test`).
- When run as the exe, user data lives in `data\` next to the exe, so updating the exe keeps settings and voice profiles.
- The Settings page shows the build number.

## 0.1.3 — 2026-11-02
- **Fixed: run.bat did nothing on machines with the voice tools installed.** Startup imported Chatterbox and Kokoro just to see whether they were installed. That loaded PyTorch after Qt, which can fail on Windows (WinError 1114). Availability is now checked without importing, and PyTorch loads before Qt.
- **No more silent failures**: console output, errors and native crashes go to `data\readby.log`, and a startup failure shows a message box. Under pythonw, libraries that print progress (e.g. model downloads) can no longer crash the app.

## 0.1.2 — 2026-11-02
Pauses and pacing.
- **The speaker's own pauses**: transcription now keeps word timings. Building a profile measures sentence, paragraph and comma pauses and speaking rate from kept clips only, and narration uses them between sentences and paragraphs.
- **Paragraph-aware narration**: chunks never cross a paragraph. The model's uneven leading and trailing silence is trimmed and the right pause appended. Live listening and exports now have identical rhythm; exports previously used a fixed 0.25 s / 1.5 s.
- **Continuous reference**: `reference.wav` is one uninterrupted stretch of the original recording with its real pauses, never bridging a rejected clip. Previously it was clips stitched with ~0.4 s joins.
- **Pace controls**: Expression and Pace control sliders plus a *Fast talker* preset in the profile tester, saved per profile and kept across rebuilds. Fast talkers (over 3.2 words/s) get pace control 0.3 automatically.

## 0.1.1 — 2026-11-02
Voice Builder tuned for long videos and RTX 50-series GPUs.
- **GPU setup fixed**: chatterbox-tts pins PyTorch 2.6, which can't run on RTX 50-series cards. Setup now installs PyTorch 2.8 for CUDA 12.8 first and Chatterbox without the pin (`tools/install_voice.py`), then runs a real GPU check.
- **Import only parts of long recordings**: the beginning and end (N minutes each), or custom ranges. Sidecar subtitles are trimmed and re-timed to each part.
- **Natural-sound mode**: no filtering, only a fixed level change. Normalization is now two-pass and linear, so the speaker's dynamics are preserved.
- **Better splitting at pauses**: the threshold adapts to the noise floor, cuts land in the middle of pauses, and long runs are split at their quietest point (before, a fixed −35 dB threshold failed on videos with room tone or music).
- **Transcription**: word timestamps (no mid-word cuts), long segments are split instead of silently dropped, and `turbo` is the default model. Falls back to CPU instead of failing, and finds CUDA DLLs on Windows.
- **Reference audio**: ~10 s, since Chatterbox ignores anything past 10 s. Pin clips with **Ref ★**. The reference is analysed once per profile rather than once per sentence.
- Fixed: *Play clip* could play the profile test audio instead of the source; adding a clip by hand could freeze the window on long sources.

## 0.1.0 — 2026-11-02
First release: Listen (playback, read-aloud, export) and Voice Builder (import, clean, split, transcribe, review, build profile). See docs/ROADMAP.md.
