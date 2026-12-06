"""
Evaluation of the search on the 5 queries of queries.py with a gold standard,
and the comparison with Google and the search boxes of the crawled domains.

Systems:
  own          the own TF-IDF index of indexing/ (cosine, the plain query text)
  lucene       the Lucene index with Wikipedia, the plain query text (OR)
  lucene+      the same index, the query in the Lucene syntax + Range filters
  google           Google, the whole web                      \
  google_tso       Google, site:treesandshrubsonline.org       |  evaluation/external.tsv
  google_gardenia  Google, site:gardenia.net                   |  (collected in a browser,
  tso              the search box of treesandshrubsonline.org  |  see external.py)
  gardenia         the search box of gardenia.net             /

Our systems return trees (one per species), the external ones pages; a page
is mapped to the tree it is about (external.tsv, key).

Metrics on the top 10:
  rank   rank of the first relevant result ('-' if it is not in the top 10)
  RR     1 / rank (0 if not in the top 10); its mean over the queries is the MRR
  P@10   relevant results in the top 10 / 10 (two pages about the same
         relevant tree are two relevant results)
  R@10   relevant trees found in the top 10 / all relevant trees
  S@10   1 if a relevant result is in the top 10 (its mean = the share of
         the queries answered)

Output: tables on the screen, output/eval/results.tsv (query x system),
output/eval/runs.tsv (the top 10 of our systems)

  docker compose -f docker/docker-compose.yml run --rm lucene python -m evaluation.evaluate
  python -m evaluation.evaluate      (on Windows: without the Lucene systems)
"""

from collections import defaultdict
from pathlib import Path

from evaluation.external import EXTERNAL, SOURCES, read_external
from evaluation.queries import QUERIES, Query, read_trees, relevant_keys
from indexing.indexer import load_index
from search import search as own_search

TOP = 10
OUR = ("own", "lucene", "lucene+")
OUTPUT = Path("output/eval")
METRICS = ("RR", "P@10", "R@10", "S@10")
KINDS = tuple(dict.fromkeys(query.kind for query in QUERIES))


def metrics(keys: list[str], relevant: set[str]) -> dict:
    """keys = the top 10 of a system, best first (trees, or the trees of pages)."""
    keys = keys[:TOP]
    ranks = [rank for rank, key in enumerate(keys, start=1) if key in relevant]
    return {"rank": ranks[0] if ranks else None,
            "RR": 1 / ranks[0] if ranks else 0.0,
            "P@10": len(ranks) / TOP,
            "R@10": len(relevant & set(keys)) / len(relevant),
            "S@10": 1.0 if ranks else 0.0}


class OurSystems:
    """The own index always; Lucene only where PyLucene is installed (Docker)."""

    def __init__(self):
        self.docs, self.terms = load_index()
        try:
            from lucene_index.analyzer import start_vm
            from lucene_index.indexer import INDEX_DIR
            from lucene_index.search import build_query, make_parser, open_searcher, search
        except ImportError:
            print("PyLucene is not installed: lucene and lucene+ are left out (run it in Docker)\n")
            self.systems = ("own",)
            return
        start_vm()
        self.reader, self.searcher = open_searcher(INDEX_DIR)
        self.parser = make_parser()
        self.build_query, self.lucene_search = build_query, search
        self.systems = OUR

    def run(self, system: str, query: Query) -> list[tuple[str, float]]:
        """The top 10 as (key, score), best first."""
        if system == "own":
            hits, _ = own_search(query.text, self.docs, self.terms, top=TOP)
            return [(self.docs[doc_id].key, score) for score, doc_id in hits]
        if system == "lucene":
            lucene_query = self.build_query(self.parser, query.text)
        else:
            lucene_query = self.build_query(self.parser, query.lucene or query.text, **query.ranges)
        _, results = self.lucene_search(self.searcher, lucene_query, TOP)
        return [(key, score) for key, _, score in results]

    def close(self):
        if len(self.systems) > 1:
            self.reader.close()


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def print_table(title: str, header: list[str], rows: list[list[str]]):
    widths = [max(len(cell) for cell in column) for column in zip(header, *rows)]
    print(title)
    for row in [header] + rows:
        print("  " + "  ".join(cell.ljust(width) if i < 2 else cell.rjust(width)
                               for i, (cell, width) in enumerate(zip(row, widths))))
    print()


def main():
    rows = read_trees()
    ours = OurSystems()
    external = read_external() if EXTERNAL.exists() else {}
    sources = [source for source in SOURCES if any(key[1] == source for key in external)]
    systems = list(ours.systems) + sources

    results = {}        # (query id, system) -> metrics
    run_lines = ["query\tsystem\trank\tkey\tscore\trelevant"]
    for query in QUERIES:
        relevant = relevant_keys(query, rows)
        for system in ours.systems:
            top = ours.run(system, query)
            results[query.id, system] = metrics([key for key, _ in top], relevant)
            run_lines += [f"{query.id}\t{system}\t{rank}\t{key}\t{score:.4f}\t{int(key in relevant)}"
                          for rank, (key, score) in enumerate(top, start=1)]
        for source in sources:
            if (query.id, source) in external:
                results[query.id, source] = metrics(external[query.id, source], relevant)
    ours.close()
    missing = [(query.id, source) for query in QUERIES for source in sources if (query.id, source) not in results]
    if missing:
        print(f"Not collected in {EXTERNAL} (left out of the means): {missing}\n")

    # rank of the first relevant result, per query
    table = []
    for query in QUERIES:
        relevant = relevant_keys(query, rows)
        cells = []
        for system in systems:
            result = results.get((query.id, system))
            cells.append("n/a" if result is None else str(result["rank"] or "-"))
        table.append([str(query.id), f"{query.kind[:4]} {query.text}", str(len(relevant))] + cells)
    print_table("Rank of the first relevant result (top 10)", ["#", "query", "rel"] + systems, table)

    # the means over all queries
    summary = {system: {name: mean([results[query.id, system][name] for query in QUERIES
                                    if (query.id, system) in results]) for name in METRICS}
               for system in systems}
    labels = {"RR": "MRR", "P@10": "mean P@10", "R@10": "mean R@10", "S@10": "S@10 (answered)"}
    print_table("Means over the queries", ["metric", ""] + systems,
                [[labels[name], ""] + [f"{summary[system][name]:.2f}" for system in systems] for name in METRICS])

    # MRR per kind of query
    by_kind = defaultdict(list)
    for query in QUERIES:
        by_kind[query.kind].append(query.id)
    print_table("MRR per kind of query", ["kind", "n"] + systems,
                [[kind, str(len(by_kind[kind]))] + [
                    f"{mean([results[q, system]['RR'] for q in by_kind[kind] if (q, system) in results]):.2f}"
                    for system in systems] for kind in KINDS])

    OUTPUT.mkdir(parents=True, exist_ok=True)
    lines = ["query\tkind\ttext\trelevant\tsystem\trank\tRR\tP@10\tR@10\tS@10"]
    for query in QUERIES:
        n_relevant = len(relevant_keys(query, rows))
        for system in systems:
            result = results.get((query.id, system))
            if result:
                lines.append("\t".join([str(query.id), query.kind, query.text, str(n_relevant), system,
                                        str(result["rank"] or "-")]
                                       + [f"{result[name]:.2f}" for name in METRICS]))
    (OUTPUT / "results.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUTPUT / "runs.tsv").write_text("\n".join(run_lines) + "\n", encoding="utf-8")
    print(f"Written {OUTPUT / 'results.tsv'} and {OUTPUT / 'runs.tsv'}")


if __name__ == "__main__":
    main()
