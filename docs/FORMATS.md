# Supported formats

## Books you can open

### Audio (played directly)
| Format | Chapters | Cover | Notes |
|---|---|---|---|
| **M4B / M4A** | ✓ embedded | ✓ | The standard audiobook container |
| **MP3** | ✓ ID3 CHAP | ✓ | Single file or one file per chapter |
| **AAC, OGG/OGA, Opus, FLAC, WAV, WMA** | ✓ if present | ✓ if present | |
| **Folder of audio files** | one per file | `cover.jpg`/`folder.jpg`, or embedded art | Sorted naturally: "2" before "10" |

Not supported: **Audible AAX/AAXC** and other DRM-protected files.

### Text (read aloud)
| Format | Chapters come from | Notes |
|---|---|---|
| **EPUB** | The table of contents / spine | Best results. Cover art included. |
| **Kindle AZW3 / AZW / MOBI** | The book's table of contents | DRM-free files only. Copy-protected books and the newer KFX format show a message instead. Cover art included. |
| **PDF** | Bookmarks, then headings, then 10-page sections | Text-based PDFs only. OCR scanned ones first. |
| **DOCX** | Heading / Title styles | |
| **HTML / XHTML** | h1–h3 headings and "Chapter …" lines | |
| **TXT / Markdown** | "Chapter 1", "Part II", "Prologue", `# Heading` lines | Encodings tried in order: UTF-8, Windows-1252, Latin-1 |

Text is tidied before reading: hyphenated line breaks are joined, soft hyphens removed and hard-wrapped lines rejoined. It's then split into sentence groups of up to about 280 characters, which keeps narration responsive and neural voices stable.

## Recordings you can export

| Format | Modes | Chapters | Cover |
|---|---|---|---|
| **M4B** (AAC) | single file | ✓ | ✓ |
| **MP3** | single file or per chapter | ✓ single file | ✓ |
| **M4A** (AAC) | per chapter | — | ✓ |
| **WAV** (16-bit PCM) | per chapter | — | — |

Narrated exports put 0.25 s of silence between sentences and 1.5 s between chapters.

## Voice Builder inputs

| Kind | Formats |
|---|---|
| Video | MP4, MKV, MOV, AVI, WEBM, WMV, M4V, FLV |
| Audio | Everything in the audio table above |
| Text | SRT, VTT (timed), TXT, MD (untimed transcript) |

Extracted voice audio is stored as mono 16-bit WAV at the sample rate set in Settings (24 kHz by default).
