"""
The results of the external search engines for the queries of queries.py,
collected by hand in a browser and stored as text in evaluation/external.tsv:

  query   source        rank  key                    title                         url
  1       google        1     araucaria araucana     Araucaria araucana - Wikipedia  https://en.wikipedia.org/...
  1       google        2     -                      10 trees with ...             https://...

Sources (collected on 2026-12-05 in Chrome, not signed in to Google):
  google           google.com/search?hl=en&gl=us, the whole web; the organic
                   results only (no ads, AI overview, "People also ask"; a video
                   or a social post in the list counts), the first page filled
                   up to 10 from the second one
  google_tso       the same query + site:treesandshrubsonline.org
  google_gardenia  the same query + site:gardenia.net (Google ignores the site:
                   filter in "site:A OR site:B", so the two domains are searched apart)
  tso              the search box of treesandshrubsonline.org (Latin and common
                   names only: most sentence queries have no results)
  gardenia         the search box of gardenia.net, its default tab (Plants)

title = as Google or the site shows it; url = as Google shows it (often
shortened with ..., none for a video or a social post), the full URL for the
search boxes of the domains.

key = the tree the page is about (a key of output/spark/trees_wiki; a cultivar
page counts for its species; a plant that is not in our data gets its Latin
name), '-' = not a page about one tree (a genus, a list of trees, a guide, a
general article, a forum or social post ...), '' = not judged yet. A result is
relevant if its key is one of the relevant trees of the query. A search with no
results is one line with rank 0 and key '-', so that it differs from a search
not done.

  python -m evaluation.external     fills the empty keys of TSO and gardenia.net
                                    pages that are in our data (by the URL) and
                                    lists the results that still need a key
"""

import csv
from collections import defaultdict
from pathlib import Path

from evaluation.queries import read_trees

EXTERNAL = Path("evaluation/external.tsv")
SOURCES = ("google", "google_tso", "google_gardenia", "tso", "gardenia")
COLUMNS = ("query", "source", "rank", "key", "title", "url")
NOT_A_TREE = "-"


def normalize(url: str) -> str:
    """http/https, www and the trailing slash do not matter."""
    url = url.strip().lower().split("#")[0].split("?")[0]
    url = url.removeprefix("https://").removeprefix("http://").removeprefix("www.")
    return url.rstrip("/")


def url_keys(rows: list[dict]) -> dict[str, str]:
    """The URL of every crawled TSO and gardenia.net page -> the key of its tree."""
    return {normalize(url): row["key"] for row in rows for url in row.get("urls") or []}


def read_lines(path: Path = EXTERNAL) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE))


def write_lines(lines: list[dict], path: Path = EXTERNAL):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS, delimiter="\t", quoting=csv.QUOTE_NONE,
                                escapechar="\\", lineterminator="\n")
        writer.writeheader()
        writer.writerows(lines)


def read_external(path: Path = EXTERNAL) -> dict[tuple[int, str], list[str]]:
    """(query id, source) -> the keys of its results, best first ('-' = not a tree);
    an empty list for a search with no results (its line of rank 0)."""
    results = defaultdict(list)
    for line in sorted(read_lines(path), key=lambda line: int(line["rank"])):
        if not line["key"]:
            raise ValueError(f"result not judged yet: {line}")
        keys = results[int(line["query"]), line["source"]]
        if int(line["rank"]) > 0:
            keys.append(line["key"])
    return dict(results)


def main():
    lines = read_lines()
    known = url_keys(read_trees())
    filled = 0
    for line in lines:
        if not line["key"] and normalize(line["url"]) in known:
            line["key"] = known[normalize(line["url"])]
            filled += 1
    write_lines(lines)
    left = [line for line in lines if not line["key"]]
    print(f"{len(lines)} results, {filled} keys filled from the URL, {len(left)} left to judge by hand")
    for line in left:
        print(f"  {line['query']:>3} {line['source']:12} {line['rank']:>3}  {line['title'][:60]}  {line['url']}")


if __name__ == "__main__":
    main()
