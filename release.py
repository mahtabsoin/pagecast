"""Build the release directory for a collection of approved editions."""
import argparse
import json
from pathlib import Path

from publish import package, public_url, write_archive


def build(manifest, output, base_url):
    manifest = manifest.resolve()
    source_root = manifest.parent
    editions = json.loads(manifest.read_text(encoding="utf-8-sig"))["editions"]
    base_url = public_url(base_url, base=True)
    if not editions:
        output.mkdir(parents=True, exist_ok=True)
        write_archive(output, {"format": 1, "base_url": base_url, "editions": {}})
        return output

    def artifact(relative):
        path = (source_root / relative).resolve()
        if not path.is_relative_to(source_root):
            raise ValueError("Edition assets must be within the release manifest directory.")
        return path

    for entry in editions:
        if entry.get("approved") is not True:
            raise ValueError(f"Edition {entry.get('slug')} needs explicit approval.")
        for field in ("html", "pdf"):
            if not artifact(entry[field]).is_file():
                raise ValueError(f"Missing approved {field.upper()} for {entry['slug']}.")
    slugs = [e["slug"] for e in editions]
    if len(set(slugs)) != len(slugs):
        raise ValueError("The release manifest repeats an edition slug.")
    # Each build uses a fresh archive so removing an entry removes it from the release.
    if (output / "CURRENT").exists():
        raise ValueError("Build the release in a fresh output directory.")
    for entry in editions:
        snapshot = package(
            html_path=artifact(entry["html"]), pdf_path=artifact(entry["pdf"]),
            slug=entry["slug"], date=entry["date"], title=entry["title"],
            source=entry["source"], base_url=base_url, out=output, approved=True
        )
    return snapshot


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base-url", required=True)
    args = parser.parse_args()
    try:
        print(build(args.manifest, args.out, args.base_url))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Pagecast: {error}\n")
