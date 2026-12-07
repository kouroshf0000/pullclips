"""Outbound queue handoff and restricted direct MP4 transport."""

import json
import logging
import os
import re
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def media_url(url):
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.netloc == "video.twimg.com"
            and parts.path.endswith(".mp4"))


def download(url, work, timeout, budget):
    if not media_url(url):
        raise ValueError("Unexpected webhook media origin or format")
    if budget <= 0:
        raise RuntimeError("Spool capacity exhausted")
    target = work / "webhook.mp4"
    partial = target.with_suffix(".partial")
    deadline = time.monotonic() + timeout
    try:
        with build_opener(NoRedirect()).open(url, timeout=min(timeout, 30)) as response:
            if response.status != 200:
                raise RuntimeError("Media unavailable")
            with partial.open("wb") as output:
                remaining = budget
                while chunk := response.read1(65536):
                    remaining -= len(chunk)
                    if remaining < 0 or time.monotonic() > deadline:
                        raise RuntimeError("Media transfer exceeded limits")
                    output.write(chunk)
        partial.replace(target)
        return target
    finally:
        partial.unlink(missing_ok=True)


def handoff(db, rpc):
    for event in rpc():
        post = event["post_id"]
        if not re.fullmatch(r"[0-9]{1,24}", post):
            raise ValueError("Invalid queued post identity")
        for clip in event["clips"]:
            media, url = clip["media_id"], clip["url"]
            if not media or not re.fullmatch(r"7_[0-9]{1,24}", media) or not url or not media_url(url):
                logging.warning("Webhook media needs manual follow-up for X post %s", post)
                continue
            db.enqueue(f"x:{post}:{media}", "webhook_mp4", url, post, media,
                       caption=clip.get("caption"), published_at=clip.get("published_at"),
                       source_url=f"https://x.com/SamDailey/status/{post}")
        rpc(event["event_id"])
        logging.info("Webhook handoff complete for X post %s", post)


def pull(db):
    base = os.environ.get("SAM_QUEUE_URL", "")
    key = os.environ.get("SAM_QUEUE_PUBLIC_KEY")
    token = os.environ.get("SAM_QUEUE_TOKEN")
    if not re.fullmatch(r"https://[a-z0-9]+\.supabase\.co", base) or not key or not token:
        raise ValueError("Missing or invalid queue configuration")

    def rpc(delivered=None):
        request = Request(base + "/rest/v1/rpc/sam_queue",
                          data=json.dumps({"token": token, "delivered": delivered}).encode(),
                          headers={"apikey": key, "Content-Type": "application/json"})
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            return json.load(response) if delivered is None else None

    handoff(db, rpc)
