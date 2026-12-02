# Viva Voce — User Guide

Viva Voce has three pages in the left sidebar: **Listen** (Ctrl+1), **Voice Builder** (Ctrl+2) and **Settings** (Ctrl+,). Long jobs such as imports, transcription and exports run in the background. Their progress appears at the bottom right of the window, so you can keep working while they run.

---

## 1. Listen

### Opening a book
- Click **Open ▾**, then *Open file…*, *Open folder of audio files…* or *Recent*.
- Or drag a file or folder anywhere onto the Listen page.
- You can also drop a book onto `run.bat`'s shortcut, or use *Open with → Viva Voce* if you've set that up.

Viva Voce reopens the last book on start and remembers your chapter and position in every book.

| Book type | What you see |
|---|---|
| **Audiobook** (M4B, MP3, …) | Cover art, chapter list and time remaining. Chapters come from the file's embedded markers. In a folder of tracks, each file becomes a chapter, in natural order (Track 2 before Track 10). |
| **Ebook** (EPUB, AZW3, PDF, TXT, …) | The chapter text in a reading view. The sentence being spoken is highlighted, and the view follows along. |

### Controls

| Control | Action |
|---|---|
| ▶ / ❚❚ or **Space** | Play / pause |
| ⏮ / ⏭ | Previous / next chapter. Within the first 5 s of an audiobook chapter, ⏮ restarts the chapter instead. |
| ↺30 / ↻30 or **← / →** | Skip back / forward 30 s. In ebooks this moves by a few sentences. |
| Position slider | Scrub within the current chapter |
| Speed | 0.75× – 2× |
| Volume | Output volume |
| Click a chapter | Jump to it |
| Click a sentence (ebooks) | Start reading from that sentence |

### Voices (for ebooks)
The **Voice** menu lists every voice that's installed:

- **System**: voices that come with Windows (e.g. Microsoft David, Zira). They're instant and offline. You can add more under *Windows Settings → Time & language → Speech*.
- **Natural**: open-source neural voices that sound far more human. Get them on the **Voices** page (see below). Once downloaded they work offline.
- **My voice**: profiles you built in Voice Builder. These need setup option 2.

Narration is generated a few sentences ahead of where you are, and every generated sentence is cached. Pauses between sentences and paragraphs are the voice profile's measured pauses (or natural defaults for System and Natural voices), and they're the same live and in exports. Going back, or exporting something you've already listened to, is therefore instant. You can clear the cache in Settings.

### The Voices page (natural voices)
**Voices** in the sidebar lists free, open-source voices you can download:

- **Kokoro**: one download (about 350 MB) gives 28 US and UK voices. These sound the most natural. ★★★ marks the best ones (Heart, Bella, Emma).
- **Piper**: one voice per download (70–115 MB). Slightly more robotic but very fast, even on old PCs.

Press **Download**, then **Try** to hear a sample and **Use** to read with it. Downloads can be stopped and carry on where they left off. Filter by accent (American, British, Scottish and Irish) or by voice. Voices are stored in `data\voices`. The last item of the *Voice* menu, *Get more natural voices…*, opens this page too.

Every voice is free to use for listening. A few (marked *personal use only*) were trained on recordings whose licence forbids commercial use, so don't sell or publish audiobooks made with them.

### Exporting a recording
Click **Export**, then choose:

| Option | Result |
|---|---|
| **M4B — one file with chapters** | The standard audiobook format. Works in Apple Books, BookPlayer, Smart AudioBook Player, Plex/Audiobookshelf. Includes chapter markers and cover art. |
| **MP3 — one file with chapters** | Plays anywhere. Chapters are stored as ID3 CHAP tags. |
| **MP3 / M4A / WAV — one file per chapter** | Numbered files (`001 - Opening.mp3`, …) |

Under *Chapters* you can pick the whole book, the current chapter or a range. Bitrate: 64k is plenty for speech, and 96–128k is worth it for music-heavy productions. **Cancel** stops the export cleanly.

For audiobooks, export converts, merges or splits the audio, e.g. turning a folder of MP3s into one M4B, or an M4B into per-chapter MP3s. For ebooks, export narrates the book with the selected voice.

---

## 2. Voice Builder

The steps across the top tick themselves off as you go:
**1 Gather sources → 2 Clean & split → 3 Review clips → 4 Build profile**

### Step 1: Create a project and gather sources
1. Click **New project** and name the voice (e.g. "Grandpa Walt").
2. Click **Import** or drop files onto the page:
   - **Video**: MP4, MKV, MOV, AVI, WEBM, … (only the audio is used)
   - **Audio**: MP3, WAV, M4A, FLAC, OGG, …
   - **Text**: `.srt` / `.vtt` subtitles (timings and words) or `.txt` transcripts
3. An import dialog asks two things:
   - **Sound**: *Clean up* (remove rumble and steady noise) or *Keep the natural sound* (no filtering, one fixed level adjustment). Choose natural when every recording is from the same place and you want the voice to carry that sound.
   - **Which parts** (only for recordings over 8 minutes): *the beginning and the end* (set the minutes per end; e.g. 2.5 min each gives 5 minutes from a 30-minute video), *custom time ranges* like `0:30-3:00, 26:15-29:40, 12:00-end`, or *the whole recording*. Each part becomes its own source, named with its time range.
4. A subtitle or transcript with the **same file name** as a video (e.g. `interview.mp4` and `interview.srt`) is attached to it automatically. A text file imported on its own attaches to the matching or most recent recording.

