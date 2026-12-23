from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlparse


OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "./output")).resolve()
JOBS_DIR = OUTPUT_DIR / "jobs"
SHORTS_DIR = OUTPUT_DIR / "shorts"
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtube-nocookie.com"}
WHISPER_MODEL_NAME = os.getenv("WHISPER_MODEL", "base")
_whisper_model = None


def validate_youtube_url(url: str) -> str:
    parsed = urlparse(url.strip())
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or hostname not in YOUTUBE_HOSTS:
        raise ValueError("Inserisci un URL pubblico youtube.com, youtu.be o youtube-nocookie.com.")
    if not parsed.path or parsed.path == "/":
        raise ValueError("L'URL non contiene un video YouTube.")
    return url.strip()


def parse_vtt(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    events: list[dict] = []
    timestamp = re.compile(
        r"(?:(\d{2,}):)?(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+"
        r"(?:(\d{2,}):)?(\d{2}):(\d{2})[.,](\d{3})"
    )
    for block in re.split(r"\n\s*\n", text):
        lines = block.splitlines()
        match = next((timestamp.search(line) for line in lines if timestamp.search(line)), None)
        if not match:
            continue
        values = match.groups()

        def seconds(hours: str | None, minutes: str, seconds_: str, millis: str) -> float:
            return (int(hours or 0) * 3600) + int(minutes) * 60 + int(seconds_) + int(millis) / 1000

        start = seconds(values[0], values[1], values[2], values[3])
        end = seconds(values[4], values[5], values[6], values[7])
        caption = " ".join(
            re.sub(r"<[^>]+>", "", re.sub(r"&(?:amp|lt|gt|nbsp);", " ", line)).strip()
            for line in lines
            if line.strip() and not timestamp.search(line) and line.strip() != "WEBVTT"
        ).strip()
        caption = re.sub(r"\s+", " ", caption)
        if caption and (not events or events[-1]["text"] != caption or abs(events[-1]["start"] - start) > 0.05):
            events.append({"start": start, "end": end, "text": caption})
    return events


def _transcribe(media_path: Path) -> list[dict]:
    global _whisper_model
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("Whisper locale non installato. Installa le dipendenze del progetto.") from exc

    if _whisper_model is None:
        _whisper_model = WhisperModel(
            WHISPER_MODEL_NAME,
            device=os.getenv("WHISPER_DEVICE", "cpu"),
            compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8"),
        )
    segments, _ = _whisper_model.transcribe(str(media_path), vad_filter=True)
    return [
        {"start": float(segment.start), "end": float(segment.end), "text": segment.text.strip()}
        for segment in segments
        if segment.text.strip()
    ]


def _extract_info(url: str) -> dict:
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        raise RuntimeError("yt-dlp non è installato. Installa le dipendenze del progetto.") from exc
    with YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise RuntimeError("YouTube non ha restituito i metadati del video.")
    return info


def _capture_live(url: str, info: dict, job_dir: Path, capture_seconds: int) -> Path:
    if capture_seconds < 30 or capture_seconds > 1200:
        raise ValueError("Per una live, capture_seconds deve essere tra 30 e 1200.")
    stream_url = info.get("url")
    if not stream_url:
        raise RuntimeError("YouTube non ha fornito un flusso live accessibile.")
    target = job_dir / "live-capture.mkv"
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", stream_url, "-t", str(capture_seconds),
        "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
        str(target),
    ]
    try:
        subprocess.run(command, check=True, timeout=capture_seconds + 90, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise RuntimeError("FFmpeg non è installato o non è disponibile nel PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("La cattura live ha superato il tempo massimo.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()[-1000:]
        raise RuntimeError(f"FFmpeg non è riuscito a catturare la live: {detail}") from exc
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError("La cattura live è vuota; verifica che la diretta sia accessibile.")
    return target


def _download_audio(url: str, job_dir: Path) -> Path:
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        raise RuntimeError("yt-dlp non è installato. Installa le dipendenze del progetto.") from exc
    options = {
        "format": "bestaudio/best",
        "outtmpl": str(job_dir / "audio.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    with YoutubeDL(options) as ydl:
        ydl.download([url])
    files = sorted(job_dir.glob("audio.*"))
    if not files:
        raise RuntimeError("Non è stato possibile scaricare l'audio del video.")
    return files[0]


def _captions_or_transcription(url: str, job_dir: Path, source_path: Path | None) -> list[dict]:
    if source_path is None:
        options = {
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["it", "en", "en.*"],
            "subtitlesformat": "vtt/best",
            "outtmpl": str(job_dir / "captions.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
        }
        with YoutubeDL(options) as ydl:
            ydl.download([url])
        subtitle_files = sorted(job_dir.glob("captions*.vtt"))
        for subtitle_file in subtitle_files:
            captions = parse_vtt(subtitle_file)
            if captions:
                return captions
        audio_path = _download_audio(url, job_dir)
    else:
        audio_path = source_path
    return _transcribe(audio_path)


def _select_candidates(events: list[dict], count: int, clip_seconds: int) -> list[dict]:
    if not events:
        return []
    end_time = max(event["end"] for event in events)
    if end_time <= 0:
        return []
    duration = max(15, min(clip_seconds, 60))
    step = max(5, duration // 3)
    starts = {max(0.0, min(event["start"], max(0.0, end_time - duration))) for event in events}
    starts.update(float(point) for point in range(0, max(1, int(end_time - duration + 1)), step))
    candidates = []
    hooks = re.compile(r"\b(perché|come|segreto|errore|mai|sempre|incredibile|attenzione|risultato|why|how|secret|mistake|never|always|amazing|listen)\b", re.I)
    for start in starts:
        end = min(start + duration, end_time)
        selected = [event for event in events if event["end"] > start and event["start"] < end]
        text = " ".join(event["text"] for event in selected).strip()
        word_count = len(text.split())
        if word_count < 18:
            continue
        score = min(word_count, 120) / 20
        score += len(hooks.findall(text)) * 1.4
        score += sum(text.count(mark) for mark in ("?", "!", "…")) * 0.25
        if len(text) > 1800:
            score -= 2
        candidates.append({"start": round(start, 2), "end": round(end, 2), "score": round(score, 2), "text": text})
    chosen: list[dict] = []
    for candidate in sorted(candidates, key=lambda item: item["score"], reverse=True):
        if all(candidate["end"] <= item["start"] or candidate["start"] >= item["end"] for item in chosen):
            candidate["title"] = " ".join(candidate["text"].split()[:9]).strip(" ,.!?…")
            chosen.append(candidate)
            if len(chosen) >= max(1, min(count, 10)):
                break
    return sorted(chosen, key=lambda item: item["start"])


def analyze_video(
    url: str,
    max_shorts: int = 3,
    clip_seconds: int = 35,
    capture_live_seconds: int = 300,
) -> dict:
    url = validate_youtube_url(url)
    if not 15 <= clip_seconds <= 60:
        raise ValueError("clip_seconds deve essere tra 15 e 60.")
    if not 1 <= max_shorts <= 10:
        raise ValueError("max_shorts deve essere tra 1 e 10.")

    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    job_id = str(uuid.uuid4())
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir()
    info = _extract_info(url)
    live = bool(info.get("is_live"))
    source_path = _capture_live(url, info, job_dir, capture_live_seconds) if live else None
    events = _captions_or_transcription(url, job_dir, source_path)
    candidates = _select_candidates(events, max_shorts, clip_seconds)
    job = {
        "id": job_id,
        "url": url,
        "title": info.get("title") or "Video YouTube",
        "live_capture": live,
        "duration": round(max((event["end"] for event in events), default=0), 2),
        "events": events,
        "candidates": candidates,
        "source_path": str(source_path) if source_path else None,
    }
    (job_dir / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "job_id": job_id,
        "title": job["title"],
        "live_capture": live,
        "transcript_duration_seconds": job["duration"],
        "candidate_shorts": candidates,
        "note": (
            "Per la live è stata analizzata solo la finestra catturata."
            if live else "Analisi locale: usa captions YouTube se disponibili, altrimenti Whisper locale."
        ),
    }


def _ass_time(seconds: float) -> str:
    centiseconds = max(0, int(round(seconds * 100)))
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    whole_seconds, fraction = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{whole_seconds:02d}.{fraction:02d}"


def _write_ass(events: list[dict], start: float, end: float, target: Path) -> None:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,62,&H00FFFFFF,&H0000D7FF,&H00101010,&H99000000,-1,0,0,0,100,100,0,0,1,5,1,2,70,70,320,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for event in events:
        clip_start = max(start, event["start"])
        clip_end = min(end, event["end"])
        if clip_end <= clip_start:
            continue
        text = event["text"].replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
        lines.append(
            f"Dialogue: 0,{_ass_time(clip_start - start)},{_ass_time(clip_end - start)},"
            f"Default,,0,0,0,,{text}\n"
        )
    target.write_text("".join(lines), encoding="utf-8")


def _download_section(url: str, start: float, end: float, target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    output = target_dir / "source.%(ext)s"
    command = [
        "yt-dlp", "--no-warnings", "--no-playlist",
        "-f", "bv*[height<=1080]+ba/b[height<=1080]/best",
        "--download-sections", f"*{start:.2f}-{end:.2f}",
        "--force-keyframes-at-cuts", "--merge-output-format", "mp4",
        "-o", str(output), url,
    ]
    try:
        subprocess.run(command, check=True, timeout=900, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise RuntimeError("yt-dlp non è disponibile nel PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Il download della sezione ha superato i 15 minuti.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()[-1000:]
        raise RuntimeError(f"Download YouTube non riuscito: {detail}") from exc
    files = [path for path in target_dir.glob("source.*") if path.is_file() and path.stat().st_size]
    if not files:
        raise RuntimeError("yt-dlp non ha prodotto un file video per la sezione richiesta.")
    return files[0]


def render_shorts(job_id: str, clip_indices: list[int] | None = None) -> dict:
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", job_id):
        raise ValueError("job_id non valido.")
    job_dir = JOBS_DIR / job_id
    job_path = job_dir / "job.json"
    if not job_path.is_file():
        raise ValueError("Analisi non trovata: esegui prima analyze_youtube_video.")
    job = json.loads(job_path.read_text(encoding="utf-8"))
    candidates = job["candidates"]
    indices = clip_indices if clip_indices is not None else list(range(len(candidates)))
    if not indices or any(not isinstance(index, int) or index < 0 or index >= len(candidates) for index in indices):
        raise ValueError("clip_indices deve contenere indici validi restituiti dall'analisi.")

    SHORTS_DIR.mkdir(parents=True, exist_ok=True)
    outputs = []
    for index in indices:
        candidate = candidates[index]
        clip_dir = SHORTS_DIR / job_id / f"clip-{index + 1}"
        clip_dir.mkdir(parents=True, exist_ok=True)
        source = Path(job["source_path"]) if job.get("source_path") else _download_section(
            job["url"], candidate["start"], candidate["end"], clip_dir / "download"
        )
        subtitle_path = clip_dir / "captions.ass"
        _write_ass(job["events"], candidate["start"], candidate["end"], subtitle_path)
        destination = clip_dir / "short.mp4"
        source_start = candidate["start"] if job.get("source_path") else 0
        duration = candidate["end"] - candidate["start"]
        subtitle_filter_path = subtitle_path.as_posix().replace(":", r"\:").replace("'", r"\'")
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", f"{source_start:.2f}", "-i", str(source), "-t", f"{duration:.2f}",
            "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,subtitles='{subtitle_filter_path}'",
            "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(destination),
        ]
        try:
            subprocess.run(command, check=True, timeout=900, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise RuntimeError("FFmpeg non è installato o non è disponibile nel PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("La creazione dello Short ha superato i 15 minuti.") from exc
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or "").strip()[-1000:]
            raise RuntimeError(f"FFmpeg non è riuscito a creare lo Short: {detail}") from exc
        if not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError(f"Il file Short {index + 1} non è stato creato.")
        outputs.append({
            "index": index,
            "title": candidate["title"],
            "path": str(destination),
            "download_url": (
                f"{os.environ['PUBLIC_BASE_URL'].rstrip('/')}/artifacts/{job_id}/clip-{index + 1}/short.mp4"
                if os.getenv("PUBLIC_BASE_URL") else None
            ),
            "start_seconds": candidate["start"],
            "end_seconds": candidate["end"],
        })
    return {"job_id": job_id, "shorts": outputs}
