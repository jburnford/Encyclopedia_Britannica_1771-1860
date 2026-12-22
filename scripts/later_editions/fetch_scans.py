#!/usr/bin/env python3
"""Fetch Britannica 9th/10th/11th scans and transcriptions. Safe to re-run:
finished files are skipped, partial (.part) files resume. Status: status.tsv"""
import hashlib, json, os, re, subprocess, sys, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK = threading.Lock()
def log(*a):
    with LOCK: print(time.strftime("%F %T"), *a, flush=True)
def status(state, path, note=""):
    with LOCK, open(f"{ROOT}/_download/status.tsv", "a") as f:
        f.write(f"{time.strftime('%FT%T')}\t{state}\t{path}\t{note}\n")
B = "https://britannica11.org/"
HF = "https://huggingface.co/datasets/britannica11/eb1911/resolve/main/"
GH = "https://github.com/TU-plogan/kp-editions/raw/refs/heads/main/eb09/ZIP/"
jobs = []   # (url, relative path, size, algo, digest)
def text_jobs():
    man = json.load(urllib.request.urlopen(HF + "manifest.json", timeout=60))
    for f in man["files"]:
        jobs.append((HF + f["name"], "ed11/text_britannica11/" + f["name"], f["bytes"], "sha256", f["sha256"]))
    jobs.append((HF + "manifest.json", "ed11/text_britannica11/manifest.json", None, None, None))
    page = urllib.request.urlopen(urllib.request.Request(B + "download.html", headers={"User-Agent": "curl/8"}), timeout=60).read().decode()
    for h in sorted(set(re.findall(r'href="([^"]+\.(?:tar\.gz|tgz|zip))"', page))):
        u = urllib.parse.urljoin(B, h)
        jobs.append((u, "ed11/text_britannica11/" + u.rsplit("/", 1)[1], None, None, None))
    for p in ("TXT/eb09_a-z_TXT.zip", "XML/eb09_a-h_XML.zip", "XML/eb09_i-z_XML.zip"):
        jobs.append((GH + p, "ed09/text_temple/" + p.split("/")[1], None, None, None))
def ia_jobs():
    items = [("ed09/scans_nls", "encyclopaedia-britannica-9ed-1875")]  # 9 and 11 first, 10 last
    t = {3, 5, 6, 7, 8, 9, 11, 12, 13}
    for n in range(1, 30):
        items.append(("ed11/scans_ia", "encyclopdiabri20chis" if n == 20 else
                      f"encyclopaediabri{'t' if n in t else ''}{n:02d}chisrich"))
    items.append(("ed10/scans_nls", "encyclopaedia-britannica-10ed-1903"))
    for sub, i in items:
        r = {}
        for k in range(6):
            try:
                r = json.load(urllib.request.urlopen(f"https://archive.org/metadata/{i}", timeout=90))
                if r.get("files"): break
            except Exception as e: log("metadata retry", i, e)
            time.sleep(15 * (k + 1))
        base = f"{sub}/{i}"
        if not r.get("files"):
            status("FAILED", base, "no metadata"); log("NO METADATA", i); continue
        os.makedirs(f"{ROOT}/{base}", exist_ok=True)
        json.dump(r, open(f"{ROOT}/{base}/_ia_metadata.json", "w"))
        fs = [f for f in r["files"] if f["name"].endswith(("_jp2.zip", "_scandata.xml", "_djvu.txt", ".pdf"))]
        if sub == "ed11/scans_ia":   # processed page images only; skip raw/black-and-white duplicates
            fs = [f for f in fs if f["name"] in (f"{i}_jp2.zip", f"{i}_scandata.xml", f"{i}_djvu.txt")]
        if not any(f["name"].endswith("_jp2.zip") for f in fs):
            status("WARN", base, "no jp2 zip"); log("NO JP2", i)
        for f in fs:
            jobs.append((f"https://archive.org/download/{i}/" + urllib.parse.quote(f["name"]),
                         f"{base}/{f['name']}", int(f.get("size", 0)) or None, "md5", f.get("md5")))
def digest(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        while b := f.read(1 << 22): h.update(b)
    return h.hexdigest()
def set_aside(path):
    """Never delete: move a bad partial out of the way so a fresh one can start."""
    os.rename(path, f"{path}.bad-{time.strftime('%Y%m%dT%H%M%S')}")
def fetch(job):
    url, rel, size, algo, want = job
    dst = f"{ROOT}/{rel}"; part = dst + ".part"
    try:
        if os.path.exists(dst): return True
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        for k in range(8):
            rc = subprocess.run(["curl", "-sSfL", "-C", "-", "--connect-timeout", "30", "--speed-limit", "1000",
                                 "--speed-time", "120", "-o", part, url]).returncode
            have = os.path.getsize(part) if os.path.exists(part) else 0
            if have and (have == size if size else rc == 0):
                if want and digest(part, algo) != want:
                    log("checksum mismatch, refetching", rel); set_aside(part); continue
                if rel.endswith(".gz") and not want and subprocess.run(["gzip", "-t", part]).returncode:
                    log("bad gzip, refetching", rel); set_aside(part); continue
                os.rename(part, dst)
                status("OK", rel, "verified" if want else "no checksum"); log("OK", rel, have); return True
            if size and have > size: set_aside(part)
            log("retry", k + 1, rel, "rc", rc, have); time.sleep(20 * (k + 1))
    except Exception as e: log("ERROR", rel, repr(e))
    status("FAILED", rel, url); log("FAILED", rel); return False
if __name__ == "__main__":
    try: text_jobs()
    except Exception as e: status("FAILED", "text listing", repr(e)); log("text listing", repr(e))
    ia_jobs()
    log("files", len(jobs), "known GB", round(sum(j[2] or 0 for j in jobs) / 1e9, 1))
    json.dump(jobs, open(f"{ROOT}/_download/jobs.json", "w"), indent=0)
    with ThreadPoolExecutor(3) as ex: res = list(ex.map(fetch, jobs))
    log("DONE ok", sum(res), "failed", len(res) - sum(res)); sys.exit(not all(res))
