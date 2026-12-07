"""Install the local worker for the signed-in macOS user."""

import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "com.samdailey.archive-worker"


def main():
    if sys.platform != "darwin":
        raise SystemExit("Run this installer on the Mac that will archive the clips.")
    os.umask(0o077)
    repo = Path(__file__).resolve().parents[1]
    user = Path.home()
    state = user / "Library/Application Support/Sam Dailey Archiver"
    agents = user / "Library/LaunchAgents"
    for directory in (state / "Inbox", agents):
        directory.mkdir(parents=True, exist_ok=True)
    config = state / "config.toml"
    if not config.exists():
        config.write_text(
            'inbox = "Inbox"\nstorage_kind = "local"\n'
            f'archive_dir = {json.dumps(str(user / "Desktop"))}\n'
            'delivery_format = "mp4"\nwebhook_queue_enabled = false\n',
            encoding="utf-8",
        )
    agent = agents / f"{LABEL}.plist"
    if not agent.exists():
        search_path = os.pathsep.join(dict.fromkeys([
            str(Path(sys.executable).parent), "/opt/homebrew/bin", "/usr/local/bin",
            "/usr/bin", "/bin", os.environ.get("PATH", ""),
        ]))
        if any(not shutil.which(tool, path=search_path) for tool in ("ffmpeg", "ffprobe", "yt-dlp")):
            raise SystemExit("Install ffmpeg, ffprobe and yt-dlp before loading the worker.")
        agent.write_bytes(plistlib.dumps({
            "Label": LABEL,
            "ProgramArguments": [sys.executable, "-m", "sam_archive.cli", "poll",
                                 "--config", str(config), "--no-remote-inbox"],
            "EnvironmentVariables": {"PATH": search_path, "PYTHONPATH": str(repo / "src")},
            "WorkingDirectory": str(repo),
            "RunAtLoad": True,
            "StartInterval": 300,
            "StandardOutPath": str(state / "worker.log"),
            "StandardErrorPath": str(state / "worker-error.log"),
        }))
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{LABEL}"
    if subprocess.run(["launchctl", "print", target], capture_output=True).returncode:
        subprocess.run(["launchctl", "bootstrap", domain, str(agent)], check=True)
    print(f"Inbox: {state / 'Inbox'}")
    print(f"Archive: {user / 'Desktop/Sam Dailey'}")
    print(f"LaunchAgent: {target}")


if __name__ == "__main__":
    main()
