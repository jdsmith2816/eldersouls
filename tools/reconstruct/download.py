"""Download every archive audit.py marked exact or substitute.

Nexus files: v1 download_link API with the OAuth token Wabbajack 4 already stores
(decrypted through `wabbajack-cli decrypt`; never written to the repo or printed).
The CLI's own download-url verb calls users/validate on every launch and gets 429s,
so it is not used. HTTP files: plain GET.

Resumable: results go to downloads.json keyed by the original archive hash; entries
with ok=true are skipped on the next run.

usage: python download.py [--workers N] [--retry-failed]
"""
import argparse
import errno
import base64
import contextlib
import json
import msvcrt
import os
import re
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
import xxhash

from paths import DOWNLOADS, STATE_DIR, local_path
MANIFEST = STATE_DIR / "downloads.json"
API = "https://api.nexusmods.com/v1"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
lock = threading.Lock()


REFRESH_MARGIN = 300


@contextlib.contextmanager
def refresh_lock(cli):
    """Serialize decrypt-refresh-encrypt with every process sharing Wabbajack's token store: the refresh token
    rotates on use, so two concurrent refreshes would leave the store holding a dead one."""
    with open(cli.parent / "nexus-oauth-refresh.lock", "a+b") as f:
        while True:
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as e:
                if e.errno not in (errno.EACCES, errno.EDEADLK):
                    raise
                time.sleep(0.5)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def nexus_token():
    cli = local_path("wabbajack") / "cli" / "wabbajack-cli.exe"
    with refresh_lock(cli), tempfile.TemporaryDirectory(prefix="wj-nexus-") as tmp:
        out = Path(tmp) / "oauth.json"
        subprocess.run([str(cli), "decrypt", "-n", "nexus-oauth-info", "-o", str(out)],
                       capture_output=True, cwd=cli.parent, check=True)
        data = json.loads(out.read_text())
        oauth = data["oauth"]
        received_at = oauth["_received_at"] / 10_000_000 - 11644473600
        if time.time() >= received_at + oauth["expires_in"] - REFRESH_MARGIN:
            reply = requests.post("https://users.nexusmods.com/oauth/token", data={
                "grant_type": "refresh_token",
                "refresh_token": oauth["refresh_token"],
                "client_id": "wabbajack",
            }, timeout=60)
            reply.raise_for_status()
            refreshed = reply.json()
            for key in ("access_token", "refresh_token", "expires_in"):
                oauth[key] = refreshed[key]
            oauth["_received_at"] = int((time.time() + 11644473600) * 10_000_000)
            if "created_at" in oauth:
                oauth["created_at"] = refreshed["created_at"]
            out.write_text(json.dumps(data), encoding="utf-8")
            subprocess.run([str(cli), "encrypt", "-n", "nexus-oauth-info", "-i", str(out)],
                           capture_output=True, cwd=cli.parent, check=True)
        return oauth["access_token"]


def wj_hash_and_size(path):
    h = xxhash.xxh64()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return base64.b64encode(h.intdigest().to_bytes(8, "little")).decode()


def safe(name):
    return re.sub(r'[<>:"/\\|?*]', "_", name)


def plan(row):
    """(kind, game, mod_id, file_id or url, filename, exact)"""
    if row["status"] == "exact" and row["source"] == "NexusDownloader":
        return "nexus", row["game"], row["mod_id"], row["file_id"], safe(row["name"]), True
    if row["status"] == "exact" and row["source"] == "HttpDownloader":
        return "http", None, None, row["url"], safe(row["name"]), True
    if row["status"] == "substitute":
        return "nexus", row["game"], row["mod_id"], row["sub"]["file_id"], safe(row["sub"]["file_name"]), False
    return None


class Nexus:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {nexus_token()}",
                               "Application-Name": "Wabbajack", "Application-Version": "4.3.2.2"})

    def link(self, game, mod, fid):
        domain = {"SkyrimSpecialEdition": "skyrimspecialedition", "Skyrim": "skyrim"}[game]
        for attempt in range(6):
            r = self.s.get(f"{API}/games/{domain}/mods/{mod}/files/{fid}/download_link.json", timeout=60)
            if r.status_code == 429:
                time.sleep(30 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise RuntimeError(f"download_link {r.status_code}: {r.text[:200]}")
            remaining = r.headers.get("x-rl-hourly-remaining")
            if remaining is not None and int(remaining) < 50:
                time.sleep(60)
            return r.json()[0]["URI"]
        raise RuntimeError("download_link 429 after retries")


def fetch(url, out, headers=None):
    part = out.with_suffix(out.suffix + ".part")
    with requests.get(url, stream=True, timeout=120, headers={"User-Agent": UA, **(headers or {})}) as r:
        r.raise_for_status()
        with open(part, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    os.replace(part, out)


def run(nexus, row, kind, game, mod, target, fname, exact):
    out = DOWNLOADS / fname
    try:
        url = nexus.link(game, mod, target) if kind == "nexus" else target
        fetch(url, out)
        got = wj_hash_and_size(out)
        return {"ok": True, "file": fname, "hash": got, "exact": exact, "hash_matches": got == row["hash"]}
    except Exception as e:
        return {"ok": False, "file": fname, "error": f"{type(e).__name__}: {e}"[:300]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    rows = json.loads((STATE_DIR / "audit.json").read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    todo = [(r, *p) for r in rows if (p := plan(r)) and not manifest.get(r["hash"], {}).get("ok")]
    todo.sort(key=lambda t: t[0]["size"])
    total = len(todo)
    print(f"{total} downloads pending, {sum(t[0]['size'] for t in todo) / 1e9:.1f} GB", flush=True)
    nexus = Nexus()
    failures = 0
    start = time.time()
    done_bytes = 0
    with ThreadPoolExecutor(args.workers) as pool:
        futs = {pool.submit(run, nexus, *t): t[0] for t in todo}
        for n, f in enumerate(as_completed(futs), 1):
            row = futs[f]
            res = f.result()
            with lock:
                manifest[row["hash"]] = res
                MANIFEST.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
            if not res["ok"]:
                failures += 1
                print(f"FAIL {n}/{total} {res['file']}: {res['error']}", flush=True)
            else:
                done_bytes += row["size"]
                if res["exact"] and not res["hash_matches"]:
                    print(f"HASHDIFF {n}/{total} {res['file']}", flush=True)
                if n % 50 == 0:
                    rate = done_bytes / 1e6 / (time.time() - start)
                    print(f"ok {n}/{total}  {done_bytes / 1e9:.1f} GB  {rate:.0f} MB/s", flush=True)
    print(f"done: {total - failures} ok, {failures} failed", flush=True)


if __name__ == "__main__":
    main()
