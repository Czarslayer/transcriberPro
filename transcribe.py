#!/usr/bin/env python3
"""Transcribe an audio file (e.g. .m4a) with Whisper.

Two backends:
  - mlx  : Apple MLX, runs on the Apple Silicon GPU (fast on M-series Macs). Default.
  - cpu  : reference openai-whisper, runs on CPU. Fallback / for non-Apple machines.

Usage:
    python transcribe.py path/to/audio.m4a
    python transcribe.py path/to/audio.m4a --model small --language fr
    python transcribe.py path/to/audio.m4a --backend cpu --formats txt srt vtt
    python transcribe.py path/to/audio.m4a --prompt "Réunion à l'UM6P avec Mourad."

Outputs are written next to the audio file (or --outdir) using the same base name.
"""
import argparse
import sys
from pathlib import Path

import hf_env  # noqa: F401  (configures SSL / HF download env on import — must be first)
from whisper.utils import get_writer

DEFAULT_MODEL = "turbo"
ALL_FORMATS = ["txt", "srt", "vtt", "tsv", "json"]

# Default HF (transformers) model for the `hf` backend: a French-conversational
# fine-tune of whisper-large-v3 that handles disfluencies ("euh", "bah", repeats).
HF_DEFAULT_MODEL = "aihpi/FrWhisper"

# Friendly model name -> Hugging Face repo of the MLX-converted weights.
MLX_REPOS = {
    "tiny": "mlx-community/whisper-tiny",
    "base": "mlx-community/whisper-base",
    "small": "mlx-community/whisper-small",
    "medium": "mlx-community/whisper-medium",
    "large": "mlx-community/whisper-large-v3",
    "large-v3": "mlx-community/whisper-large-v3",
    "turbo": "mlx-community/whisper-large-v3-turbo",
}


def transcribe_mlx(audio_path, model, language, task, prompt):
    import mlx_whisper

    repo = model if "/" in model else MLX_REPOS.get(model, MLX_REPOS[DEFAULT_MODEL])
    print(f"[mlx/GPU] model: {repo} (downloads on first use)")
    return mlx_whisper.transcribe(
        str(audio_path),
        path_or_hf_repo=repo,
        language=language,
        task=task,
        initial_prompt=prompt,
        word_timestamps=True,
        verbose=False,
    )


def transcribe_hf(audio_path, model, language, task, prompt):
    """Run a transformers-format Whisper fine-tune on the Apple GPU (MPS)."""
    import torch
    from transformers import pipeline

    repo = model if (model and model != DEFAULT_MODEL) else HF_DEFAULT_MODEL
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    print(f"[hf/{device.upper()}] model: {repo} (downloads on first use)")

    asr = pipeline(
        "automatic-speech-recognition",
        model=repo,
        device=device,
        torch_dtype=torch.float16 if device == "mps" else torch.float32,
        chunk_length_s=30,          # enables long-audio chunking
    )
    gen_kwargs = {"task": task}
    if language:
        gen_kwargs["language"] = language
    out = asr(
        str(audio_path),
        return_timestamps=True,     # gives per-chunk timestamps for srt/vtt
        generate_kwargs=gen_kwargs,
    )

    # Convert transformers output -> whisper-style result dict for get_writer().
    segments = []
    for i, ch in enumerate(out.get("chunks", [])):
        start, end = (ch.get("timestamp") or (None, None))
        segments.append({
            "id": i,
            "seek": 0,
            "start": start if start is not None else 0.0,
            "end": end if end is not None else (start or 0.0),
            "text": ch.get("text", ""),
        })
    return {"text": out.get("text", ""), "segments": segments, "language": language or "fr"}


def transcribe_cpu(audio_path, model, language, task, prompt):
    import whisper

    print(f"[cpu] model: {model} (downloads on first use)")
    m = whisper.load_model(model)
    return m.transcribe(
        str(audio_path),
        language=language,
        task=task,
        initial_prompt=prompt,
        word_timestamps=True,
        verbose=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcribe audio with Whisper.")
    parser.add_argument("audio", help="Path to the audio file (.m4a, .mp3, .wav, ...)")
    parser.add_argument("--backend", default="auto", choices=["auto", "mlx", "hf", "cpu"],
                        help="auto (mlx if available, else cpu), mlx (Apple GPU, fastest), "
                             "hf (transformers fine-tune on Apple GPU, e.g. FrWhisper), or cpu.")
    parser.add_argument("--model", default=DEFAULT_MODEL,
                        help=f"Model size (default: {DEFAULT_MODEL}). "
                             "Options: tiny, base, small, medium, large, large-v3, turbo. "
                             "Or a full HF repo for --backend mlx.")
    parser.add_argument("--language", default=None,
                        help="Language code (e.g. en, fr, ar). Auto-detected if omitted.")
    parser.add_argument("--task", default="transcribe", choices=["transcribe", "translate"],
                        help="transcribe (same language) or translate (to English).")
    parser.add_argument("--prompt", default=None,
                        help="Initial prompt to prime spelling of names/jargon (improves accuracy).")
    parser.add_argument("--formats", nargs="+", default=["txt", "srt"], choices=ALL_FORMATS,
                        help="Output formats (default: txt srt).")
    parser.add_argument("--outdir", default=None,
                        help="Directory for output files (default: alongside the audio).")
    args = parser.parse_args()

    audio_path = Path(args.audio).expanduser()
    if not audio_path.exists():
        print(f"Error: audio file not found: {audio_path}", file=sys.stderr)
        return 1

    outdir = Path(args.outdir).expanduser() if args.outdir else audio_path.parent
    outdir.mkdir(parents=True, exist_ok=True)

    backend = args.backend
    if backend == "auto":
        try:
            import mlx_whisper  # noqa: F401
            backend = "mlx"
        except ImportError:
            backend = "cpu"

    print(f"Transcribing: {audio_path.name}  (backend: {backend})")
    runner = {"mlx": transcribe_mlx, "hf": transcribe_hf, "cpu": transcribe_cpu}[backend]
    result = runner(audio_path, args.model, args.language, args.task, args.prompt)

    print(f"Detected language: {result.get('language', 'unknown')}")

    for fmt in args.formats:
        writer = get_writer(fmt, str(outdir))
        writer(result, str(audio_path))
        print(f"Wrote: {outdir / f'{audio_path.stem}.{fmt}'}")

    print("\n--- Transcript preview ---")
    text = result.get("text", "").strip()
    print(text[:1000] + ("..." if len(text) > 1000 else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
