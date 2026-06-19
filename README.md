# Transcriber Pro

Transcribe audio files (`.m4a`, `.mp3`, `.wav`, …) using [OpenAI Whisper](https://github.com/openai/whisper)
and French fine-tunes — from a local, UM6P-branded web app or the command line.
Runs entirely on your machine (Apple GPU via MPS when available).

![liquid-glass UI](webapp/static/peakpx.jpg)

## Features

- Drag-and-drop (or browse) one or more audio files; each becomes a queued job.
- Files are processed **one at a time** with the model kept **warm** between files.
- Live per-file progress bar, status badges, and elapsed time.
- View the transcript in-app, or download `.txt` / `.srt`.
- Liquid-glass UI (real edge refraction via SVG displacement filters; Chromium-only
  for the full effect, graceful blur fallback elsewhere).
- Uses [`aihpi/FrWhisper`](https://huggingface.co/aihpi/FrWhisper) (a whisper-large-v3
  French conversational fine-tune) by default.

## Getting started

Requirements: **Python 3.10+**, **ffmpeg** (to decode `.m4a`/`.mp4`), and **PyTorch**.

```bash
# 1. Clone
git clone <your-repo-url> transcriber-pro && cd transcriber-pro

# 2. System dependency
brew install ffmpeg            # macOS (Linux: apt install ffmpeg)

# 3. Python environment
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# If torch isn't already provided by your system Python:
#   pip install torch

# 4. Run
./run_webapp.sh                # serves http://127.0.0.1:8000 and opens it
# or choose a port:  PORT=9000 ./run_webapp.sh
```

> The first transcription downloads the model into `~/.cache/huggingface` (one-time).
> Pre-download it so the first job isn't slowed by the download:
> ```bash
> python download_model.py
> ```

### Swap the model

Pick any transformers-format Whisper fine-tune without editing code:

```bash
TRANSCRIBER_MODEL=bofenghuang/whisper-large-v3-french-distil-dec16 ./run_webapp.sh
```

## Project layout

```
.
├── run_webapp.sh          # launcher (uses .venv if present, else system python3)
├── requirements.txt
├── hf_env.py              # SSL / Hugging Face download setup (imported first)
├── transcribe.py          # standalone CLI transcriber
├── download_model.py      # pre-download the model
├── certs/                 # optional CA bundle for TLS-inspecting networks (see certs/README.md)
└── webapp/
    ├── app.py             # FastAPI server (routes + static)
    ├── engine.py          # warm, chunked transcription with real progress
    ├── store.py           # in-memory job queue + background worker thread
    ├── static/            # UI (index.html, styles.css, glass.js, app.js, assets)
    └── data/              # uploads + transcripts (created at runtime; gitignored)
```

## Command-line usage

```bash
# Transcribe with the French fine-tune on the GPU -> writes .txt and .srt
python transcribe.py "/path/to/audio.m4a" --backend hf --formats txt srt

# Default 'turbo' model, force a language, multiple formats
python transcribe.py "/path/to/audio.m4a" --model small --language fr --formats txt srt vtt

# Translate any language to English
python transcribe.py "/path/to/audio.m4a" --task translate
```

| Backend | Runs on              | Speed     | Select with     |
|---------|----------------------|-----------|-----------------|
| `mlx`   | Apple Silicon GPU    | fastest   | `--backend mlx` |
| `hf`    | Apple Silicon GPU    | fast      | `--backend hf`  |
| `cpu`   | CPU (openai-whisper) | slower    | `--backend cpu` |

## Notes on the Apple GPU (MPS)

Hard-won settings, baked into `engine.py`:

- **Use `float32` on MPS.** With this model, `float16` produces *empty* transcripts
  (NaNs in attention) and `bfloat16` produces *garbage* (`! ! !`). Only `float32`
  is correct on MPS.
- **Plug in the charger for speed.** On battery, macOS caps the SoC to ~25 W and
  transcription crawls; on AC (90 W+) it runs many times faster.

## License

Internal / educational use. Model weights are subject to their own licenses on
Hugging Face.
