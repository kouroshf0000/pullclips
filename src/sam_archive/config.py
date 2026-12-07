from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import tomllib


@dataclass(frozen=True)
class Config:
    root: Path
    inbox: Path
    spool: Path
    database: Path
    archive_prefix: str = "Sam Dailey"
    storage_kind: str = "local"
    archive_dir: Path | None = None
    rclone_remote: str | None = None
    rclone_config: Path | None = None
    remote_inbox: str | None = None
    yt_dlp: str = "yt-dlp"
    ffprobe: str = "ffprobe"
    rclone: str = "rclone"
    max_attempts: int = 5
    transfer_timeout: int = 1800
    max_spool_bytes: int = 20 * 1024**3
    discovery_enabled: bool = False
    webhook_queue_enabled: bool = False
    delivery_format: str = "mp4"
    x_user_id: str | None = None

    @classmethod
    def load(cls, path: Path) -> "Config":
        raw = tomllib.loads(path.read_text())
        if raw.get("delivery_format", "mp4") not in ("mp4", "mov"):
            raise ValueError("delivery_format must be mp4 or mov")
        base = path.parent.resolve()
        def p(value: str) -> Path:
            candidate = Path(os.path.expandvars(os.path.expanduser(value)))
            return candidate if candidate.is_absolute() else base / candidate
        archive = raw.get("archive_dir")
        rc = raw.get("rclone_config")
        return cls(
            root=base,
            inbox=p(raw.get("inbox", "inbox-cache")),
            spool=p(raw.get("spool", "spool")),
            database=p(raw.get("database", "state/archive.sqlite3")),
            archive_prefix=raw.get("archive_prefix", "Sam Dailey").strip("/"),
            storage_kind=raw.get("storage_kind", "local"),
            archive_dir=p(archive) if archive else None,
            rclone_remote=raw.get("rclone_remote"),
            rclone_config=p(rc) if rc else None,
            remote_inbox=raw.get("remote_inbox"),
            yt_dlp=raw.get("yt_dlp", "yt-dlp"), ffprobe=raw.get("ffprobe", "ffprobe"),
            rclone=raw.get("rclone", "rclone"), max_attempts=int(raw.get("max_attempts", 5)),
            transfer_timeout=int(raw.get("transfer_timeout", 1800)),
            max_spool_bytes=int(raw.get("max_spool_bytes", 20 * 1024**3)),
            discovery_enabled=bool(raw.get("discovery_enabled", False)), x_user_id=raw.get("x_user_id"),
            webhook_queue_enabled=raw.get("webhook_queue_enabled", False) is True,
            delivery_format=raw.get("delivery_format", "mp4"),
        )

    def ensure_dirs(self) -> None:
        for path in (self.inbox, self.spool, self.database.parent):
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
