"""Discover new RSS episodes and retain a durable queue by canonical episode ID."""
import argparse
import json
from pathlib import Path

from intake import ERRORS, atomic_write, digest, discover, newest, prepare


def poll(feed, queue, limit, *, metadata_only=False):
    queue.mkdir(parents=True, exist_ok=True)
    episodes, scope = discover(feed)
    queued = []
    for item in sorted(episodes, key=newest, reverse=True):
        identity = digest((item["channel_id"] + "\0" + item["guid"]).encode())[:24]
        entry = queue / identity / "source.json"
        if entry.is_file() and metadata_only:
            continue
        if entry.is_file():
            queued_status = json.loads(entry.read_text(encoding="utf-8")).get("status")
            if queued_status == "ready" or not item["transcripts"]:
                continue
        if metadata_only:
            result = {"id": identity, "title": item["title"], "episode_url": item["episode_url"],
                      "published": item["published"], "status": "discovered"}
            entry.parent.mkdir(exist_ok=True)
            atomic_write(entry, json.dumps(result, indent=2).encode())
        else:
            result = prepare(item, queue, scope, "en", False)
        queued.append({"id": identity, "title": item["title"], "episode_url": item["episode_url"],
                       "status": result["status"]})
        if len(queued) == limit:
            break
    return queued


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feed")
    parser.add_argument("--out", type=Path, default=Path("work/queue"))
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--metadata-only", action="store_true")
    opts = parser.parse_args()
    if opts.limit <= 0:
        parser.error("--limit must be positive")
    try:
        result = poll(opts.feed, opts.out, opts.limit, metadata_only=opts.metadata_only)
        print(json.dumps(result, ensure_ascii=True, indent=2))
    except ERRORS as error:
        parser.exit(1, f"Pagecast: {error}\n")
