from __future__ import annotations

import hashlib, json, logging, os, shutil, subprocess
from urllib.error import HTTPError
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import Config
from .db import Database
from .delivery import prepare
from .media import VIDEO_EXTENSIONS, authorized_download, preserve_to_spool, sha256, validate_video
from .storage import LocalStorage, RcloneStorage

EASTERN = ZoneInfo("America/New_York")

def file_source_key(path: Path) -> str:
    return "file:" + sha256(path)

def storage_for(config: Config):
    if config.storage_kind == "local":
        if not config.archive_dir: raise ValueError("archive_dir is required for local storage")
        return LocalStorage(config.archive_dir)
    if config.storage_kind == "rclone":
        if not config.rclone_remote or not config.rclone_config: raise ValueError("rclone_remote and rclone_config are required")
        return RcloneStorage(config.rclone,config.rclone_remote,config.rclone_config,config.transfer_timeout)
    raise ValueError(f"unsupported storage_kind: {config.storage_kind}")

def sync_remote_inbox(config: Config) -> None:
    if not config.remote_inbox: return
    cmd=[config.rclone]
    if config.rclone_config: cmd += ["--config",str(config.rclone_config)]
    cmd += ["copy",config.remote_inbox,str(config.inbox),"--ignore-existing","--exclude","**/*.partial","--retries","3"]
    result=subprocess.run(cmd,capture_output=True,text=True,timeout=config.transfer_timeout,check=False)
    if result.returncode: raise RuntimeError(f"inbox copy failed: {result.stderr.strip()[-1000:]}")

def scan_inbox(config: Config, db: Database) -> int:
    count=0
    for path in sorted(config.inbox.rglob("*")):
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS and not path.name.endswith(".partial"):
            db.enqueue(file_source_key(path),"file",str(path)); count += 1
        elif path.is_file() and path.suffix.lower()==".json":
            try: item=json.loads(path.read_text())
            except (OSError,json.JSONDecodeError): continue
            if item.get("url"):
                key="url:"+hashlib.sha256(item["url"].encode()).hexdigest()
                db.enqueue(key,"url",item["url"],item.get("post_id"),item.get("media_id")); count += 1
    return count

def _archive_name(row, digest, suffix):
    post=row["post_id"] or digest[:16]
    media=row["media_id"] or digest[16:32]
    return f"{post}_{media}{suffix.lower()}"

def _spool_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())

def process_one(config: Config, db: Database, storage=None, now=None):
    row=db.claim(config.max_attempts)
    if not row:return None
    validated = row["validated_at"]
    original_digest = row["content_sha256"]
    try:
        if row["spool_path"] and Path(row["spool_path"]).exists():
            spool=Path(row["spool_path"]); digest=row["content_sha256"] or sha256(spool)
        else:
            work=config.spool / f"job-{row['id']}"
            work.mkdir(parents=True,exist_ok=True,mode=0o700)
            if row["source_kind"]=="file": source=Path(row["source"])
            elif row["source_kind"]=="url": source=authorized_download(row["source"],work,config.yt_dlp,config.transfer_timeout)
            elif row["source_kind"]=="webhook_mp4":
                from .webhook_queue import download
                source = download(row["source"], work, config.transfer_timeout,
                                  config.max_spool_bytes - _spool_bytes(config.spool))
            else: raise ValueError(f"unsupported source kind: {row['source_kind']}")
            validate_video(source,config.ffprobe)
            validated = validated or (now or datetime.now(timezone.utc)).isoformat()
            original_digest = sha256(source)
            source = prepare(source, work, config.delivery_format, config.ffprobe, config.transfer_timeout)
            digest=sha256(source)
            extra = 0 if source.is_relative_to(config.spool) else source.stat().st_size
            if _spool_bytes(config.spool)+extra > config.max_spool_bytes: raise RuntimeError("spool limit exceeded; original preserved")
            spool=preserve_to_spool(source,work)
        validated = validated or (now or datetime.now(timezone.utc)).isoformat()
        date=datetime.fromisoformat(validated).astimezone(EASTERN).date().isoformat()
        key=row["archive_key"] or f"{config.archive_prefix}/{date}/{_archive_name(row,original_digest,spool.suffix)}"
        db.set_validated(row["id"],validated,key,str(spool),digest,spool.stat().st_size)
        archive = storage or storage_for(config)
        archive.upload(spool,key,digest)
        sidecar = spool.parent / "clip-metadata.json"
        if not sidecar.exists():
            record = {"clip_id": Path(key).stem, "downloaded_at": validated, "download_date": date,
                      "post_id": row["post_id"], "media_id": row["media_id"],
                      "size": spool.stat().st_size, **db.metadata(row["id"])}
            staged = sidecar.with_suffix(".partial")
            staged.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            staged.replace(sidecar)
        archive.upload(sidecar,key + ".clip.json",sha256(sidecar))
        db.complete(row["id"])
        return db.job(row["id"])
    except Exception as exc:
        delay=min(300,2 ** min(int(row["attempts"]),8))
        message=f"{type(exc).__name__}: {exc}"
        if row["source_kind"] == "webhook_mp4":
            detail = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
            message = f"{detail}: webhook media processing failed; inspect post {row['post_id']}"
        if int(row["attempts"]) >= config.max_attempts: db.fail(row["id"],message)
        else: db.retry(row["id"],message,delay)
        return db.job(row["id"])

def poll(config: Config, include_remote=True):
    config.ensure_dirs(); db=Database(config.database)
    try:
        db.recover()
        if config.discovery_enabled:
            from .discovery import XTimeline, discover
            bearer=os.environ.get("X_BEARER_TOKEN")
            if not bearer or not config.x_user_id: raise RuntimeError("discovery enabled but X_BEARER_TOKEN or x_user_id is missing")
            discover(config,db,XTimeline(bearer,config.x_user_id))
        if include_remote: sync_remote_inbox(config)
        scan_inbox(config,db)
        if config.webhook_queue_enabled:
            from .webhook_queue import pull
            try:
                pull(db, config.root / "queue-credentials.json")
            except Exception as exc:
                logging.warning("Webhook queue poll failed (%s); local processing continues", type(exc).__name__)
        results=[]
        for _ in range(100):
            result=process_one(config,db)
            if result is None:break
            results.append(dict(result))
            if result["source_kind"] == "webhook_mp4":
                results[-1].pop("source", None)
        return results
    finally: db.close()
