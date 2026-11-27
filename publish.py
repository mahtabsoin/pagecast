"""Build an immutable local Pagecast site snapshot using only the standard library.

Example (one line):
python publish.py --approved --html build/reader.html --pdf build/edition.pdf
  --slug vanta --date 2026-03-31 --title "Christina Cacioppo on Vanta"
  --source https://example.org/episode --base-url https://example.org/pagecast/
  --out site-build

The command prints the complete release directory. Serve or deploy the CONTENTS
of that directory at --base-url. index.html is the archive; feed.xml is its RSS
feed. The --out directory also holds previous snapshots and a local CURRENT
pointer; it should stay private. Changing the inputs for an existing slug
creates a new release while keeping that edition's public URL and RSS GUID.
HTML must already be self-contained. No network or deployment action is taken.
"""
import argparse
import contextlib
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET


def public_url(value, *, base=False):
    u = urlsplit(value)
    if (u.scheme not in {"http", "https"} or not u.hostname or u.username
            or u.password or any(c.isspace() or ord(c) < 32 for c in value)
            or (base and (u.query or u.fragment))):
        raise ValueError("Supply an absolute HTTP(S) URL without credentials.")
    return value.rstrip("/") + "/" if base else value


@contextlib.contextmanager
def locked(path):
    # The OS releases this advisory lock on process exit, including a crash.
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if not path.stat().st_size:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def encode_manifest(manifest):
    return (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n").encode("utf-8")


def write_archive(release, manifest):
    base = manifest["base_url"]
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    for name, value in {"title": "Pagecast", "link": base,
                        "description": "Illustrated editions of podcasts."}.items():
        ET.SubElement(channel, name).text = value

    rows = []
    editions = sorted(manifest["editions"].values(),
                      key=lambda e: (e["date"], e["slug"]), reverse=True)
    for e in editions:
        path = "editions/" + e["slug"] + "/"
        link = base + path + "index.html"
        title = html.escape(e["title"])
        source = html.escape(e["source"], quote=True)
        rows.append(f'<li><time>{e["date"]}</time><h2><a href="{path}index.html">'
                    f'{title}</a></h2><a href="{path}edition.pdf">PDF</a> · '
                    f'<a href="{source}">Original episode</a></li>')
        item = ET.SubElement(channel, "item")
        date = dt.datetime.combine(dt.date.fromisoformat(e["date"]),
                                   dt.time.min, tzinfo=dt.timezone.utc)
        for name, value in {"title": e["title"], "link": link, "guid": link,
                            "pubDate": email.utils.format_datetime(date, usegmt=True),
                            "description": "Read the illustrated edition of " + e["title"]}.items():
            ET.SubElement(item, name).text = value
        ET.SubElement(item, "enclosure", url=base + path + "edition.pdf",
                      length=str(e["pdf_size"]), type="application/pdf")

    index = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
             '<meta name="viewport" content="width=device-width,initial-scale=1">'
             '<title>Pagecast</title><link rel="alternate" type="application/rss+xml" '
             'title="Pagecast" href="feed.xml"><style>'
             'body{max-width:44rem;margin:3rem auto;padding:0 1.5rem;color:#19283f;'
             'background:#f7f3e9;font:18px/1.5 Georgia,serif}a{color:inherit}'
             'ul{list-style:none;padding:0}li{padding:1rem 0;border-top:1px solid #aaa}'
             'li h2{margin:.3rem 0}time{font:14px system-ui}</style></head><body>'
             '<main><h1>Pagecast</h1><p>Illustrated editions of podcasts. '
             '<a href="feed.xml">Subscribe via RSS</a></p><ul>'
             + "".join(rows) + '</ul></main></body></html>')
    (release / "index.html").write_text(index, encoding="utf-8")
    ET.ElementTree(rss).write(release / "feed.xml", encoding="utf-8", xml_declaration=True)
    (release / "archive.json").write_bytes(encode_manifest(manifest))


def package(*, html_path, pdf_path, slug, date, title, source, base_url, out, approved):
    if not approved:
        raise ValueError("Review the edition and explicitly mark it approved before packaging.")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("Use a lowercase, hyphen-separated slug.")
    if not title.strip() or any(ord(c) < 32 for c in title):
        raise ValueError("Supply a nonempty, single-line episode title.")
    date = dt.date.fromisoformat(date).isoformat()
    source = public_url(source)
    base_url = public_url(base_url, base=True)
    pdf_bytes = Path(pdf_path).read_bytes()
    html_bytes = Path(html_path).read_bytes()
    if not pdf_bytes.startswith(b"%PDF-") or "</html>" not in html_bytes.decode("utf-8").lower():
        raise ValueError("Supply a completed UTF-8 HTML document and PDF.")
    entry = dict(slug=slug, title=title.strip(), date=date, source=source,
                 html_sha256=hashlib.sha256(html_bytes).hexdigest(),
                 pdf_sha256=hashlib.sha256(pdf_bytes).hexdigest(), pdf_size=len(pdf_bytes))
    out = Path(out).resolve()
    releases = out / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    current = out / "CURRENT"
    with locked(out / ".publish.lock"):
        manifest = dict(format=1, base_url=base_url, editions={})
        old = None
        if current.exists():
            key = current.read_text(encoding="ascii").strip()
            if not re.fullmatch(r"[a-f0-9]{64}", key):
                raise ValueError("Invalid release pointer.")
            old = releases / key
            raw = (old / "archive.json").read_bytes()
            if hashlib.sha256(raw).hexdigest() != key:
                raise ValueError("The archive manifest was modified outside the packager.")
            manifest = json.loads(raw)
            if manifest["base_url"] != base_url:
                raise ValueError("This archive uses another base URL. Choose a fresh output directory.")
        for existing in manifest["editions"].values():
            if ((existing["slug"] == slug) != (existing["source"] == source)):
                raise ValueError("This source or slug is already paired with a different edition.")
        manifest["editions"][slug] = entry
        key = hashlib.sha256(encode_manifest(manifest)).hexdigest()
        target = releases / key
        if target == old:
            return target
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                stage = Path(tmp) / "site"
                stage.mkdir()
                for name in manifest["editions"]:
                    dest = stage / "editions" / name
                    dest.mkdir(parents=True)
                    if name == slug:
                        (dest / "index.html").write_bytes(html_bytes)
                        (dest / "edition.pdf").write_bytes(pdf_bytes)
                    else:
                        source_dir = old / "editions" / name
                        for asset in ("index.html", "edition.pdf"):
                            shutil.copyfile(source_dir / asset, dest / asset)
                write_archive(stage, manifest)
                stage.rename(target)
        # Readers of CURRENT see the old complete snapshot or the new one.
        pending = out / "CURRENT.next"
        pending.write_text(key + "\n", encoding="ascii")
        os.replace(pending, current)
        return target


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--approved", action="store_true", required=True)
    parser.add_argument("--html", dest="html_path", required=True)
    parser.add_argument("--pdf", dest="pdf_path", required=True)
    for name in ("slug", "date", "title", "source", "base-url", "out"):
        parser.add_argument("--" + name, required=True)
    try:
        print(package(**vars(parser.parse_args())))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Pagecast: {error}\n")


if __name__ == "__main__":
    main()
