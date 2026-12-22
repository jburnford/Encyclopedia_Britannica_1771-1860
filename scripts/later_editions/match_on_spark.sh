#!/bin/bash
# Run ON SPARK from the site folder. Rebuilds topics with the 11th edition, matches
# them, then asks Qwen (OpenRouter) for a second opinion on every match.
# The API key arrives on stdin and is never written to disk.
read -r OPENROUTER_API_KEY; export OPENROUTER_API_KEY
exec < /dev/null
python3 scripts/build_lineages.py --variant-merges variant_merge_final_v2.json --later ED11 --later-dir article_data_later_v2 --out lineages_11b.jsonl
python3 scripts/match_later.py --lineages lineages_11b.jsonl --article-dir article_data --later ED11 --later-dir article_data_later_v2 --out m4.json
python3 scripts/adjudicate_matches_qwen.py --matches m4.json --article-dir article_data --later-dir article_data_later_v2 --max-cost 1.5 --workers 24 --out q4_all.jsonl
echo "MATCH DONE"
