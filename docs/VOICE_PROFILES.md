# Voice profiles

A voice profile is a folder that captures one person's voice so it can narrate books.

```
data/voice_profiles/grandpa-walt/
├── profile.json          name, build date, clip stats, consent, measured pauses + pace,
│                         expression / pace-control settings, where the reference came from
├── reference.wav         ~10 s of continuous speech: the "prompt" the cloning engine imitates
└── dataset/
    ├── wavs/*.wav        every clip you kept
    └── metadata.csv      LJSpeech format:  file_id|transcript|transcript
```

A profile is self-contained, so you can delete the project it came from, or copy the folder to another computer.

## How it's used

**Today: zero-shot cloning with Chatterbox.** Chatterbox (Resemble AI, MIT licence) reads `reference.wav` and speaks any text in that voice, with no training step. It's what the *My voice* entries in the Listen page use.

**Later: fine-tuning.** The `dataset/` folder is in the standard LJSpeech layout used by XTTS, Piper, StyleTTS2 and most TTS training recipes. A fine-tuned model is more consistent over a whole book than zero-shot cloning. See the [Roadmap](ROADMAP.md).

## Installing the voice tools

Run `setup.bat` and choose **3**. It runs `tools/install_voice.py`, which installs:

| Step | What | Why |
|---|---|---|
| 1 | **PyTorch 2.8 for CUDA 12.8** (CPU build if no NVIDIA card) | The RTX 50-series (Blackwell, `sm_120`) needs PyTorch ≥ 2.7 built for CUDA ≥ 12.8. |
| 2 | **chatterbox-tts** without its own dependencies, then its dependencies except torch | Chatterbox pins `torch==2.6.0`, which has no kernels for 50-series cards. Installed normally, it would replace the GPU build. |
| 3 | **faster-whisper** | Transcription. It finds the CUDA DLLs that ship inside PyTorch, so there's nothing extra to install. |

At the end it does a real GPU test and prints, for example, `GPU acceleration: yes - NVIDIA GeForce RTX 5070 Ti (sm_120, 16 GB)`. You can re-run that check any time:

```bat
.venv\Scripts\python tools\install_voice.py check
```

If Viva Voce ever says *"PyTorch … can't run on <your GPU>"*, re-run setup option 2.

**On an RTX 5070 Ti (16 GB):**
- Whisper `turbo` (large-v3-turbo, the default) should transcribe 5 minutes of audio in well under a minute.
- Chatterbox should generate speech fast enough for live reading to stay ahead of playback, since Viva Voce prepares a few sentences in advance.
- Both fit in VRAM at the same time.
- The first use of each downloads its model (Whisper about 1.6 GB, Chatterbox a few GB).

Every sentence Chatterbox generates carries Resemble AI's inaudible **Perth watermark**, which marks it as synthetic.

## Getting a good voice

**Source material**
- One speaker only. Remove clips where someone else talks over them.
- Clean audio: close mic, little echo, no music bed. A phone voice memo in a quiet room beats a noisy video.
- Variety: different sentences, questions, a range of emotion. This gives a natural, expressive result.
- Natural pace. Shouting, whispering and laughing make poor reference clips.

**How much**
| Kept speech | What you get |
|---|---|
| < 10 s | Not enough. The cloned voice will be unstable. |
| 10–60 s | Good zero-shot cloning |
| 1–10 min | Best zero-shot results. Lets the reference pick only top clips. |
| 10+ min | Enough to fine-tune a dedicated model later |

**Cleaning, or keeping the natural sound.** The clone copies the *whole* sound of the reference: the voice, plus the room, the mic and any noise floor. Pick one of the two modes in the import dialog:
- **Keep the natural sound.** Use this when every recording comes from the same environment and you want the voice to sound like it does there. Viva Voce applies no filters, only one fixed volume change so the level is predictable (two-pass loudness measurement, so the speaker's dynamics are untouched).
- **Clean up.** Use this when the sources are mixed or noisy. It removes rumble below 80 Hz and steady hiss or hum. Keep it gentle: heavy noise reduction leaves "underwater" artifacts that the clone will copy too.

Either way, still un-keep clips that contain other voices, music stings, laughter or one-off noises. Those aren't part of the "environment"; they're events, and the model may try to reproduce them.

**The reference clip.** Chatterbox only listens to the **first 10 seconds** of `reference.wav` for the voice's timbre, and the first 6 seconds for speaking style, including how the person pauses. Viva Voce therefore takes the reference as **one continuous stretch of the original recording** (6–12 s), with the speaker's real pauses intact. It never stitches clips with artificial joins, and never bridges across a clip you rejected (another speaker, a noise). To choose it yourself, tick **Ref ★** on neighbouring clips totalling 8–10 s: Viva Voce takes them together with the audio between them. Pick a stretch with the tone you want for narration: calm and clear, not shouted or laughing. Everything else you keep still goes into the dataset. The profile tester shows which time range was used.

## Pauses and pacing

A cloned voice decides the pauses *inside* each piece of text it's given. Viva Voce decides the pauses *between* pieces, and makes them the speaker's own:

1. **Measured from the recording.** Transcription times every word. When you build a profile, Viva Voce looks at the gaps after sentence-ending words in your kept clips and stores this speaker's typical **sentence pause**, a longer **paragraph pause** (the long end of their sentence gaps, i.e. how they pause between thoughts), their **comma pause** and their **speaking rate** (words per second while talking). Rejected clips, such as an interviewer, don't count. Without transcription, sensible defaults are used.
2. **Applied to every narrated chunk.** Text is split so a chunk never crosses a paragraph. Each generated chunk has the model's own uneven leading and trailing silence trimmed (keeping a 40 ms lead-in and an 80 ms breath tail), then gets the speaker's pause for what follows: sentence, paragraph or chapter. Live listening and exports use the same audio, so they have the same rhythm.
3. **Speed** comes from the reference itself. The tester has two controls, saved per profile and used for all narration in that voice:
   - **Expression** (Chatterbox `exaggeration`, default 0.5): higher is more dramatic and slightly faster.
   - **Pace control** (Chatterbox `cfg_weight`, default 0.5): lower gives slower, more deliberate delivery. **Fast talker** sets it to 0.3, which is Chatterbox's own advice for fast-speaking references. Viva Voce applies it automatically when the measured rate is over ~3.2 words/s (about 190 wpm).

   Changing them never needs a rebuild, and they survive rebuilding the profile.

## Consent and responsible use

A profile can only be built after you confirm that **the voice is yours or that you have the speaker's permission**. That confirmation is stored in `profile.json`. Cloning someone's voice without consent may be illegal where you live, and it's never OK to use a clone to deceive. Good uses include narrating books in your own voice, preserving a family member's voice with their blessing, and accessibility.
