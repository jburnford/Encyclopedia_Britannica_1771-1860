#!/bin/bash
# Deploy the static wiki to five GitHub Pages repos.
# Pages FAILS builds when a published site exceeds ~1GB; Pagefind adds ~0.8x
# the HTML it indexes, so article text is split four ways (~450MB HTML max
# per repo). Edition→repo mapping must match SITE_ARTICLES in build_wiki.py.
# Prereqs: `python3 scripts/build_wiki.py --deploy` has produced wiki/ with
# absolute cross-links; gh authenticated; node available for pagefind.
# Idempotent-ish: re-running force-pushes fresh snapshots.
set -euo pipefail
cd "$(dirname "$0")/.."
USER=jburnford
STAGE=wiki-deploy
G1="EB.1 EB.4 EB.5 EB.7"
G2="EB.10 EB.11"
G3="EB.9 EB.12"
G4="EB.15 EB.16"
ART_REPOS="britannica-articles-1 britannica-articles-2 britannica-articles-3 britannica-articles-4"
ALL_REPOS="britannica-wiki $ART_REPOS"

echo "== staging split =="
rm -rf "$STAGE"
mkdir -p "$STAGE/britannica-wiki"
for d in $ART_REPOS; do mkdir -p "$STAGE/$d/a"; done
mv wiki/index.html wiki/about.html wiki/style.css wiki/l wiki/ix \
   wiki/map.html wiki/places.json wiki/topics.json wiki/fonts \
   "$STAGE/britannica-wiki/"
for eb in $G1; do mv "wiki/a/$eb" "$STAGE/britannica-articles-1/a/"; done
for eb in $G2; do mv "wiki/a/$eb" "$STAGE/britannica-articles-2/a/"; done
for eb in $G3; do mv "wiki/a/$eb" "$STAGE/britannica-articles-3/a/"; done
for eb in $G4; do mv "wiki/a/$eb" "$STAGE/britannica-articles-4/a/"; done
for d in $ART_REPOS; do
  cp "$STAGE/britannica-wiki/style.css" "$STAGE/$d/"
  cat > "$STAGE/$d/index.html" <<EOF
<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=https://jimclifford.ca/britannica-wiki/">
EOF
done
for d in $ALL_REPOS; do touch "$STAGE/$d/.nojekyll"; done

echo "== pagefind per repo =="
for d in $ALL_REPOS; do
  echo "-- pagefind: $d"
  npx --yes pagefind --site "$STAGE/$d" 2>&1 | tail -2
done

echo "== sitemaps =="
python3 scripts/make_sitemaps.py

echo "== site sizes (Pages fails >1GB) =="
du -sh --exclude=.git "$STAGE"/*

echo "== create repos + push =="
DESC_W="Encyclopaedia Britannica 1771-1860: topic lineages across ten editions (NLS corpus)"
DESC_A="Encyclopaedia Britannica 1771-1860: full article text (companion to britannica-wiki)"
for d in $ALL_REPOS; do
  case $d in britannica-wiki) DESC="$DESC_W";; *) DESC="$DESC_A";; esac
  gh repo view "$USER/$d" >/dev/null 2>&1 || gh repo create "$USER/$d" --public --description "$DESC"
  (
    cd "$STAGE/$d"
    git init -q -b main
    git add -A
    git commit -q -m "Publish static wiki ($(date +%Y-%m-%d))"
    git remote add origin "git@github.com:$USER/$d.git" 2>/dev/null || true
    git push -q -f origin main
  )
  echo "-- pushed: $d"
  gh api -X POST "repos/$USER/$d/pages" -f "source[branch]=main" -f "source[path]=/" >/dev/null 2>&1 \
    || gh api -X PUT "repos/$USER/$d/pages" -f "source[branch]=main" -f "source[path]=/" >/dev/null 2>&1 \
    || echo "   (pages already configured or API call failed — check repo settings)"
done
echo "== done. allow a few minutes for Pages builds; verify with: =="
echo "   gh api repos/$USER/<repo>/pages/builds/latest --jq .status"
