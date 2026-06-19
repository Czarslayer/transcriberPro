"""In-memory job store + a single background worker thread that processes the
upload queue one file at a time, keeping the transcription model warm.
"""
import threading
import time
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from queue import Queue

from engine import TranscriptionEngine

DATA_DIR = Path(__file__).resolve().parent / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
TRANSCRIPT_DIR = DATA_DIR / "transcripts"
for _d in (UPLOAD_DIR, TRANSCRIPT_DIR):
    _d.mkdir(parents=True, exist_ok=True)


@dataclass
class Job:
    id: str
    filename: str
    audio_path: str
    status: str = "queued"        # queued | loading_model | transcribing | done | error
    progress: float = 0.0         # 0..100
    duration: float = 0.0         # audio seconds
    error: str = ""
    created_at: float = field(default_factory=time.time)
    started_at: float = 0.0
    finished_at: float = 0.0
    txt_path: str = ""
    srt_path: str = ""
    preview: str = ""

    def public(self, queue_position=None):
        d = asdict(self)
        d.pop("audio_path", None)
        d["queue_position"] = queue_position
        d["has_txt"] = bool(self.txt_path and Path(self.txt_path).exists())
        d["has_srt"] = bool(self.srt_path and Path(self.srt_path).exists())
        return d


class JobStore:
    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []          # creation order, for stable display
        self._queue: "Queue[str]" = Queue()
        self._lock = threading.Lock()
        self._engine = TranscriptionEngine()
        self._current_id: str | None = None
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    # ---- public API -------------------------------------------------------
    def add(self, filename: str, audio_path: str) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], filename=filename, audio_path=audio_path)
        with self._lock:
            self._jobs[job.id] = job
            self._order.append(job.id)
        self._queue.put(job.id)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[dict]:
        with self._lock:
            pending = [jid for jid in self._order
                       if self._jobs[jid].status == "queued"]
            out = []
            for jid in self._order:
                job = self._jobs[jid]
                pos = pending.index(jid) + 1 if jid in pending else None
                out.append(job.public(queue_position=pos))
            return out

    def delete(self, job_id: str) -> bool:
        """Remove a job. A queued job is effectively cancelled (worker skips it)."""
        with self._lock:
            job = self._jobs.pop(job_id, None)
            if job and job_id in self._order:
                self._order.remove(job_id)
        if job:
            for p in (job.audio_path, job.txt_path, job.srt_path):
                try:
                    if p and Path(p).exists():
                        Path(p).unlink()
                except OSError:
                    pass
        return job is not None

    @property
    def model_loaded(self) -> bool:
        return self._engine.is_loaded

    # ---- worker -----------------------------------------------------------
    def _set(self, job_id, **kw):
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            for k, v in kw.items():
                setattr(job, k, v)
            return job

    def _run(self):
        while True:
            job_id = self._queue.get()
            with self._lock:
                job = self._jobs.get(job_id)
            if job is None or job.status != "queued":
                continue  # deleted/cancelled before it ran
            self._current_id = job_id
            try:
                if not self._engine.is_loaded:
                    self._set(job_id, status="loading_model")
                self._set(job_id, status="transcribing", started_at=time.time())

                def on_progress(frac, _id=job_id):
                    self._set(_id, progress=round(frac * 100, 1))

                outdir = TRANSCRIPT_DIR / job_id
                result = self._engine.transcribe(
                    job.audio_path, outdir, task="transcribe", progress_cb=on_progress,
                )
                preview = result["text"][:280] + ("…" if len(result["text"]) > 280 else "")
                self._set(
                    job_id, status="done", progress=100.0,
                    duration=result["duration"], finished_at=time.time(),
                    txt_path=result["txt_path"], srt_path=result["srt_path"],
                    preview=preview,
                )
            except Exception as e:
                traceback.print_exc()
                self._set(job_id, status="error", error=f"{type(e).__name__}: {e}",
                          finished_at=time.time())
            finally:
                self._current_id = None
                self._queue.task_done()


# Single shared instance for the app.
store = JobStore()
