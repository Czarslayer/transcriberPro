"""Transcription engine: a single, warm FrWhisper pipeline that transcribes
audio in fixed windows so we can report real percentage progress.

The model is loaded once (lazily, on first use) and reused across files, so
only the first transcription pays the load cost.
"""
import os
import sys
from pathlib import Path

# Make the project root importable so we can reuse hf_env (SSL / HF download setup).
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import hf_env  # noqa: F401  (configures SSL / HF env on import — must precede transformers)

import numpy as np
from whisper.audio import SAMPLE_RATE, load_audio
from whisper.utils import get_writer

# Override with the TRANSCRIBER_MODEL env var to swap models without editing code
# (e.g. a smaller distilled French model, or openai/whisper-tiny for a quick test).
DEFAULT_MODEL = os.environ.get("TRANSCRIBER_MODEL", "aihpi/FrWhisper")
WINDOW_SECONDS = 30                      # whisper's native window; one inference per window
WINDOW_SAMPLES = WINDOW_SECONDS * SAMPLE_RATE


class TranscriptionEngine:
    def __init__(self, model: str = DEFAULT_MODEL):
        self.model = model
        self._asr = None
        self.device = None

    @property
    def is_loaded(self) -> bool:
        return self._asr is not None

    def load(self):
        """Load the ASR pipeline onto the Apple GPU (MPS) if available. Idempotent."""
        if self._asr is not None:
            return
        import torch
        from transformers import pipeline

        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        # dtype on Apple GPU (MPS) — empirically, only fp32 is correct here:
        #   float16  -> NaNs in attention -> EMPTY transcripts
        #   bfloat16 -> degenerate output ("! ! !")
        #   float32  -> CORRECT. Fast when plugged in; throttled on battery
        #               (the SoC caps to ~25W on battery vs 90W+ on AC).
        self._asr = pipeline(
            "automatic-speech-recognition",
            model=self.model,
            device=self.device,
            dtype=torch.float32,
        )

    def transcribe(self, audio_path, outdir, task="transcribe", progress_cb=None):
        """Transcribe audio_path, writing .txt and .srt into outdir.

        progress_cb(fraction_float_0_to_1) is called after each window.
        Returns a dict: {text, segments, language, duration, txt_path, srt_path}.
        """
        self.load()
        audio = load_audio(str(audio_path))                  # float32 mono @ 16 kHz (via ffmpeg)
        total_samples = len(audio)
        duration = total_samples / SAMPLE_RATE

        n_windows = max(1, int(np.ceil(total_samples / WINDOW_SAMPLES)))
        segments, texts = [], []

        for w in range(n_windows):
            start = w * WINDOW_SAMPLES
            chunk = audio[start:start + WINDOW_SAMPLES]
            offset = start / SAMPLE_RATE

            out = self._asr(
                {"raw": chunk, "sampling_rate": SAMPLE_RATE},
                return_timestamps=True,
                generate_kwargs={"task": task},
            )
            texts.append(out.get("text", "").strip())

            for ch in out.get("chunks", []):
                s, e = ch.get("timestamp") or (None, None)
                s = offset + (s if s is not None else 0.0)
                e = offset + (e if e is not None else (e or 0.0))
                segments.append({
                    "id": len(segments), "seek": 0,
                    "start": s, "end": max(e, s),
                    "text": ch.get("text", ""),
                })

            if progress_cb:
                progress_cb(min(1.0, (w + 1) / n_windows))

        result = {
            "text": " ".join(t for t in texts if t).strip(),
            "segments": segments,
            "language": "fr",
        }

        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        stem = Path(audio_path).stem
        for fmt in ("txt", "srt"):
            get_writer(fmt, str(outdir))(result, str(Path(audio_path).name))

        result.update(
            duration=duration,
            txt_path=str(outdir / f"{stem}.txt"),
            srt_path=str(outdir / f"{stem}.srt"),
        )
        return result
