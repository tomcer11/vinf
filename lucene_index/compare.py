"""
Evaluation: the old own index against the Lucene index, without and with
Wikipedia, on queries with known relevant trees.

Three systems:
  own      the TF-IDF index of indexing/ (one vector per tree, cosine, OR of all terms)
  nowiki   Lucene (fields, boosts, query syntax, Range filters), TSO + gardenia only
  wiki     the same Lucene index with the Wikipedia fields joined by Spark
own -> nowiki shows what Lucene changes (the same data), nowiki -> wiki what
Wikipedia adds (the same engine).

The relevant trees are either picked by hand (names, typos, phrases, facts
from Wikipedia) or, for the queries with conditions, computed from the data:
every tree whose values meet the conditions. The old index gets the plain
text (its value terms such as soil:clay are OR terms), Lucene its own syntax
(phrase, fuzzy ~, AND, keyword fields) and the Range filters.

Metrics on the top 10:
  hits   number of trees found
  rank   rank of the first relevant tree ('-' if it is not in the top 10)
  P@10   relevant trees in the top 10 / 10
  R@10   relevant trees in the top 10 / all relevant trees
  RR     1 / rank (0 if not in the top 10); its mean over the queries is the MRR
  ms     search time of the query (the index is already open)

Output: a table and output/lucene/compare.tsv

  docker compose -f docker/docker-compose.yml run --rm lucene python -m lucene_index.compare
"""

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from indexing.indexer import load_index
from lucene_index.analyzer import start_vm
from lucene_index.indexer import INDEX_DIR, NOWIKI_DIR, read_rows
from lucene_index.search import build_query, make_parser, open_searcher, search as lucene_search
from lucene_index.values import size_cm, zones
from search import search as own_search

TOP = 10
SYSTEMS = ("own", "nowiki", "wiki")
OUTPUT = Path("output/lucene/compare.tsv")


@dataclass
class Query:
    kind: str                       # what the query tests
    own: str                        # the text for the old index
    lucene: str                     # the text for Lucene (its query syntax)
    relevant: set[str] | Callable[[dict], bool]     # keys, or a condition on a row
    ranges: dict = field(default_factory=dict)      # hardiness, height_min, height_max


# --- conditions on a row of trees_wiki (the relevant trees of the queries with filters)

def values(row: dict, key: str) -> list[str]:
    value = row.get(key) or []
    return value if isinstance(value, list) else [value]


def tree_zones(row: dict) -> set[int]:
    return {zone for key in ("tso_hardiness", "gardenia_hardiness") for zone in zones(row.get(key, ""))}


def height(row: dict) -> tuple[int, int] | None:
    return size_cm(row.get("gardenia_height", ""))


def small_shade_tree(row: dict) -> bool:
    size = height(row)
    return ("exposure:shade" in values(row, "gardenia_exposure") and 4 in tree_zones(row)
            and size is not None and size[1] <= 300)


def tall_hardy_tree(row: dict) -> bool:
    size = height(row)
    return 3 in tree_zones(row) and size is not None and size[0] >= 1500


def small_acid_clay_plant(row: dict) -> bool:
    size = height(row)
    return ("soil:clay" in values(row, "gardenia_soil") and "ph:acid" in values(row, "gardenia_ph")
            and size is not None and size[1] <= 300)


QUERIES = [
    # name of the tree (common names)
    Query("name", "weeping beech", "weeping beech", {"fagus sylvatica"}),
    Query("name", "monkey puzzle", "monkey puzzle", {"araucaria araucana"}),
    Query("name", "dawn redwood", "dawn redwood", {"metasequoia glyptostroboides"}),
    # Boolean: both words must be there
    Query("boolean", "paper birch", "paper AND birch", {"betula papyrifera"}),
    # Fuzzy: a typo in the name
    Query("fuzzy", "gingko biloba", "gingko~ biloba", {"ginkgo biloba"}),
    Query("fuzzy", "monkey puzle", "monkey puzle~", {"araucaria araucana"}),
    # Phrase: the words next to each other
    Query("phrase", "tulip tree", '"tulip tree"', {"liriodendron tulipifera", "liriodendron chinense"}),
    Query("phrase", "cork oak", '"cork oak"', {"quercus suber"}),
    Query("phrase", "silver birch", '"silver birch"', {"betula pendula"}),
    # facts that are (mostly) only in Wikipedia
    Query("wiki", "maple syrup", '"maple syrup"', {"acer saccharum", "acer nigrum", "acer rubrum"}),
    Query("wiki", "cricket bat", '"cricket bat"', {"salix alba"}),
    # conditions: keyword fields + Range (the relevant trees are computed from the data)
    Query("range", "small tree shade hardiness:4", "exposure:shade", small_shade_tree,
          {"hardiness": 4, "height_max": 300}),
    Query("range", "tall tree hardiness:3", "", tall_hardy_tree,
          {"hardiness": 3, "height_min": 1500}),
    Query("range", "small shrub soil:clay ph:acid", "soil:clay AND ph:acid", small_acid_clay_plant,
          {"height_max": 300}),
]


