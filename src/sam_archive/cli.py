from __future__ import annotations

import argparse, json, logging, os, shutil, subprocess, sys, tempfile
from pathlib import Path
from .config import Config
from .db import Database
from .worker import file_source_key, poll

def enqueue(config, source, post_id=None, media_id=None):
    config.ensure_dirs(); db=Database(config.database)
    try:
        if source.startswith(("http://","https://")):
            import hashlib
            key="url:"+hashlib.sha256(source.encode()).hexdigest(); kind="url"
        else:
            path=Path(source).resolve()
            if not path.is_file(): raise FileNotFoundError(path)
            key=file_source_key(path); kind="file"; source=str(path)
        print(db.enqueue(key,kind,source,post_id,media_id))
    finally: db.close()

def demo(keep=None):
    root=Path(keep).resolve() if keep else Path(tempfile.mkdtemp(prefix="sam-archive-demo-"))
    inbox=root/"Phone Inbox"; archive=root/"Cloud Archive"; desktop=root/"Desktop"; inbox.mkdir(parents=True,exist_ok=True)
    clip=inbox/"demo clip.mp4"
    subprocess.run(["ffmpeg","-y","-f","lavfi","-i","testsrc=size=160x90:rate=12","-t","1","-pix_fmt","yuv420p",str(clip)],capture_output=True,check=True)
    cfg=root/"config.toml"
    cfg.write_text(f'inbox = "{inbox}"\nspool = "{root / "Private Spool"}"\ndatabase = "{root / "state/archive.sqlite3"}"\nstorage_kind = "local"\narchive_dir = "{archive}"\n')
    config=Config.load(cfg); first=poll(config,False); second=poll(config,False)
    shutil.copytree(archive,desktop,dirs_exist_ok=True)
    videos=list(archive.rglob("*.mp4")); subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=codec_name","-of","default=nw=1",str(videos[0])],check=True)
    result={"root":str(root),"archive_path":str(videos[0].relative_to(archive)),"archived_copies":len(videos),"first_completed":sum(x["state"]=="completed" for x in first),"second_new_jobs":len(second)}
    print(json.dumps(result,indent=2))

def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    p=argparse.ArgumentParser(prog="sam-archive"); sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("enqueue");q.add_argument("--config",required=True,type=Path);q.add_argument("source");q.add_argument("--post-id");q.add_argument("--media-id")
    q=sub.add_parser("poll");q.add_argument("--config",required=True,type=Path);q.add_argument("--no-remote-inbox",action="store_true")
    q=sub.add_parser("demo");q.add_argument("--keep")
    args=p.parse_args(argv)
    if args.command=="enqueue":enqueue(Config.load(args.config),args.source,args.post_id,args.media_id)
    elif args.command=="poll":print(json.dumps(poll(Config.load(args.config),not args.no_remote_inbox),indent=2,default=str))
    else:demo(args.keep)

if __name__=="__main__": main()
