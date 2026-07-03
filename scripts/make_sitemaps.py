#!/usr/bin/env python3
"""Emit sitemaps for the staged deploy repos.

Each repo gets sitemap.xml at its root — a plain urlset when it fits in one
file, else a sitemap index pointing at sitemap-N.xml parts (50k URLs per
part, the protocol cap). URLs use the canonical custom domain. Run after
staging, before push:  python3 scripts/make_sitemaps.py
"""
import gzip
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "wiki-deploy"
HOST = "https://jimclifford.ca"
CAP = 50000
REPOS = ["britannica-wiki", "britannica-articles-1", "britannica-articles-2",
         "britannica-articles-3", "britannica-articles-4"]


def urls_for(repo_dir):
    for p in sorted(repo_dir.rglob("*.html")):
        rel = p.relative_to(repo_dir).as_posix()
        if rel.startswith("pagefind/"):
            continue
        yield f"{HOST}/{repo_dir.name}/{rel}"


def write_urlset(path, urls):
    body = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    + body + "</urlset>")


def main():
    for repo in REPOS:
        rd = STAGE / repo
        if not rd.is_dir():
            print(f"skip (not staged): {repo}")
            continue
        urls = list(urls_for(rd))
        # drop stale parts from earlier runs
        for old in rd.glob("sitemap*.xml"):
            old.unlink()
        if len(urls) <= CAP:
            write_urlset(rd / "sitemap.xml", urls)
            parts = 1
        else:
            names = []
            for i in range(0, len(urls), CAP):
                name = f"sitemap-{i // CAP + 1}.xml"
                write_urlset(rd / name, urls[i:i + CAP])
                names.append(name)
            (rd / "sitemap.xml").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + "".join(f"<sitemap><loc>{HOST}/{repo}/{n}</loc></sitemap>"
                          for n in names)
                + "</sitemapindex>")
            parts = len(names)
        print(f"{repo}: {len(urls):,} urls, {parts} file(s)")
    print("\nSubmit in Google Search Console (or root robots.txt Sitemap: lines):")
    for repo in REPOS:
        print(f"  {HOST}/{repo}/sitemap.xml")


if __name__ == "__main__":
    main()
