"""Validate and prepare delivery containers without modifying the source."""

import json
import subprocess
from pathlib import Path


def probe(path, ffprobe="ffprobe", frames=False):
    args = ["-count_frames"] if frames else []
    data = json.loads(subprocess.check_output(
        [ffprobe, "-v", "error", *args, "-show_streams", "-show_format", "-of", "json", str(path)],
        timeout=120,
    ))
    video = next((s for s in data["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic") and s.get("width")), None)
    if video is None or not float(data["format"].get("duration", 0)) > 0:
        raise ValueError("Missing playable video or positive duration")
    return data["format"], video, next((s for s in data["streams"] if s["codec_type"] == "audio"), None)


def ffmpeg(args, timeout=1800):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)],
                   check=True, timeout=timeout)


def prepare(source, work, container, ffprobe, timeout):
    info, video, audio = probe(source, ffprobe)
    brand = info.get("tags", {}).get("major_brand", "").strip()
    compatible = video["codec_name"] == "h264" and (not audio or audio["codec_name"] == "aac")
    matching = brand == "qt" if container == "mov" else brand in {"isom", "iso2", "mp41", "mp42", "avc1"}
    if compatible and matching and source.suffix.lower() == "." + container:
        return source
    temp = work / "delivery.partial"
    target = work / ("delivery." + container)
    try:
        ffmpeg(["-i", source, "-map", f"0:{video['index']}", "-map", "0:a:0?",
                "-c:v", "copy" if video["codec_name"] == "h264" else "libx264",
                *([] if video["codec_name"] == "h264" else ["-crf", "17"]),
                "-c:a", "copy" if not audio or audio["codec_name"] == "aac" else "aac",
                "-movflags", "+faststart", "-f", container, temp], timeout)
        result, _, _ = probe(temp, ffprobe)
        if ("mov" not in result["format_name"] or
                (result.get("tags", {}).get("major_brand", "").strip() == "qt") != (container == "mov")):
            raise ValueError("Unexpected output container")
        temp.replace(target)
        return target
    finally:
        temp.unlink(missing_ok=True)
