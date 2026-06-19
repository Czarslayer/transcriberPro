# certs/ (optional)

If you're behind a corporate / campus network that does **TLS inspection**
(a proxy that re-signs HTTPS with its own certificate), Hugging Face model
downloads can fail with SSL errors.

To fix it, drop a CA bundle here as `cacert.pem`:

```bash
# macOS: export the system keychain roots + certifi into one bundle
python -c "import certifi, ssl; print(certifi.where())"   # locate certifi bundle
# then append your proxy's root CA to a copy named cacert.pem in this folder
```

`hf_env.py` automatically points all HTTPS clients at `certs/cacert.pem` **if it
exists**. If it's absent (the normal case on a home network), the app uses the
default system certificates — no action needed.

`*.pem` files here are gitignored so your network's bundle never gets committed.
