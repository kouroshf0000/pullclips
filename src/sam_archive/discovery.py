from __future__ import annotations

import json, time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

@dataclass(frozen=True)
class Candidate:
    post_id: str
    media_id: str
    url: str

def extract_candidates(payload: dict, author_id: str) -> list[Candidate]:
    media={m["media_key"]:m for m in payload.get("includes",{}).get("media",[])}
    out=[]
    for tweet in payload.get("data",[]):
        if tweet.get("author_id") != author_id: continue
        refs=tweet.get("referenced_tweets",[])
        if any(r.get("type")=="retweeted" for r in refs): continue
        keys=tweet.get("attachments",{}).get("media_keys",[])
        for key in keys:
            item=media.get(key,{})
            if item.get("type") != "video": continue
            variants=item.get("variants",[])
            mp4=[v for v in variants if v.get("content_type")=="video/mp4" and v.get("url")]
            if not mp4: continue
            chosen=max(mp4,key=lambda v:v.get("bit_rate",0))
            out.append(Candidate(tweet["id"],key,chosen["url"]))
    return out

class XTimeline:
    def __init__(self,bearer,user_id,base="https://api.x.com/2",sleep=time.sleep):
        self.bearer,self.user_id,self.base,self.sleep=bearer,user_id,base.rstrip("/"),sleep
    def pages(self,since_id=None,max_pages=20):
        token=None
        for attempt_page in range(max_pages):
            params={"max_results":"100","expansions":"attachments.media_keys","tweet.fields":"author_id,referenced_tweets,attachments,created_at","media.fields":"media_key,type,variants"}
            if since_id:params["since_id"]=since_id
            if token:params["pagination_token"]=token
            req=Request(f"{self.base}/users/{self.user_id}/tweets?{urlencode(params)}",headers={"Authorization":f"Bearer {self.bearer}"})
            for attempt in range(4):
                try:
                    with urlopen(req,timeout=30) as response: payload=json.load(response)
                    break
                except HTTPError as exc:
                    if exc.code not in (429,500,502,503,504) or attempt==3: raise
                    self.sleep(min(60,2**attempt))
            yield payload
            token=payload.get("meta",{}).get("next_token")
            if not token:return
        raise RuntimeError("discovery page bound reached before pagination completed")

def discover(config,db,timeline):
    if not config.discovery_enabled: return []
    state=db.discovery("x")
    since=state["checkpoint"] if state else None
    candidates=[]; newest=since
    try:
        for page in timeline.pages(since):
            page_candidates=extract_candidates(page,config.x_user_id)
            for c in page_candidates:
                db.enqueue(f"x:{c.post_id}:{c.media_id}","url",c.url,c.post_id,c.media_id)
            candidates.extend(page_candidates)
            ids=[x.get("id") for x in page.get("data",[]) if x.get("id")]
            if ids:newest=max((([newest] if newest else []) + ids),key=int)
        if newest: db.discovery_success("x",newest)
        return candidates
    except Exception as exc:
        db.discovery_error("x",f"{type(exc).__name__}: {exc}")
        raise
