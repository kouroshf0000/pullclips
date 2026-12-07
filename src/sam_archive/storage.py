from __future__ import annotations

import json, os, shutil, subprocess
from pathlib import Path
from .media import sha256

class ConflictError(RuntimeError): pass
class StorageError(RuntimeError): pass

class LocalStorage:
    def __init__(self, root: Path): self.root = root
    def probe(self, key: str):
        p = self.root / key
        return None if not p.exists() else {"size":p.stat().st_size,"sha256":sha256(p)}
    def upload(self, source: Path, key: str, expected_sha: str):
        target = self.root / key
        existing = self.probe(key)
        if existing:
            if existing["size"] == source.stat().st_size and existing["sha256"] == expected_sha: return "existing"
            raise ConflictError(f"different content already exists at {key}")
        target.parent.mkdir(parents=True,exist_ok=True)
        temp = target.with_name(target.name + ".partial")
        shutil.copy2(source,temp)
        os.replace(temp,target)
        return "uploaded"

class RcloneStorage:
    def __init__(self, executable, remote, config: Path, timeout=1800):
        self.executable,self.remote,self.config,self.timeout=executable,remote,config,timeout
    def _run(self,args):
        env = {**os.environ,"RCLONE_CONFIG_PASS":""}
        result=subprocess.run([self.executable,"--config",str(self.config),*args],capture_output=True,text=True,timeout=self.timeout,env=env,check=False)
        if result.returncode: raise StorageError(result.stderr.strip()[-1500:])
        return result.stdout
    def probe(self,key):
        try: out=self._run(["lsjson",f"{self.remote}:{key}","--files-only","--no-modtime"])
        except StorageError as exc:
            message=str(exc).lower()
            if "not found" in message or "directory not found" in message: return None
            raise
        rows=json.loads(out or "[]")
        if not rows:return None
        return {"size":int(rows[0]["Size"]),"hashes":rows[0].get("Hashes",{})}
    def upload(self,source,key,expected_sha):
        existing=self.probe(key)
        if existing:
            remote_sha=(existing.get("hashes") or {}).get("SHA-256")
            if existing["size"]==source.stat().st_size and (not remote_sha or remote_sha.lower()==expected_sha.lower()): return "existing"
            raise ConflictError(f"different content already exists at {key}")
        parent,name=key.rsplit("/",1)
        self._run(["copyto",str(source),f"{self.remote}:{parent}/{name}","--immutable","--retries","3","--low-level-retries","5"])
        verified=self.probe(key)
        if not verified or verified["size"] != source.stat().st_size: raise StorageError("upload verification failed")
        return "uploaded"
