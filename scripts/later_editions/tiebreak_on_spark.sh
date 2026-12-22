#!/bin/bash
# Run ON SPARK from the site folder: reasoning Qwen on the disagreements only. Key on stdin.
read -r OPENROUTER_API_KEY; export OPENROUTER_API_KEY
exec < /dev/null
python3 -c "import json; print('\n'.join(d['ref'] for d in json.load(open('disagree.json'))))" > disagree_refs.txt
python3 scripts/adjudicate_matches_qwen.py --matches m4.json --article-dir article_data --later-dir article_data_later_v2 --refs disagree_refs.txt --reasoning --max-cost 1 --workers 24 --out q4_tiebreak.jsonl
echo "TIEBREAK DONE"
