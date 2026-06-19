"""Transcriber Pro — local web app for queued, GPU-accelerated French
transcription (FrWhisper) with real progress tracking.

Run:
    cd webapp
    ../.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
"""
import re
import sys
import unicodedata
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

# Local imports (this dir is on sys.path when run from webapp/).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from store import UPLOAD_DIR, store  # noqa: E402

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
ALLOWED_EXT = {".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".mp4", ".mov", ".webm"}

app = FastAPI(title="Transcriber Pro")


def safe_name(name: str) -> str:
    name = unicodedata.normalize("NFKD", name)
    name = "".join(c for c in name if not unicodedata.combining(c))
    name = re.sub(r"[^\w.\- ]+", "_", name).strip()
    return name or "audio"


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/api/upload")
async def upload(files: list[UploadFile]):
    created = []
    errors = []
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in ALLOWED_EXT:
            errors.append({"filename": f.filename, "error": f"unsupported type '{ext}'"})
            continue
        clean = safe_name(Path(f.filename).name)
        job_stub = f"{len(created)}"
        dest = UPLOAD_DIR / f"{job_stub}_{clean}"
        i = 1
        while dest.exists():
            dest = UPLOAD_DIR / f"{job_stub}_{i}_{clean}"
            i += 1
        with open(dest, "wb") as out:
            while chunk := await f.read(1 << 20):
                out.write(chunk)
        job = store.add(filename=clean, audio_path=str(dest))
        created.append(job.public())
    return JSONResponse({"created": created, "errors": errors,
                         "model_loaded": store.model_loaded})


@app.get("/api/jobs")
def jobs():
    return {"jobs": store.list(), "model_loaded": store.model_loaded}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    if not store.delete(job_id):
        raise HTTPException(404, "job not found")
    return {"ok": True}


@app.get("/api/jobs/{job_id}/transcript")
def transcript(job_id: str):
    job = store.get(job_id)
    if not job or not job.txt_path or not Path(job.txt_path).exists():
        raise HTTPException(404, "transcript not ready")
    return PlainTextResponse(Path(job.txt_path).read_text(encoding="utf-8"))


@app.get("/api/jobs/{job_id}/download")
def download(job_id: str, fmt: str = "txt"):
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    path = job.txt_path if fmt == "txt" else job.srt_path if fmt == "srt" else None
    if not path or not Path(path).exists():
        raise HTTPException(404, f"{fmt} not available")
    stem = Path(job.filename).stem
    return FileResponse(path, filename=f"{stem}.{fmt}", media_type="application/octet-stream")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
