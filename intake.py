"""Collect publisher sources for an edition. Run with --help for examples."""
import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, url2pathname, urlopen
from xml.etree import ElementTree as ET

MAX_BYTES = 24 * 1024 * 1024
TYPES = {"text/vtt": "vtt", "application/x-subrip": "srt", "application/srt": "srt",
         "application/json": "json", "text/plain": "txt", "text/html": "html"}
PODCAST = "{https://podcastindex.org/namespace/1.0}"
ERRORS = (OSError, URLError, ValueError, ET.ParseError)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def locator(value):
    if urlsplit(value).scheme in ("https", "http"):
        return value
    return Path(value).resolve().as_uri()


def read_source(url, local_root):
    parsed = urlsplit(url)
    if parsed.scheme == "file" and local_root is not None and not parsed.netloc:
        path = Path(url2pathname(parsed.path)).resolve()
        if not path.is_relative_to(local_root):
            raise ValueError("Local feed references a file outside its own directory")
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        final = url
    elif parsed.scheme in ("http", "https"):
        with urlopen(Request(url, headers={"User-Agent": "Pagecast/1.0"}), timeout=25) as response:
            data = response.read(MAX_BYTES + 1)
            final = response.geturl()
    else:
        raise ValueError("Unsupported source scheme")
    if len(data) > MAX_BYTES:
        raise ValueError("Source exceeds the 24 MiB input limit")
    return data, final


