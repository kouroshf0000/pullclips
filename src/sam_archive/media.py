from __future__ import annotations

import hashlib, json, shutil, subprocess
from pathlib import Path
from urllib.parse import urlparse

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""): h.update(chunk)
    return h.hexdigest()

def validate_video(path: Path, ffprobe="ffprobe", timeout=60) -> dict:
    result = subprocess.run([ffprobe,"-v","error","-show_entries","stream=codec_type,codec_name","-of","json",str(path)], capture_output=True,text=True,timeout=timeout,check=False)
    if result.returncode != 0: raise ValueError(f"ffprobe failed: {result.stderr.strip()}")
    data = json.loads(result.stdout)
    if not any(s.get("codec_type") == "video" for s in data.get("streams", [])): raise ValueError("asset has no video stream")
    return data

def authorized_download(url: str, output_dir: Path, yt_dlp="yt-dlp", timeout=1800) -> Path:
    host = (urlparse(url).hostname or "").lower()
    if host in {"x.com","www.x.com","twitter.com","www.twitter.com"}: raise ValueError("bare X links are metadata only; configure an authorized X integration")
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    template = str(output_dir / "download.%(ext)s")
    cmd = [yt_dlp,"--no-playlist","--no-overwrites","--merge-output-format","mp4/mkv","-f","bv*+ba/b","-o",template,"--print","after_move:filepath",url]
    result = subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,check=False)
    if result.returncode: raise RuntimeError(f"yt-dlp failed: {result.stderr.strip()[-1000:]}")
    lines = [Path(x.strip()) for x in result.stdout.splitlines() if x.strip()]
    if not lines or not lines[-1].exists(): raise RuntimeError("yt-dlp did not report a finished file")
    return lines[-1]

def preserve_to_spool(source: Path, spool_dir: Path) -> Path:
    spool_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = spool_dir / source.name
    if source.resolve() == target.resolve(): return source
    if not target.exists(): shutil.copy2(source, target)
    return target
