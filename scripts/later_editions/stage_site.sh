#!/bin/bash
# Run ON SPARK from the site folder: build the publishable site into a NEW stage
# folder and index it. Publishes nothing and deletes nothing.
set -euo pipefail
ST=stage_$(date +%Y%m%d_%H%M); W=$ST/britannica-wiki; A=$ST/britannica-articles-5
mkdir -p $ST/build $W $A/a
python3 scripts/build_wiki.py --deploy --lineages lineages_11b.jsonl --later ED11 --later-dir article_data_later_v2 --later-matches final_matches.json --later-review review_ed11.json --out $ST/build
mv $ST/build/a/ED11 $A/a/
for f in index.html about.html readings.html style.css site.js l ix map.html places.json topics.json fonts; do mv $ST/build/$f $W/; done
cp -r $W/style.css $W/site.js $W/fonts $A/
echo '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=https://jimclifford.ca/britannica-wiki/">' > $A/index.html
cat > $A/README.md <<'R'
# Encyclopaedia Britannica, 11th edition (1910-11): article pages

Companion to https://jimclifford.ca/britannica-wiki/

Text transcribed by Wikisource volunteers and taken from the britannica11.org corpus,
reformatted here. Licence: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).
Images are linked from Wikimedia Commons under their own terms.
R
touch $W/.nojekyll $A/.nojekyll
for d in $W $A; do ~/gazette_reading/tools/pagefind --site $d 2>&1 | tail -3; done
du -sh $W $A
echo "$ST" > LATEST_STAGE; echo "STAGED $ST"