class Discovery(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rss_link = ""
        self.title = ""
        self.in_title = False
        self.transcripts = []
        self.audio = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        mime = (a.get("type") or "").lower()
        if tag == "link" and "alternate" in (a.get("rel") or "").split() and mime == "application/rss+xml":
            self.rss_link = a.get("href") or ""
        href = a.get("href") or a.get("src") or ""
        path = urlsplit(href).path.lower()
        if tag in ("a", "track") and href and (path.endswith((".vtt", ".srt")) or
                ("transcript" in path and path.endswith((".json", ".txt", ".html")))):
            self.transcripts.append({"url": href, "type": mime, "language": a.get("srclang") or ""})
        if tag in ("audio", "source") and href and (mime.startswith("audio/") or path.endswith((".mp3", ".m4a", ".wav"))):
            self.audio = href

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def text(element, tag):
    return (element.findtext(tag) or "").strip()


def same_link(first, second):
    return bool(first and second) and first.split("#")[0].rstrip("/") == second.split("#")[0].rstrip("/")


def rss_items(data, base):
    root = ET.fromstring(data)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Expected an RSS feed with a channel")
    show = text(channel, "title")
    # An RSS self link survives saved copies and most feed distribution mirrors.
    self_link = next((a.get("href") for a in channel.findall("{http://www.w3.org/2005/Atom}link")
                      if a.get("rel") == "self" and a.get("href")), None)
    identity = self_link or text(channel, "link") or base
    result = []
    for item in channel.findall("item"):
        link = text(item, "link")
        page = urljoin(base, link) if link else ""
        enclosure = item.find("enclosure")
        media = enclosure.get("url") if enclosure is not None else ""
        audio = urljoin(base, media) if media else ""
        guid = text(item, "guid") or page or audio
        if not guid:
            raise ValueError("An RSS item is missing a GUID, link and enclosure")
        transcripts = [dict(tag.attrib, url=urljoin(base, tag.get("url")))
                       for tag in item.findall(PODCAST + "transcript") if tag.get("url")]
        result.append({"show": show, "feed": base, "channel_id": identity, "guid": guid,
                       "title": text(item, "title"), "published": text(item, "pubDate"),
                       "episode_url": page, "audio_url": audio, "transcripts": transcripts})
    return result


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
        except BaseException:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def extension(candidate):
    mime = candidate.get("type", "").split(";")[0].lower()
    ext = Path(unquote(urlsplit(candidate["url"]).path)).suffix[1:].lower()
    return TYPES.get(mime, ext if ext in TYPES.values() else "txt")


def is_english(candidate, language):
    declared = candidate.get("language", "").lower().split("-")[0]
    return declared == language.lower().split("-")[0]


def prepare(item, output, local_root, language, refresh):
    identity = digest((item["channel_id"] + "\0" + item["guid"]).encode())[:24]
    folder = output / identity
    folder.mkdir(parents=True, exist_ok=True)
    record = folder / "source.json"
    old = json.loads(record.read_text("utf-8")) if record.exists() else {}
    old_file = folder / old.get("transcript_file", "")
    if not refresh and old.get("status") == "ready" and old_file.is_file() and (
            old.get("requested_language") == language and old.get("transcripts") == item["transcripts"]
            and digest(old_file.read_bytes()) == old.get("sha256")):
        return old
    result = dict(item, id=identity, requested_language=language)
    ordered = sorted(item["transcripts"], key=lambda c: (
        0 if is_english(c, language) else 1 if not c.get("language") else 2,
        ["vtt", "srt", "json", "txt", "html"].index(extension(c))))
    problems = []
    for candidate in ordered:
        try:
            data, final = read_source(candidate["url"], local_root)
            if not data.strip():
                raise ValueError("Empty transcript")
            ext = extension(candidate)
            if ext != "html" and re.match(br"\s*(?:<!doctype html|<html\b)", data[:256], re.I):
                raise ValueError("Received a web page instead of transcript content")
            if ext == "json":
                json.loads(data)
        except ERRORS as error:
            problems.append(str(error))
            continue
        checksum = digest(data)
        filename = f"transcript-{checksum[:16]}.{ext}"
        atomic_write(folder / filename, data)
        result.update(status="ready", transcript_url=final, transcript_file=filename,
                      language=candidate.get("language", ""), sha256=checksum)
        break
    else:
        if old.get("status") == "ready" and old_file.is_file():
            raise ValueError("Refresh failed; retaining the existing transcript: " + "; ".join(problems or ["Publisher has removed its transcript links"]))
        result["status"] = "needs_transcription" if item["audio_url"] else "needs_source"
    if problems:
        result["fetch_errors"] = problems
    atomic_write(record, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    return result


def discover(source, selection=None):
    url = locator(source)
    local_root = None if urlsplit(url).scheme != "file" else Path(source).resolve().parent
    data, final = read_source(url, local_root)
    if re.search(br"<rss(?:\s|>)", data[:3000], re.I):
        episodes = rss_items(data, final)
    else:
        parser = Discovery()
        parser.feed(data.decode("utf-8", errors="replace"))
        target = urljoin(final, parser.rss_link) if parser.rss_link else ""
        episodes = []
        if target:
            payload, feed = read_source(target, local_root)
            feed_items = rss_items(payload, feed)
            channel_link = ET.fromstring(payload).findtext("channel/link") or ""
            if same_link(urljoin(feed, channel_link), final):
                episodes = feed_items
            else:
                episodes = [e for e in feed_items if same_link(e["episode_url"], final)]
        if not episodes:
            episodes = [{"show": "", "title": parser.title.strip(), "published": "", "feed": target,
                         "channel_id": final, "guid": final, "episode_url": final,
                         "audio_url": urljoin(final, parser.audio) if parser.audio else "",
                         "transcripts": [dict(c, url=urljoin(final, c["url"])) for c in parser.transcripts]}]
    if selection:
        episodes = [e for e in episodes if e["guid"] == selection or same_link(e["episode_url"], selection)]
        if not episodes:
            raise ValueError("No feed item matches that episode URL or GUID")
    seen = set()
    unique = []
    for item in episodes:
        if item["guid"] not in seen:
            unique.append(item)
            seen.add(item["guid"])
    return unique, local_root


def newest(item):
    try:
        date = parsedate_to_datetime(item["published"])
        return (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError, OverflowError):
        return float("-inf")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", help="An RSS URL, saved RSS file, or publisher episode page")
    cli.add_argument("--episode", help="Select one item in the RSS by its exact GUID or episode URL")
    cli.add_argument("--limit", type=int, default=1, help="Most recent items to collect (default 1)")
    cli.add_argument("--out", type=Path, default=Path("work/intake"))
    cli.add_argument("--language", default="en", help="Preferred transcript language")
    cli.add_argument("--refresh", action="store_true", help="Refetch a cached transcript")
    args = cli.parse_args(argv)
    if args.limit < 1:
        cli.error("--limit must be positive")
    try:
        episodes, scope = discover(args.source, args.episode)
        if not episodes:
            raise ValueError("The feed contains no episodes")
        for item in sorted(episodes, key=newest, reverse=True)[:args.limit]:
            result = prepare(item, args.out, scope, args.language, args.refresh)
            print(f"{result['status']}\t{args.out / result['id'] / 'source.json'}")
    except ERRORS as error:
        cli.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()

