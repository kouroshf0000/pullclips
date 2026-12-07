import json
import shutil
from datetime import datetime, timezone
from unittest.mock import patch

from test_archive import Base, make_video
from sam_archive.webhook_queue import handoff, media_url, pull
from sam_archive.worker import process_one


class WebhookQueueTests(Base):
    def test_ack_failure_replays_without_duplicate_and_archives(self):
        clip = self.root / "fixture.mp4"
        make_video(clip)
        event = {"event_id": "stable", "post_id": "123", "clips": [
            {"media_id": "7_456", "url": "https://video.twimg.com/test.mp4", "caption": "A & B\n🏀"}
        ]}

        def broken_ack(delivered=None):
            if delivered:
                raise ConnectionError
            return [event]

        with self.assertRaises(ConnectionError):
            handoff(self.db, broken_ack)
        acknowledgments = []
        handoff(self.db, lambda delivered=None: acknowledgments.append(delivered) if delivered else [event])
        self.assertEqual(["stable"], acknowledgments)
        self.assertEqual(1, len(self.db.jobs()))

        def fixture_download(url, work, timeout, budget):
            return shutil.copyfile(clip, work / "webhook.mp4")

        with patch("sam_archive.webhook_queue.download", side_effect=fixture_download):
            job = process_one(self.config, self.db, now=datetime(2026, 1, 2, 4, 59, tzinfo=timezone.utc))
        self.assertEqual("completed", job["state"])
        self.assertTrue((self.config.archive_dir / "Sam Dailey/2026-01-01/123_7_456.mp4").is_file())
        metadata = self.config.archive_dir / "Sam Dailey/2026-01-01/123_7_456.mp4.clip.json"
        self.assertEqual("A & B\n🏀", json.loads(metadata.read_text())["caption"])

    def test_missing_credentials_and_media_origin(self):
        with patch.dict("os.environ", {}, clear=True), self.assertRaises(ValueError):
            pull(self.db)
        self.assertFalse(media_url("https://video.twimg.com.evil.example/a.mp4"))
        self.assertFalse(media_url("http://video.twimg.com/a.mp4"))
