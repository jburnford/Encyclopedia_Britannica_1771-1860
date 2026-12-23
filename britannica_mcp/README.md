# britannica-mcp

Read-only research tools over the Encyclopædia Britannica, 1771–1911 (editions 1–8, the
supplements of 1801 and 1824, and the 11th), for AI agents through the Model Context Protocol.
The 9th and 10th editions are not in the corpus yet.

| Tool | Use |
|---|---|
| `find_topic` | find a headword; tolerant of spelling and word order |
| `topic_history` | one topic across every edition, with length and how much it changed |
| `search` | full text, with passages, citations and edition or year filters |
| `read_article` | read an article in parts, or jump to a phrase |
| `compare_editions` | what was kept, altered, added and dropped between two versions |
| `count_over_time` | a word or phrase in each edition, per million words |
| `browse_volume` | a volume in printed order: neighbours, and whether an entry is really absent |
| `corpus_info` | sizes, sources and gaps |

Every article comes with a citation, its web address and a link to the page scan.

## Build and run

    python3 -m britannica_mcp.index --out corpus.sqlite --lineages lineages_11b.jsonl \
        --topic-pages SITE/l --review audit/later_editions/review_ed11.json ARTICLE_DIR ...
    BRITANNICA_DB=corpus.sqlite python3 -m unittest tests.test_britannica_mcp
    python3 -m britannica_mcp.server --db corpus.sqlite              # stdio
    python3 -m britannica_mcp.server --db corpus.sqlite --http 8765  # HTTP, this machine only
    python3 -m britannica_mcp.server --db corpus.sqlite --call search '{"query": "steam plough"}'

The server needs `pip install mcp`; `--call` and the index need only Python. Rebuild the index
after the site is rebuilt, so the two agree. To use an index on another machine, let the client
start the server over SSH: `ssh HOST "cd DIR && venv/bin/python -m britannica_mcp.server --db corpus.sqlite"`.

Text: editions 1–8 from National Library of Scotland scans, machine-read and not proofread;
11th edition from Wikisource volunteers via britannica11.org, CC BY-SA 4.0.
