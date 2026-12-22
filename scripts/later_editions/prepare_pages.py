#!/usr/bin/env python3
"""Turn Internet Archive page zips (JP2) into the layout chandra_volume.py reads.

Writes <out>/<identifier>/image/NNNN.jpg (scan order), pages_map.json (JPEG -> original
file), READY, and <out>/volumes.jsonl. Runs on spark; re-run to pick up new downloads.

Codes are ED9 and ED11: EB.9 and EB.11 already mean the 4th and 6th editions.
"""
import io
import json
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = None
MAXPX = 6_200_000      # just under the OCR model's 6,291,456 pixel limit


def volumes(root):
    for z in sorted((root / "ed09/scans_nls").glob("*/*_jp2.zip")):
        m = re.match(r"(?:Vol (\d+)|(Index)) ?(?:\((.*?)\))? ?(\d+)", z.name)
        v = 25 if m[2] else int(m[1])
        yield dict(identifier=f"ed09v{v:02d}", eb_code="ED9", volume_num=v, alpha_range=m[3] or "Index",
                   title=f"Encyclopaedia Britannica, 9th edition, volume {v}, {m[3] or 'Index'}",
                   nls_id=m[4], source_zip=str(z))
    for d in sorted((root / "ed11/scans_ia").glob("*")):
        z = d / f"{d.name}_jp2.zip"
        if z.exists():
            v = int(re.search(r"(\d\d)", d.name)[1])
            yield dict(identifier=f"ed11v{v:02d}", eb_code="ED11", volume_num=v, alpha_range=None,
                       title=f"Encyclopaedia Britannica, 11th edition, volume {v}",
                       ia_id=d.name, source_zip=str(z))


def convert(a):
    zp, name, dst = a
    if Path(dst).exists():
        return
    im = Image.open(io.BytesIO(zipfile.ZipFile(zp).read(name))).convert("RGB")
    k = (MAXPX / (im.width * im.height)) ** 0.5
    if k < 1:
        im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    tmp = dst + ".tmp"
    im.save(tmp, "JPEG", quality=90)
    Path(tmp).rename(dst)


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    with ProcessPoolExecutor(12) as ex:
        for v in volumes(root):
            d = out / v["identifier"]
            if not (d / "READY").exists():
                (d / "image").mkdir(parents=True, exist_ok=True)
                names = sorted(n for n in zipfile.ZipFile(v["source_zip"]).namelist() if n.lower().endswith(".jp2"))
                jobs = [(v["source_zip"], n, str(d / "image" / f"{i:04d}.jpg")) for i, n in enumerate(names, 1)]
                list(ex.map(convert, jobs, chunksize=4))
                (d / "pages_map.json").write_text(json.dumps({Path(j[2]).name: j[1] for j in jobs}, indent=0))
                (d / "volume.json").write_text(json.dumps({**v, "n_pages": len(names)}, ensure_ascii=False))
                (d / "READY").touch()
                print(v["identifier"], len(names), flush=True)
    recs = [json.loads(p.read_text()) for p in sorted(out.glob("*/volume.json"))]
    base = "/project/def-jic823/britannica_later/pages/"
    with open(out / "volumes.jsonl", "w") as f:
        for r in recs:
            f.write(json.dumps({**r, "volume_dir": base + r["identifier"]}, ensure_ascii=False) + "\n")
    print("ready", len(recs), "volumes", sum(r["n_pages"] for r in recs), "pages", flush=True)


if __name__ == "__main__":
    main()
