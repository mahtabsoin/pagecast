"""Extract a timestamped reference frame from an accessible local recording."""
import argparse
import re
import subprocess
from pathlib import Path


def frame(recording, timestamp, output):
    if not recording.is_file():
        raise ValueError("Provide a local recording file.")
    if not re.fullmatch(r"\d{1,3}:[0-5]\d:[0-5]\d(?:\.\d{1,3})?", timestamp):
        raise ValueError("Use HH:MM:SS or HH:MM:SS.mmm.")
    if output.suffix.lower() not in {".jpg", ".png"}:
        raise ValueError("Choose a .jpg or .png output.")
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n", "-ss",
         timestamp, "-i", str(recording.resolve()), "-map", "0:v:0",
         "-frames:v", "1", "-update", "1", str(output.resolve())], check=True
    )
    if not output.is_file():
        raise ValueError("No frame at that timestamp.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("recording", type=Path)
    cli.add_argument("timestamp")
    cli.add_argument("output", type=Path)
    opts = cli.parse_args()
    try:
        frame(opts.recording, opts.timestamp, opts.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"Pagecast: {error}\n")
