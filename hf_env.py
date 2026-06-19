"""Import this FIRST (before transformers / huggingface_hub / whisper) to make
HTTPS + Hugging Face downloads work on this machine and network.

- Points every HTTPS client at our local CA bundle (macOS keychain + certifi),
  so model downloads work behind the network's TLS-inspecting proxy.
- Disables the hf-xet transfer backend, which stalls behind that proxy.
- Raises the per-chunk read timeout so a slow proxy doesn't trip 10s timeouts.
"""
import os
from pathlib import Path

_CA_BUNDLE = Path(__file__).resolve().parent / "certs" / "cacert.pem"
if _CA_BUNDLE.exists():
    for _var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        os.environ.setdefault(_var, str(_CA_BUNDLE))

# Force the classic HTTPS download path (the xet endpoint stalls behind the proxy).
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")

# Default read timeout is 10s; a slow proxy needs much more before giving up.
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
