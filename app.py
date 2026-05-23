from __future__ import annotations

import re
import shutil
import uuid
import warnings
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Dict, Literal, Optional

warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL.*")

import yt_dlp
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from faster_whisper import WhisperModel


BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = BASE_DIR / "downloads"
TRANSCRIPT_DIR = BASE_DIR / "transcripts"
STATIC_DIR = BASE_DIR / "static"

DOWNLOAD_DIR.mkdir(exist_ok=True)
TRANSCRIPT_DIR.mkdir(exist_ok=True)

MODEL_SIZE = "base"

app = FastAPI(title="Reels to Text")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

JobStatus = Literal["queued", "downloading", "transcribing", "done", "error"]
jobs: Dict[str, dict] = {}
model: Optional[WhisperModel] = None
model_lock = Lock()


def get_model() -> WhisperModel:
    global model
    with model_lock:
        if model is None:
            model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
        return model


def update_job(job_id: str, status: JobStatus, **fields: object) -> None:
    jobs[job_id] = {**jobs[job_id], "status": status, **fields}


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return slug[:70] or "reel"


def download_audio(url: str, job_id: str) -> tuple[Path, str]:
    import static_ffmpeg

    output_template = str(DOWNLOAD_DIR / f"{job_id}.%(ext)s")
    static_ffmpeg.add_paths(weak=True)
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError("ffmpeg could not be found or downloaded.")

    options = {
        "format": "bestaudio/best",
        "outtmpl": output_template,
        "ffmpeg_location": ffmpeg_path,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)

    title = info.get("title") or info.get("id") or "reel"
    audio_path = DOWNLOAD_DIR / f"{job_id}.mp3"
    if not audio_path.exists():
        candidates = sorted(DOWNLOAD_DIR.glob(f"{job_id}.*"))
        if not candidates:
            raise RuntimeError("The audio download did not produce a file.")
        audio_path = candidates[0]

    return audio_path, title


def transcribe_audio(audio_path: Path) -> str:
    whisper = get_model()
    segments, _ = whisper.transcribe(str(audio_path), beam_size=5)
    lines = [segment.text.strip() for segment in segments if segment.text.strip()]
    return "\n".join(lines).strip()


def save_transcript(title: str, url: str, text: str) -> Path:
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    filename = f"{timestamp}_{safe_slug(title)}.txt"
    transcript_path = TRANSCRIPT_DIR / filename
    transcript_path.write_text(
        f"Source: {url}\nTitle: {title}\nCreated: {timestamp}\n\n{text}\n",
        encoding="utf-8",
    )
    return transcript_path


def process_job(job_id: str, url: str) -> None:
    audio_path: Optional[Path] = None
    try:
        update_job(job_id, "downloading", message="Getting audio from the reel...")
        audio_path, title = download_audio(url, job_id)

        update_job(job_id, "transcribing", message="Transcribing audio locally...")
        text = transcribe_audio(audio_path)
        if not text:
            raise RuntimeError("The transcription finished, but no speech was detected.")

        transcript_path = save_transcript(title, url, text)
        update_job(
            job_id,
            "done",
            message="Transcript saved.",
            transcript=transcript_path.name,
            preview=text[:1200],
        )
    except Exception as exc:
        update_job(job_id, "error", message=str(exc))
    finally:
        if audio_path and audio_path.exists():
            audio_path.unlink(missing_ok=True)
        for leftover in DOWNLOAD_DIR.glob(f"{job_id}.*"):
            leftover.unlink(missing_ok=True)


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/transcribe")
def transcribe(url: str = Form(...)) -> JSONResponse:
    clean_url = url.strip()
    if not clean_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Enter a full reel URL.")

    job_id = uuid.uuid4().hex
    jobs[job_id] = {
        "id": job_id,
        "status": "queued",
        "message": "Queued.",
        "url": clean_url,
    }

    import threading

    thread = threading.Thread(target=process_job, args=(job_id, clean_url), daemon=True)
    thread.start()
    return JSONResponse({"job_id": job_id})


@app.get("/jobs/{job_id}")
def job_status(job_id: str) -> JSONResponse:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JSONResponse(job)


@app.get("/transcripts")
def list_transcripts() -> JSONResponse:
    files = [
        {
            "name": path.name,
            "size": path.stat().st_size,
            "created": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
        }
        for path in sorted(TRANSCRIPT_DIR.glob("*.txt"), reverse=True)
    ]
    return JSONResponse({"files": files})


@app.get("/transcripts/{filename}")
def get_transcript(filename: str) -> FileResponse:
    transcript_path = (TRANSCRIPT_DIR / filename).resolve()
    if TRANSCRIPT_DIR.resolve() not in transcript_path.parents or not transcript_path.exists():
        raise HTTPException(status_code=404, detail="Transcript not found.")
    return FileResponse(transcript_path, media_type="text/plain", filename=filename)


@app.delete("/transcripts/{filename}")
def delete_transcript(filename: str) -> JSONResponse:
    transcript_path = (TRANSCRIPT_DIR / filename).resolve()
    if TRANSCRIPT_DIR.resolve() not in transcript_path.parents or not transcript_path.exists():
        raise HTTPException(status_code=404, detail="Transcript not found.")
    transcript_path.unlink()
    return JSONResponse({"deleted": filename})
