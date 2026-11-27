"""Start an edition from a publisher page/feed, public video, or local source."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import intake

TEXT_TYPES = {".txt", ".srt", ".vtt", ".json"}
MEDIA_TYPES = {".mp3", ".m4a", ".wav", ".mp4", ".webm", ".flac", ".ogg", ".mov"}
YOUTUBE = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def save(out, source, title, data=None, suffix=".txt", origin="", status="needs_source", **extra):
    folder = out / intake.digest(source.encode())[:24]
    folder.mkdir(parents=True, exist_ok=True)
    record = {"episode_url": source, "title": title, "origin": origin, **extra}
    if data is not None:
        if not data.strip():
            raise ValueError("Empty transcript")
        checksum = intake.digest(data)
        name = "transcript-" + checksum[:16] + suffix
        intake.atomic_write(folder / name, data)
        record.update(status="ready", transcript_file=name, sha256=checksum)
    else:
        record["status"] = status
    target = folder / "source.json"
    if data is None and target.exists():
        previous = json.loads(target.read_text("utf-8"))
        if previous.get("status") == "ready" and (folder / previous["transcript_file"]).is_file():
            return target
    intake.atomic_write(target, json.dumps(record, indent=2, ensure_ascii=False).encode())
    return target


def local_asr(path, model):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run([sys.executable, "-m", "whisper", str(path), "--model", model,
                            "--output_format", "vtt", "--output_dir", tmp], check=True)
        except subprocess.CalledProcessError as exc:
            raise ValueError("Local transcription failed. Install openai-whisper and FFmpeg, then retry.") from exc
        return (Path(tmp) / (path.stem + ".vtt")).read_bytes()


def remote_asr(url, model):
    if urlsplit(url).scheme not in {"https", "http"}:
        raise ValueError("Provide a public HTTP(S) media URL or a local recording.")
    with tempfile.TemporaryDirectory() as tmp:
        recording = Path(tmp) / "recording.media"
        with urlopen(Request(url, headers={"User-Agent": "Pagecast/1.0"}), timeout=60) as response:
            if "text/html" in response.headers.get("Content-Type", ""):
                raise ValueError("Expected audio/video; received a web page.")
            with recording.open("wb") as stream:
                while chunk := response.read(1024 * 1024):
                    stream.write(chunk)
        return local_asr(recording, model)


def video(args):
    try:
        import yt_dlp
    except ImportError:
        return save(args.out, args.link, "", origin="video", status="needs_video_adapter",
                    next_step="Install yt-dlp or provide the publisher page or a transcript via --transcript.")
    options = {"quiet": True, "noplaylist": True, "socket_timeout": 25}
    try:
        with yt_dlp.YoutubeDL(options) as loader:
            info = loader.extract_info(args.link, download=False)
        if info.get("_type") in {"playlist", "multi_video"}:
            raise ValueError("Use one video URL, or submit the show's podcast RSS feed.")
        title = info.get("title", "")
        for field, origin in [("subtitles", "publisher captions"), ("automatic_captions", "automatic captions")]:
            tracks = info.get(field) or {}
            langs = [k for k in tracks if k == args.language or k.startswith(args.language + "-")]
            for lang in sorted(langs, key=lambda x: x != args.language):
                for track in tracks[lang]:
                    if track.get("ext") != "vtt" or not track.get("url"):
                        continue
                    try:
                        data, _ = intake.read_source(track["url"], None)
                    except intake.ERRORS:
                        continue
                    if b"WEBVTT" in data[:80] and b"-->" in data:
                        return save(args.out, args.link, title, data, ".vtt", origin, language=lang)
        if args.transcribe:
            with tempfile.TemporaryDirectory() as tmp:
                opts = dict(options, format="bestaudio/best", outtmpl=str(Path(tmp) / "recording.%(ext)s"))
                with yt_dlp.YoutubeDL(opts) as loader:
                    media = loader.extract_info(args.link, download=True)
                    recording = Path(loader.prepare_filename(media))
                return save(args.out, args.link, title, local_asr(recording, args.model), ".vtt", "local Whisper")
        return save(args.out, args.link, title, origin="video", status="needs_transcription",
                    next_step="Use --transcribe with accessible media, or provide a recording via --media.")
    except yt_dlp.utils.DownloadError:
        return save(args.out, args.link, "", origin="video", status="needs_source",
                    next_step="Video metadata unavailable. Provide the publisher episode page, captions, or local recording.")


def run(args):
    path = Path(args.link)
    url = urlsplit(args.link)
    remote = url.scheme in {"http", "https"}
    suffix = (Path(url.path) if remote else path).suffix.lower()
    if args.transcript:
        return save(args.out, args.link, args.title, args.transcript.read_bytes(),
                    args.transcript.suffix.lower() or ".txt", "supplied transcript")
    if args.media or suffix in MEDIA_TYPES:
        local = args.media or (None if remote else path)
        if not local and args.transcribe:
            return save(args.out, args.link, args.title, remote_asr(args.link, args.model), ".vtt", "local Whisper")
        if local and args.transcribe:
            return save(args.out, args.link, args.title, local_asr(local, args.model), ".vtt", "local Whisper")
        return save(args.out, args.link, args.title, origin="recording", status="needs_transcription",
                    next_step="Provide the local recording with --media and opt in with --transcribe.")
    if suffix in TEXT_TYPES:
        data = intake.read_source(args.link, None)[0] if remote else path.read_bytes()
        if data.lstrip().lower().startswith((b"<!doctype html", b"<html")):
            raise ValueError("A web page was returned instead of a transcript.")
        return save(args.out, args.link, args.title, data, suffix, "direct transcript")
    if url.hostname in YOUTUBE or args.video:
        return video(args)
    items, scope = intake.discover(args.link, args.episode)
    if not items:
        raise ValueError("No episode found.")
    item = max(items, key=intake.newest)
    result = intake.prepare(item, args.out, scope, args.language, args.refresh)
    target = args.out / result["id"] / "source.json"
    if result["status"] == "needs_transcription" and args.transcribe:
        source = result["audio_url"]
        if urlsplit(source).scheme == "file":
            data = local_asr(Path(intake.url2pathname(urlsplit(source).path)), args.model)
        else:
            data = remote_asr(source, args.model)
        checksum = intake.digest(data)
        name = "transcript-" + checksum[:16] + ".vtt"
        intake.atomic_write(target.parent / name, data)
        result.update(status="ready", transcript_file=name, sha256=checksum, origin="local Whisper")
        intake.atomic_write(target, json.dumps(result, ensure_ascii=False, indent=2).encode())
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("link", help="Episode page, RSS feed, video URL or local file")
    parser.add_argument("--out", type=Path, default=Path("work/intake"))
    parser.add_argument("--transcript", type=Path)
    parser.add_argument("--media", type=Path)
    parser.add_argument("--title", default="")
    parser.add_argument("--language", default="en")
    parser.add_argument("--model", default="turbo", help="Local Whisper model")
    parser.add_argument("--transcribe", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--video", action="store_true", help="Use the optional video extractor for other video hosts")
    parser.add_argument("--episode", help="Select an RSS item by URL or GUID")
    args = parser.parse_args()
    try:
        record = run(args)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")
    print(json.loads(record.read_text("utf-8"))["status"], record)


if __name__ == "__main__":
    main()
