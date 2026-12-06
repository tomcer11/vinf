"""
The evaluation queries and their gold standard (the relevant trees).

5 natural queries that a person would type into Google or into the search box
of treesandshrubsonline.org / gardenia.net, so that all systems get the same
text. One of each kind:
  name         the common name of one tree
  typo         a misspelled name
  use          what the tree is used for (only in Wikipedia)
  description  how the tree looks or smells
  condition    garden conditions: shade, hardiness zone, size

The relevant trees (keys of output/spark/trees_wiki) are picked by hand, or,
for the condition queries, computed from the data: every tree whose values
meet the conditions.

`lucene` is the same need written in the Lucene syntax (phrase, fuzzy ~,
AND, keyword fields) and `ranges` the Range filters; both are used only by
the system lucene+ (empty `lucene` and no ranges = the plain text).
"""

import glob
import json
from dataclasses import dataclass, field
from typing import Callable

from lucene_index.values import size_cm, zones

TREES_GLOB = "output/spark/trees_wiki/part-*.json"


@dataclass
class Query:
    id: int
    kind: str
    text: str                                       # the natural query (all systems)
    relevant: set[str] | Callable[[dict], bool]     # keys, or a condition on a row
    lucene: str = ""                                # the Lucene syntax (lucene+ only)
    ranges: dict = field(default_factory=dict)      # hardiness, height_min, height_max (lucene+ only)


# --- conditions on a row of trees_wiki

def values(row: dict, key: str) -> list[str]:
    value = row.get(key) or []
    return value if isinstance(value, list) else [value]


def tree_zones(row: dict) -> set[int]:
    return {zone for key in ("tso_hardiness", "gardenia_hardiness") for zone in zones(row.get(key, ""))}


def height(row: dict) -> tuple[int, int] | None:
    return size_cm(row.get("gardenia_height", ""))


def small_shade_shrub(row: dict) -> bool:
    size = height(row)
    return ("plant_type:shrubs" in values(row, "gardenia_plant_type")
            and "exposure:shade" in values(row, "gardenia_exposure")
            and 4 in tree_zones(row) and size is not None and size[1] <= 300)


QUERIES = [
    Query(1, "name", "monkey puzzle tree", {"araucaria araucana"}, '"monkey puzzle"'),
    Query(2, "typo", "gingko tree", {"ginkgo biloba"}, "gingko~ tree"),
    Query(3, "use", "tree used to make cricket bats", {"salix alba"}, '"cricket bats"'),
    Query(4, "description", "tree whose autumn leaves smell of burnt sugar",
          {"cercidiphyllum japonicum", "cercidiphyllum magnificum"}, '"burnt sugar"'),
    Query(5, "condition", "small shrub for full shade hardy to zone 4", small_shade_shrub,
          "plant_type:shrubs AND exposure:shade", {"hardiness": 4, "height_max": 300}),
]


def read_trees(pattern: str = TREES_GLOB) -> list[dict]:
    """The rows of output/spark/trees_wiki (pure Python, runs on Windows too)."""
    rows = [json.loads(line) for path in glob.glob(pattern) for line in open(path, encoding="utf-8")]
    return sorted(rows, key=lambda row: row["key"])


def relevant_keys(query: Query, rows: list[dict]) -> set[str]:
    if callable(query.relevant):
        return {row["key"] for row in rows if query.relevant(row)}
    return query.relevant
