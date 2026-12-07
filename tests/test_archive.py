from __future__ import annotations
import json, os, plistlib, subprocess, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from sam_archive.config import Config
from sam_archive.db import Database
from sam_archive.discovery import XTimeline, discover, extract_candidates
from sam_archive.media import preserve_to_spool, sha256
from sam_archive.storage import LocalStorage
from sam_archive.worker import process_one, scan_inbox

def make_video(path: Path):
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","color=c=blue:s=32x32:d=0.2","-pix_fmt","yuv420p",str(path)],check=True)

class Base(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name);(self.root/"in box").mkdir()
        self.config=Config(root=self.root,inbox=self.root/"in box",spool=self.root/"private spool",database=self.root/"state/db.sqlite",archive_dir=self.root/"cloud archive")
        self.config.ensure_dirs();self.db=Database(self.config.database)
    def tearDown(self):self.db.close();self.t.cleanup()

class PipelineTests(Base):
    def test_duplicate_poll_and_spaces(self):
        video=self.config.inbox/"source video.mp4";make_video(video)
        scan_inbox(self.config,self.db);scan_inbox(self.config,self.db)
        row=process_one(self.config,self.db,now=datetime(2026,1,1,17,tzinfo=timezone.utc))
        self.assertEqual("completed",row["state"]);self.assertEqual(1,len(self.db.jobs()))
        self.assertTrue((self.config.archive_dir/row["archive_key"]).exists())
    def test_eastern_midnight_retry_keeps_key(self):
        video=self.config.inbox/"v.mp4";make_video(video);scan_inbox(self.config,self.db)
        class Fail:
            def upload(self,*a):raise RuntimeError("quota exceeded")
        first=process_one(self.config,self.db,Fail(),datetime(2026,1,2,4,59,tzinfo=timezone.utc))
        self.assertIn("2026-01-01",first["archive_key"])
        with self.db.conn:self.db.conn.execute("UPDATE jobs SET next_attempt_at=NULL WHERE id=?",(first["id"],))
        second=process_one(self.config,self.db,LocalStorage(self.config.archive_dir),datetime(2026,1,2,5,1,tzinfo=timezone.utc))
        self.assertEqual(first["archive_key"],second["archive_key"]);self.assertEqual("completed",second["state"])
    def test_restart_after_upload_reconciles(self):
        video=self.config.inbox/"v.mp4";make_video(video);scan_inbox(self.config,self.db)
        class CrashAfter:
            def __init__(self,real):self.real=real
            def upload(self,*a):self.real.upload(*a);raise RuntimeError("crash")
        first=process_one(self.config,self.db,CrashAfter(LocalStorage(self.config.archive_dir)))
        with self.db.conn:self.db.conn.execute("UPDATE jobs SET next_attempt_at=NULL WHERE id=?",(first["id"],))
        row=process_one(self.config,self.db,LocalStorage(self.config.archive_dir));self.assertEqual("completed",row["state"])
        self.assertEqual(1,len(list(self.config.archive_dir.rglob("*.mp4"))))
    def test_conflict_and_auth_failure_preserve_spool(self):
        video=self.config.inbox/"v.mp4";make_video(video);scan_inbox(self.config,self.db)
        class Auth:
            def upload(self,*a):raise RuntimeError("auth denied")
        row=process_one(self.config,self.db,Auth());self.assertEqual("retry",row["state"]);self.assertTrue(Path(row["spool_path"]).exists())
    def test_retry_bound_becomes_terminal(self):
        video=self.config.inbox/"v.mp4";make_video(video);scan_inbox(self.config,self.db)
        class Auth:
            def upload(self,*a):raise RuntimeError("auth denied")
        row=None
        for _ in range(self.config.max_attempts):
            if row:
                with self.db.conn:self.db.conn.execute("UPDATE jobs SET next_attempt_at=NULL WHERE id=?",(row["id"],))
            row=process_one(self.config,self.db,Auth())
        self.assertEqual("failed",row["state"]);self.assertTrue(Path(row["spool_path"]).exists())
    def test_download_already_in_spool_is_preserved(self):
        work=self.config.spool/"job-9";work.mkdir(parents=True);video=work/"download.mp4";make_video(video)
        self.assertEqual(video,preserve_to_spool(video,work));self.assertTrue(video.exists())

class DiscoveryTests(Base):
    def payload(self):
        return {"data":[
          {"id":"11","author_id":"42","attachments":{"media_keys":["m1","m2"]}},
          {"id":"12","author_id":"42","referenced_tweets":[{"type":"replied_to","id":"1"}],"attachments":{"media_keys":["m3"]}},
          {"id":"13","author_id":"42","referenced_tweets":[{"type":"quoted","id":"2"}],"attachments":{"media_keys":["m4"]}},
          {"id":"14","author_id":"42","referenced_tweets":[{"type":"retweeted","id":"3"}],"attachments":{"media_keys":["m5"]}}],
          "includes":{"media":[{"media_key":f"m{i}","type":"video","variants":[{"content_type":"video/mp4","bit_rate":i,"url":f"https://cdn/{i}.mp4"}]} for i in range(1,6)]},"meta":{}}
    def test_multiple_reply_quote_scope(self):
        got=extract_candidates(self.payload(),"42");self.assertEqual(["m1","m2","m3","m4"],[x.media_id for x in got])
    def test_failed_page_does_not_advance_checkpoint(self):
        class Timeline:
            def pages(self,since):
                yield self_payload
                raise RuntimeError("page failed")
        self_payload=self.payload();self.config=Config(**{**self.config.__dict__,"discovery_enabled":True,"x_user_id":"42"})
        with self.assertRaises(RuntimeError):discover(self.config,self.db,Timeline())
        self.assertIsNone(self.db.discovery("x")["checkpoint"]);self.assertEqual(4,len(self.db.jobs()))

class DeployTests(unittest.TestCase):
    def test_plist_and_sync_are_safe(self):
        root=Path(tempfile.mkdtemp(prefix="space path "));out=root/"agent.plist"
        subprocess.run(["python3","scripts/generate_launch_agent.py","--rclone","/usr/local/bin/rclone","--config",str(root/"rclone.conf"),"--remote","sam-drive:Sam Dailey","--desktop",str(root/"Desktop/Sam Dailey"),"--lock",str(root/"sync.lock"),"--log",str(root/"sync.log"),"--output",str(out)],check=True)
        data=plistlib.loads(out.read_bytes());self.assertEqual(300,data["StartInterval"])
        script=Path("scripts/mac_sync.sh").read_text();self.assertIn(" copy ",script);self.assertNotIn(" sync ",script);self.assertIn("--ignore-existing",script)
        remote=root/"Remote/Sam Dailey/2026-01-01";remote.mkdir(parents=True);(remote/"one.mp4").write_bytes(b"video")
        desktop=root/"Desktop/Sam Dailey";desktop.mkdir(parents=True);(desktop/"keep.mp4").write_bytes(b"keep")
        fake=root/"fake rclone"
        fake.write_text("#!/bin/sh\nwhile [ \"$1\" != copy ]; do shift; done\nshift\nsrc=$1\ndst=$2\ncp -R \"$src/.\" \"$dst/\"\n")
        fake.chmod(0o700)
        subprocess.run(["/bin/sh","scripts/mac_sync.sh",str(fake),str(root/"rclone.conf"),str(root/"Remote/Sam Dailey"),str(desktop),str(root/"lock dir")],check=True)
        self.assertEqual(b"video",(desktop/"2026-01-01/one.mp4").read_bytes());self.assertEqual(b"keep",(desktop/"keep.mp4").read_bytes())

if __name__=="__main__":unittest.main()
