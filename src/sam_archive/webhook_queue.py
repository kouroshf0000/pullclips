"""Outbound queue handoff and restricted direct MP4 transport."""

import json
import logging
import os
import re
import ssl
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def verified_opener():
    # python.org builds can lack their default CA bundle on macOS.
    fallback = (sys.platform == "darwin" and not ssl.get_default_verify_paths().cafile)
    context = ssl.create_default_context(cafile="/etc/ssl/cert.pem" if fallback else None)
    return build_opener(NoRedirect(), HTTPSHandler(context=context))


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
    try:
        result = subprocess.run([
            "curl", "--disable", "--silent", "--fail", "--proto", "=https",
            "--max-time", str(timeout), "--connect-timeout", "20",
            "--max-filesize", str(budget), "--output", str(partial),
            "--write-out", "%{http_code}", "--url", url,
        ], capture_output=True, text=True, timeout=timeout + 5)
        if result.returncode or result.stdout != "200":
            raise RuntimeError(f"Media transfer failed (curl {result.returncode}, HTTP {result.stdout})")
        if partial.stat().st_size > budget:
            raise RuntimeError("Media transfer exceeded spool capacity")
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


def pull(db, credentials=None):
    saved = {}
    if credentials is not None and credentials.exists():
        if credentials.stat().st_mode & 0o077:
            raise ValueError("Queue credentials must be owner-only")
        saved = json.loads(credentials.read_text(encoding="utf-8"))
    base = os.environ.get("SAM_QUEUE_URL") or saved.get("url", "")
    key = os.environ.get("SAM_QUEUE_PUBLIC_KEY") or saved.get("public_key")
    token = os.environ.get("SAM_QUEUE_TOKEN") or saved.get("token")
    if not re.fullmatch(r"https://[a-z0-9]+\.supabase\.co", base) or not key or not token:
        raise ValueError("Missing or invalid queue configuration")

    def rpc(delivered=None):
        request = Request(base + "/rest/v1/rpc/sam_queue",
                          data=json.dumps({"token": token, "delivered": delivered}).encode(),
                          headers={"apikey": key, "Content-Type": "application/json"})
        with verified_opener().open(request, timeout=10) as response:
            return json.load(response) if delivered is None else None

    handoff(db, rpc)
