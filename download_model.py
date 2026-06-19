#!/usr/bin/env python3
"""Robustly download a Hugging Face model into the local cache, surviving a
flaky / slow proxy. Uses a single connection (gentler on the proxy) and retries
through read-timeouts and DNS blips; partially-downloaded files resume.

Usage:
    python download_model.py                       # defaults to aihpi/FrWhisper
    python download_model.py bofenghuang/whisper-large-v3-french-distil-dec16
"""
import sys
import time

import hf_env  # noqa: F401  (configures SSL / HF env on import)
from huggingface_hub import snapshot_download

REPO = sys.argv[1] if len(sys.argv) > 1 else "aihpi/FrWhisper"
MAX_ATTEMPTS = 500


def main() -> int:
    print(f"Downloading '{REPO}' (single connection, resumable). Ctrl-C to stop; rerun to resume.")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            path = snapshot_download(
                REPO,
                max_workers=1,          # one connection — the proxy chokes on parallel streams
                etag_timeout=60,
            )
            print(f"\n✅ Done. Cached at:\n{path}")
            return 0
        except KeyboardInterrupt:
            print("\nInterrupted. Rerun the same command to resume.")
            return 130
        except Exception as e:
            wait = min(5 + attempt, 30)
            print(f"\n[attempt {attempt}] download dropped: {type(e).__name__}: {e}"
                  f"\n  → resuming in {wait}s...")
            time.sleep(wait)
    print("Gave up after too many attempts.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
