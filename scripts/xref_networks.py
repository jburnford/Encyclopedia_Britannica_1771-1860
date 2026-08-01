#!/usr/bin/env python3
"""Cross-edition cross-reference network analysis.

Each edition's internal cross-reference network is that era's own map of
knowledge: what the encyclopaedia thought was worth pointing the reader
toward. Comparing the networks across 1771-1860 gives a *measurable* account
of how knowledge was reorganised.

Method
  - One directed graph per edition. Nodes = topic lineages present in that
    edition; an edge A->B exists when article A's body contains a resolved
    "See B" pointing at a lineage also present in that edition.
  - Editions differ in size and in cross-referencing density, so comparisons
    use in-degree *share* (fraction of that edition's edges arriving at a
    node) and within-edition *rank*, never raw counts.

Caveat recorded 2026-07-31: the parser extracts only ALL-CAPS "See X"
targets. Sampling shows Title-case targets in EB.15/16 are overwhelmingly
bibliographic citations ("See Plate", "See Edinburgh Review"), not internal
pointers, so excluding them is correct -- but it does undercount a few
hundred genuine internal refs per edition. The measured decline in
cross-referencing after the 6th edition survives that correction.

Usage: python3 scripts/xref_networks.py [--db britannica.duckdb] [--out analysis]
"""
import argparse
import os

import duckdb
import networkx as nx
import pandas as pd

# chronological; supplements excluded from the trend line (different genre)
MAIN = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
SUPP = ["EB.7", "EB.12"]


def build_graphs(con, ebs):
    graphs = {}
    for eb in ebs:
        nodes = {r[0] for r in con.execute(
            "SELECT DISTINCT lineage_key FROM articles "
            "WHERE eb=? AND lineage_key IS NOT NULL", [eb]).fetchall()}
        edges = con.execute("""
            SELECT src_lineage_key, target_key, count(*)
            FROM xrefs
            WHERE eb=? AND resolved AND src_lineage_key IS NOT NULL
              AND src_lineage_key <> target_key
            GROUP BY 1,2""", [eb]).fetchall()
        g = nx.DiGraph()
        g.add_nodes_from(nodes)
        # keep only edges whose target also exists in this edition: the
        # network must describe *this* edition's own map, not a later one's
        g.add_weighted_edges_from(
            (s, t, w) for s, t, w in edges if s in nodes and t in nodes)
        graphs[eb] = g
    return graphs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="britannica.duckdb")
    ap.add_argument("--out", default="analysis")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    con = duckdb.connect(args.db, read_only=True)

    years = dict(con.execute(
        "SELECT eb, min(date_issued) FROM volumes GROUP BY eb").fetchall())
    graphs = build_graphs(con, MAIN + SUPP)

    # ---------- 1. per-edition network summary ----------
    rows = []
    for eb in MAIN + SUPP:
        g = graphs[eb]
        E = g.number_of_edges()
        wt = sum(d["weight"] for _, _, d in g.edges(data=True))
        linked = sum(1 for n in g if g.degree(n) > 0)
        rows.append({
            "eb": eb, "year": years.get(eb), "articles": g.number_of_nodes(),
            "edges": E, "xref_mentions": wt,
            "pct_articles_connected": round(100 * linked / max(len(g), 1), 1),
            "edges_per_1k_articles": round(1000 * E / max(len(g), 1), 1),
        })
    summary = pd.DataFrame(rows)
    summary.to_csv(f"{args.out}/xref_network_summary.csv", index=False)
    print("=== 1. Each edition's internal cross-reference network ===")
    print(summary.to_string(index=False))

    # ---------- 2. hubs per edition ----------
    hubs = {}
    for eb in MAIN:
        g = graphs[eb]
        tot = sum(d["weight"] for _, _, d in g.edges(data=True)) or 1
        ind = {n: sum(g[u][n]["weight"] for u in g.predecessors(n)) for n in g}
        s = sorted(ind.items(), key=lambda kv: -kv[1])
        hubs[eb] = {k: {"in": v, "share": v / tot, "rank": i + 1}
                    for i, (k, v) in enumerate(s) if v > 0}

    disp = dict(con.execute("SELECT key, display FROM lineages").fetchall())
    top_rows = []
    for eb in MAIN:
        for k, d in list(hubs[eb].items())[:25]:
            top_rows.append({"eb": eb, "year": years.get(eb), "rank": d["rank"],
                             "topic": disp.get(k, k), "key": k,
                             "in_degree": d["in"],
                             "share_pct": round(100 * d["share"], 2)})
    pd.DataFrame(top_rows).to_csv(f"{args.out}/xref_hubs_by_edition.csv", index=False)

    print("\n=== 2. Top 12 referred-to topics per edition (in-degree) ===")
    for eb in MAIN:
        t = [f"{disp.get(k,k)}({d['in']})" for k, d in list(hubs[eb].items())[:12]]
        print(f"  {eb} {years.get(eb):>9} : " + ", ".join(t))

    # ---------- 3. hub trajectories ----------
    # a topic's standing = its share of all incoming references that edition
    keys = set()
    for eb in MAIN:
        keys |= set(list(hubs[eb])[:60])
    traj = []
    for k in keys:
        r = {"topic": disp.get(k, k), "key": k}
        seen = 0
        for eb in MAIN:
            d = hubs[eb].get(k)
            r[f"{eb}_rank"] = d["rank"] if d else None
            r[f"{eb}_share"] = round(100 * d["share"], 3) if d else 0.0
            seen += 1 if d else 0
        r["editions_as_hub"] = seen
        traj.append(r)
    tdf = pd.DataFrame(traj).sort_values("editions_as_hub", ascending=False)
    tdf.to_csv(f"{args.out}/xref_hub_trajectories.csv", index=False)

    # ---------- 4. risers and fallers ----------
    early, late = ["EB.1", "EB.4", "EB.5"], ["EB.11", "EB.15", "EB.16"]
    mv = []
    for _, r in tdf.iterrows():
        e = sum(r[f"{eb}_share"] for eb in early) / len(early)
        l = sum(r[f"{eb}_share"] for eb in late) / len(late)
        mv.append({"topic": r["topic"], "early_share": round(e, 3),
                   "late_share": round(l, 3), "delta": round(l - e, 3)})
    mdf = pd.DataFrame(mv).sort_values("delta")
    mdf.to_csv(f"{args.out}/xref_hub_movers.csv", index=False)

    print("\n=== 3. Biggest FALLERS (share of all cross-refs, 1st-3rd ed. -> 6th-8th) ===")
    print(mdf.head(15).to_string(index=False))
    print("\n=== 4. Biggest RISERS ===")
    print(mdf.tail(15).iloc[::-1].to_string(index=False))

    print(f"\nwrote CSVs to {args.out}/")
    con.close()


if __name__ == "__main__":
    main()
