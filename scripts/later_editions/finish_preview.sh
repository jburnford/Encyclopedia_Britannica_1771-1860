#!/bin/bash
# Run ON SPARK from the site folder: wait for the tie-break, merge matches, rebuild
# the preview into a new folder. Deletes nothing.
until grep -q "TIEBREAK DONE" tiebreak.log; do sleep 5; done
set -e
python3 scripts/resolve_matches.py m4.json q4_all.jsonl q4_tiebreak.jsonl final_matches.json
python3 scripts/build_wiki.py --lineages lineages_11b.jsonl --later ED11 --later-dir article_data_later_v2 --later-matches final_matches.json --out wiki_v2
echo "PREVIEW BUILT"