def relevant_keys(query: Query, rows: list[dict]) -> set[str]:
    if callable(query.relevant):
        return {row["key"] for row in rows if query.relevant(row)}
    return query.relevant


def metrics(keys: list[str], relevant: set[str]) -> dict:
    """keys = the top 10 of a system, best first."""
    ranks = [rank for rank, key in enumerate(keys, start=1) if key in relevant]
    found = len(ranks)
    return {"rank": ranks[0] if ranks else None,
            "P@10": found / TOP,
            "R@10": found / len(relevant) if relevant else 0.0,
            "RR": 1 / ranks[0] if ranks else 0.0}


def run_own(query: Query, docs, terms) -> tuple[int, list[str], float]:
    start = time.perf_counter()
    hits, total = own_search(query.own, docs, terms, top=TOP)
    seconds = time.perf_counter() - start
    return total, [docs[doc_id].key for _, doc_id in hits], seconds


def run_lucene(query: Query, searcher, parser) -> tuple[int, list[str], float]:
    start = time.perf_counter()
    total, results = lucene_search(searcher, build_query(parser, query.lucene, **query.ranges), TOP)
    seconds = time.perf_counter() - start
    return total, [key for key, _, _ in results], seconds


def main():
    rows = read_rows()                      # the conditions need the raw values
    docs, terms = load_index()
    start_vm()
    readers, searchers = {}, {}
    for system, path in (("nowiki", NOWIKI_DIR), ("wiki", INDEX_DIR)):
        readers[system], searchers[system] = open_searcher(path)
    parser = make_parser()
    for searcher in searchers.values():     # warm-up: the first query loads the classes of the JVM
        lucene_search(searcher, build_query(parser, "tree"))

    header = ["id", "kind", "own query", "lucene query", "ranges", "relevant"]
    for system in SYSTEMS:
        header += [f"{system} {name}" for name in ("hits", "rank", "P@10", "R@10", "RR", "ms")]
    lines = ["\t".join(header)]
    totals = {system: {"P@10": 0.0, "R@10": 0.0, "RR": 0.0, "ms": 0.0} for system in SYSTEMS}

    print(f"{'':3} {'kind':8} {'lucene query':30} {'rel':>4}   "
          + "   ".join(f"{system:>6}: hits rank  P@10" for system in SYSTEMS))
    for number, query in enumerate(QUERIES, start=1):
        relevant = relevant_keys(query, rows)
        runs = {"own": run_own(query, docs, terms)}
        for system in ("nowiki", "wiki"):
            runs[system] = run_lucene(query, searchers[system], parser)

        ranges = " ".join(f"{name}={value}" for name, value in query.ranges.items())
        line = [str(number), query.kind, query.own, query.lucene, ranges, str(len(relevant))]
        shown = []
        for system in SYSTEMS:
            total, keys, seconds = runs[system]
            result = metrics(keys, relevant)
            for name in ("P@10", "R@10", "RR"):
                totals[system][name] += result[name]
            totals[system]["ms"] += seconds * 1000
            rank = str(result["rank"]) if result["rank"] else "-"
            line += [str(total), rank, f"{result['P@10']:.1f}", f"{result['R@10']:.2f}",
                     f"{result['RR']:.2f}", f"{seconds * 1000:.1f}"]
            shown.append(f"{total:6} {rank:>4} {result['P@10']:5.1f}")
        lines.append("\t".join(line))
        text = (query.lucene or "*") + (f"  [{ranges}]" if ranges else "")
        print(f"{number:3} {query.kind:8} {text[:30]:30} {len(relevant):4}   " + "   ".join(
            f"{'':>6}  {cell}" for cell in shown))

    print(f"\n{'':44}" + "   ".join(f"{system:>6}" for system in SYSTEMS))
    for name in ("P@10", "R@10", "RR", "ms"):
        label = "MRR" if name == "RR" else ("mean ms" if name == "ms" else f"mean {name}")
        print(f"{label:44}" + "   ".join(f"{totals[system][name] / len(QUERIES):6.2f}" for system in SYSTEMS))

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWritten {OUTPUT}")

    for reader in readers.values():
        reader.close()


if __name__ == "__main__":
    main()
