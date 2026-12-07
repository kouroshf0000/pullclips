from __future__ import annotations

import sqlite3
from pathlib import Path
from datetime import datetime, timezone, timedelta

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY, source_key TEXT NOT NULL UNIQUE, source_kind TEXT NOT NULL,
 source TEXT NOT NULL, post_id TEXT, media_id TEXT, state TEXT NOT NULL DEFAULT 'pending',
 attempts INTEGER NOT NULL DEFAULT 0, next_attempt_at TEXT, claimed_at TEXT,
 validated_at TEXT, archive_key TEXT, spool_path TEXT, content_sha256 TEXT,
 size INTEGER, error TEXT, completed_at TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(state, next_attempt_at, id);
CREATE TABLE IF NOT EXISTS clip_metadata (
 job_id INTEGER PRIMARY KEY REFERENCES jobs(id), caption TEXT, source_url TEXT, published_at TEXT
);
CREATE TABLE IF NOT EXISTS discovery_state (
 source TEXT PRIMARY KEY, checkpoint TEXT, last_success_at TEXT, last_error TEXT
);
"""

def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()

class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self): self.conn.close()

    def enqueue(self, source_key: str, kind: str, source: str, post_id=None, media_id=None,
                *, caption=None, source_url=None, published_at=None) -> int:
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if post_id and media_id:
                existing = self.conn.execute(
                    "SELECT id FROM jobs WHERE post_id=? AND media_id=? ORDER BY id LIMIT 1",
                    (post_id, media_id),
                ).fetchone()
            else:
                existing = None
            if existing:
                row = existing
            else:
                self.conn.execute("INSERT OR IGNORE INTO jobs(source_key,source_kind,source,post_id,media_id,created_at) VALUES(?,?,?,?,?,?)", (source_key,kind,source,post_id,media_id,now_utc()))
                row = self.conn.execute("SELECT id FROM jobs WHERE source_key=?", (source_key,)).fetchone()
            if any(value is not None for value in (caption, source_url, published_at)):
                self.conn.execute("""INSERT INTO clip_metadata VALUES (?,?,?,?)
                    ON CONFLICT(job_id) DO UPDATE SET
                    caption=coalesce(clip_metadata.caption,excluded.caption),
                    source_url=coalesce(clip_metadata.source_url,excluded.source_url),
                    published_at=coalesce(clip_metadata.published_at,excluded.published_at)""",
                    (row[0], caption, source_url, published_at))
        return int(row[0])

    def metadata(self, job_id):
        row = self.conn.execute("SELECT caption,source_url,published_at FROM clip_metadata WHERE job_id=?",
                                (job_id,)).fetchone()
        return dict(row) if row else {}

    def recover(self):
        with self.conn:
            self.conn.execute("UPDATE jobs SET state='pending', claimed_at=NULL WHERE state IN ('processing','uploading')")

    def claim(self, max_attempts: int):
        now = now_utc()
        with self.conn:
            row = self.conn.execute("SELECT * FROM jobs WHERE state IN ('pending','retry') AND attempts < ? AND (next_attempt_at IS NULL OR next_attempt_at<=?) ORDER BY id LIMIT 1", (max_attempts, now)).fetchone()
            if not row: return None
            self.conn.execute("UPDATE jobs SET state='processing',attempts=attempts+1,claimed_at=? WHERE id=?", (now,row['id']))
            return self.conn.execute("SELECT * FROM jobs WHERE id=?", (row['id'],)).fetchone()

    def set_validated(self, job_id, validated_at, archive_key, spool_path, digest, size):
        with self.conn:
            self.conn.execute("UPDATE jobs SET state='uploading',validated_at=COALESCE(validated_at,?),archive_key=COALESCE(archive_key,?),spool_path=?,content_sha256=?,size=?,error=NULL WHERE id=?", (validated_at,archive_key,spool_path,digest,size,job_id))

    def complete(self, job_id):
        with self.conn: self.conn.execute("UPDATE jobs SET state='completed',completed_at=?,error=NULL WHERE id=?", (now_utc(),job_id))

    def retry(self, job_id, message, delay_seconds=0):
        next_at=(datetime.now(timezone.utc)+timedelta(seconds=delay_seconds)).isoformat()
        with self.conn:
            self.conn.execute("UPDATE jobs SET state='retry',error=?,next_attempt_at=?,claimed_at=NULL WHERE id=?", (message[:2000],next_at,job_id))

    def fail(self, job_id, message):
        with self.conn:
            self.conn.execute("UPDATE jobs SET state='failed',error=?,next_attempt_at=NULL,claimed_at=NULL WHERE id=?",(message[:2000],job_id))

    def job(self, job_id): return self.conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    def jobs(self): return self.conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()

    def discovery(self, source): return self.conn.execute("SELECT * FROM discovery_state WHERE source=?",(source,)).fetchone()
    def discovery_success(self, source, checkpoint):
        with self.conn:
            self.conn.execute("INSERT INTO discovery_state(source,checkpoint,last_success_at,last_error) VALUES(?,?,?,NULL) ON CONFLICT(source) DO UPDATE SET checkpoint=excluded.checkpoint,last_success_at=excluded.last_success_at,last_error=NULL", (source,checkpoint,now_utc()))
    def discovery_error(self, source, error):
        with self.conn:
            self.conn.execute("INSERT INTO discovery_state(source,last_error) VALUES(?,?) ON CONFLICT(source) DO UPDATE SET last_error=excluded.last_error",(source,error[:2000]))
