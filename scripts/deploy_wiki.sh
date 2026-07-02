#!/bin/bash
# Deploy the static wiki to three GitHub Pages repos.
# Prereqs: `python3 scripts/build_wiki.py --deploy` has produced wiki/ with
# absolute cross-links; gh authenticated; node available for pagefind.
# Idempotent-ish: re-running force-pushes fresh snapshots.
set -euo pipefail
cd "$(dirname "$0")/.."
USER=jburnford
STAGE=wiki-deploy
G1="EB.1 EB.4 EB.5 EB.7 EB.9"
G2="EB.10 EB.11 EB.12 EB.15 EB.16"

echo "== staging split =="
rm -rf "$STAGE"
mkdir -p "$STAGE/britannica-wiki" "$STAGE/britannica-articles-1/a" "$STAGE/britannica-articles-2/a"
mv wiki/index.html wiki/style.css wiki/l wiki/ix "$STAGE/britannica-wiki/"
for eb in $G1; do mv "wiki/a/$eb" "$STAGE/britannica-articles-1/a/"; done
for eb in $G2; do mv "wiki/a/$eb" "$STAGE/britannica-articles-2/a/"; done
cp "$STAGE/britannica-wiki/style.css" "$STAGE/britannica-articles-1/"
cp "$STAGE/britannica-wiki/style.css" "$STAGE/britannica-articles-2/"
for d in britannica-wiki britannica-articles-1 britannica-articles-2; do
  touch "$STAGE/$d/.nojekyll"
done
cat > "$STAGE/britannica-articles-1/index.html" <<EOF
<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=https://$USER.github.io/britannica-wiki/">
EOF
cp "$STAGE/britannica-articles-1/index.html" "$STAGE/britannica-articles-2/index.html"

echo "== pagefind per repo =="
for d in britannica-wiki britannica-articles-1 britannica-articles-2; do
  echo "-- pagefind: $d"
  npx --yes pagefind --site "$STAGE/$d" 2>&1 | tail -2
done

echo "== create repos + push =="
DESC_W="Encyclopaedia Britannica 1771-1860: topic lineages across ten editions (NLS corpus)"
DESC_A="Encyclopaedia Britannica 1771-1860: full article text (companion to britannica-wiki)"
for d in britannica-wiki britannica-articles-1 britannica-articles-2; do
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
echo "== done. sites (allow a few minutes for first Pages build): =="
echo "   https://$USER.github.io/britannica-wiki/"
