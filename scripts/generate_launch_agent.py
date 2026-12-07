#!/usr/bin/env python3
import argparse, plistlib
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument("--rclone",required=True);p.add_argument("--config",required=True);p.add_argument("--remote",required=True);p.add_argument("--desktop",required=True);p.add_argument("--lock",required=True);p.add_argument("--log",required=True);p.add_argument("--output",required=True);a=p.parse_args()
    script=Path(__file__).resolve().parent/"mac_sync.sh"
    data={"Label":"com.samdailey.archive-sync","ProgramArguments":["/bin/sh",str(script),a.rclone,a.config,a.remote,a.desktop,a.lock],"RunAtLoad":True,"StartInterval":300,"ProcessType":"Background","StandardOutPath":a.log,"StandardErrorPath":a.log}
    out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(plistlib.dumps(data,sort_keys=True))
if __name__=="__main__":main()
