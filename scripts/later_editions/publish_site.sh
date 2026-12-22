#!/bin/bash
# Run ON SPARK from the site folder: publish the stage named in LATEST_STAGE.
# 1. new repo britannica-articles-5 (11th edition pages)  2. britannica-wiki (topic pages)
# Ordinary commits, no force push: roll back with `git revert` in britannica-wiki.
# Repo 4 gets four corrected pages; repos 1-3 are not touched. Deletes nothing on disk.
set -euo pipefail
OWNER=jburnford; ROOT=$PWD; ST=$ROOT/$(cat LATEST_STAGE); H=https://jimclifford.ca
W=$ST/britannica-wiki; A=$ST/britannica-articles-5
export GIT_AUTHOR_NAME="Jim Clifford" GIT_COMMITTER_NAME="Jim Clifford"
export GIT_AUTHOR_EMAIL="$OWNER@users.noreply.github.com" GIT_COMMITTER_EMAIL="$OWNER@users.noreply.github.com"
MSG="$1

Co-Authored-By: Claude Code <noreply@anthropic.com>"

curl -sf $H/britannica-wiki/sitemap-index.xml > $ST/live-sitemap-index.xml
python3 - "$ST" <<'P'
import re, sys
from pathlib import Path
sys.path.insert(0, "scripts")
import make_sitemaps as ms
st = Path(sys.argv[1]); parts = []
for repo in ("britannica-wiki", "britannica-articles-5"):
    urls = list(ms.urls_for(st / repo))
    names = [f"sitemap-{i // ms.CAP + 1}.xml" for i in range(0, len(urls), ms.CAP)] if len(urls) > ms.CAP else ["sitemap.xml"]
    for i, n in enumerate(names):
        ms.write_urlset(st / repo / n, urls[i * ms.CAP:(i + 1) * ms.CAP])
        parts.append(f"{ms.HOST}/{repo}/{n}")
    if len(names) > 1:
        (st / repo / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<sitemap><loc>{ms.HOST}/{repo}/{n}</loc></sitemap>" for n in names) + "</sitemapindex>")
    print(repo, len(urls), "urls")
old = [u for u in re.findall(r"<loc>(.*?)</loc>", (st / "live-sitemap-index.xml").read_text()) if "/britannica-articles-" in u and "-articles-5/" not in u]
(st / "britannica-wiki/sitemap-index.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + "".join(f"<sitemap><loc>{u}</loc></sitemap>" for u in parts[:-1] + old + parts[-1:]) + "</sitemapindex>")
P

echo "== 11th edition pages"
gh repo view $OWNER/britannica-articles-5 >/dev/null 2>&1 || gh repo create $OWNER/britannica-articles-5 --public \
  --description "Encyclopaedia Britannica 11th edition (1910-11): article pages, CC BY-SA 4.0 (companion to britannica-wiki)"
cd $A; [ -d .git ] || git init -q -b main
git remote get-url origin >/dev/null 2>&1 || git remote add origin git@github.com:$OWNER/britannica-articles-5.git
git add -A; git commit -q -m "$MSG" || true; git push -q origin main
gh api -X POST repos/$OWNER/britannica-articles-5/pages -f "source[branch]=main" -f "source[path]=/" >/dev/null 2>&1 || true
for i in $(seq 90); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' $H/britannica-articles-5/a/ED11/ed11v28/1.html)" = 200 ] && break; sleep 20
done
[ "$(curl -s -o /dev/null -w '%{http_code}' $H/britannica-articles-5/a/ED11/ed11v28/1.html)" = 200 ] || { echo "ERROR: 11th pages not live; topic pages NOT published"; exit 1; }
echo "11th edition pages live"

echo "== October Behn/Behring split (repo 4, four pages)"
[ -d $ST/a4.git ] || git clone -q --bare --depth 1 --filter=blob:none git@github.com:$OWNER/britannica-articles-4.git $ST/a4.git
(
  export GIT_DIR=$ST/a4.git GIT_INDEX_FILE=$ST/a4.index
  git read-tree HEAD
  for n in 1070 1719 1720 1721; do
    f=a/EB.16/193696086/$n.html
    git update-index --add --cacheinfo 100644,$(git hash-object -w $ST/build/$f),$f
  done
  t=$(git write-tree)
  if [ "$t" != "$(git rev-parse HEAD^{tree})" ]; then
    c=$(git commit-tree $t -p HEAD -m "Split Behn and Behring (8th edition)

Co-Authored-By: Claude Code <noreply@anthropic.com>"); git push -q origin $c:refs/heads/main; git update-ref HEAD $c; echo "repo 4 updated $c"
  fi
)

echo "== topic pages"
[ -d $ST/wiki.git ] || git clone -q --bare --depth 1 git@github.com:$OWNER/britannica-wiki.git $ST/wiki.git
export GIT_DIR=$ST/wiki.git GIT_WORK_TREE=$W; git config core.bare false
cd $W; echo "previous version: $(git rev-parse HEAD)"; git add -A; git commit -q -m "$MSG" || true; git push -q origin HEAD:main
echo "new version: $(git rev-parse HEAD)"; echo "PUBLISHED"
