# Reels to Text

A local web app that accepts a reel/video URL, downloads the audio, transcribes it with a free local Whisper model, and saves the transcript as a `.txt` file in `transcripts/`.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

Open http://127.0.0.1:8000 and paste a reel URL.

## Notes

- Transcripts are saved in `transcripts/`.
- Temporary audio files are written to `downloads/` and removed after each run.
- The first transcription downloads the open-source Whisper `base` model and can take a few minutes.
- Public Instagram reels often work through `yt-dlp`. Private, age-gated, or login-only URLs may require browser cookies, which this minimal local app does not collect.