Your original files are never changed. Viva Voce keeps its own cleaned copy of the audio inside the project.

### Step 2: Clean and split
**Cleaning…** changes the sound settings after import:

| Option | Use it when… |
|---|---|
| Remove low rumble | Almost always (handling noise, traffic, AC hum) |
| Reduce steady noise | Hiss, fans or room tone are audible. Turn it off for already-clean studio audio. |
| Set a consistent level | Almost always. It's one fixed gain per source, so it evens out quiet and loud recordings without squashing the speaker's dynamics. |
| Trim silence | The recording has long dead air at the start or end |

*Keep the recording's natural sound* turns off everything except the level. *Re-clean selected source* re-extracts a source you've already imported with the new settings.

Then split the selected source into clips:

| Button | How it cuts | Best for |
|---|---|---|
| **Split at pauses** | At the speaker's pauses, giving 2–12 s clips. The pause threshold adapts to the recording's own noise floor, so room tone or a music bed doesn't break it. | Quick, no extras needed |
| **Use subtitles** | On the subtitle timings, with their text | Videos that have .srt/.vtt files |
| **Transcribe** | Whisper speech recognition with word-level timing. Clips end at sentence ends or real pauses, never mid-word, and come with their text. | **Recommended** when there are no good subtitles. Needs setup option 2. Fast on an NVIDIA GPU. |

### Step 3: Review clips
- Click a clip on the waveform or in the table to select it. **Play clip** (or double-click the row) to hear it.
- Click empty waveform space to play from that point. **Drag** across the waveform to add a clip by hand.
- Untick **Keep** on clips with other voices, laughter, music, clipping or noise.
- Tick **Ref ★** on the clips you want as the profile's reference audio, about 8–10 s in total. The panel on the right shows how much you've pinned. If you pin nothing, Viva Voce picks the best clips.
- Double-click **Transcript** to fix or add text. Accurate text matters if you later fine-tune a model.
- **Quality** (●●●●○) is an automatic estimate based on loudness, length (ideal ~8 s), how much of the clip is speech, and clipping. **Keep best…** keeps only clips above a score you choose.

> Quality beats quantity. 20–60 seconds of clean, varied, single-speaker speech will clone better than 10 minutes of noisy audio.

### Step 4: Build the profile
1. Tick **I have the right to use this voice**.
2. Name the profile and click **Build voice profile**.

The guidance under the counter tells you whether you have enough material. Building creates:
- a **reference clip**: ~10 s of continuous original audio (your ★ clips with the audio between them, or the best uninterrupted stretch) that the cloning engine imitates
- the speaker's **pauses and pace**, measured from transcribed word timings in your kept clips, used between sentences and paragraphs when narrating
- a **dataset** of every kept clip with a `metadata.csv`, ready for fine-tuning a dedicated model later

**Test a profile**: pick one to see its measured pauses and pace, and where its reference came from. Type a line and click **Speak**. Adjust **Expression** and **Pace control** (or click **Fast talker**) until it sounds right; the settings are saved to the profile right away. If voice cloning isn't installed yet, it plays the reference audio instead so you can check what was captured.

Your new profile appears in the Listen page's **Voice** menu as *My voice · Name*.

---

## 3. Settings

| Setting | Notes |
|---|---|
| Speaking rate | Narration speed in words per minute (System and Natural voices). Also used for time estimates. |
| Default export format / folder | Pre-filled in the Export dialog |
| Compute device | Automatic picks your NVIDIA GPU when there is one. Choose CPU to free up the GPU. |
| Transcription model | `turbo` (Whisper large-v3-turbo) is the default and the right choice on an NVIDIA GPU. On CPU-only machines use `small` or `base`. |
| Voice sample rate | 24 kHz suits Chatterbox. Change it only if a future engine needs something else. |
| FFmpeg | Leave blank to auto-detect |
| Tools & engines | A live status of every optional component and how to install it |
| Storage | Clear the speech cache, or open the data folder |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "FFmpeg not found" | `winget install Gyan.FFmpeg`, then restart Viva Voce. Or point Settings → FFmpeg at `ffmpeg.exe`. |
| No sound | Check the volume slider and the Windows output device. Qt plays through the default device. |
| An ebook opens with odd chapters | Plain-text and PDF files have no real chapter structure, so Viva Voce guesses from headings ("Chapter 3", "# Part Two", …). EPUB gives the best results. |
| A Kindle book says it's copy-protected | Books bought in the Kindle store are usually locked (DRM), and Viva Voce doesn't unlock them. DRM-free AZW3 / MOBI files open normally. |
| A PDF is silent or garbled | Scanned PDFs are images with no text in them. Run OCR on the PDF first (e.g. with OCRmyPDF). |
| Audible `.aax` / `.aaxc` won't open | These files are DRM-protected and aren't supported. |
| Voice cloning is slow | It's very slow on CPU. Use an NVIDIA GPU and set Compute device to Automatic or CUDA. The first use also downloads and loads the model, which takes time. |
| "Voice error" while reading | The selected engine failed. Check Settings → Tools & engines, or pick a System voice. |
| `run.bat` does nothing, or the app closes | Look at `data\readby.log`; every start and every error is recorded there. Or run `run-debug.bat`, which keeps a console window open so you can read the error. |
| Settings got into a bad state | Close Viva Voce and delete `data/settings.json`. Your books, projects and profiles aren't affected. |
