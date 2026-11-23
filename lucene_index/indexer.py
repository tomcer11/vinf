"""
Lucene index over the trees of output/spark/trees_wiki (the trees joined with
Wikipedia by Spark). One Document = one tree; its fields are grouped by meaning,
not by source (values.lucene_fields): names, description, distribution, uses, ...
as analyzed text, family, genus, exposure, soil, ... as exact values for filters,
hardiness, heat zones and sizes in cm as numbers for range queries.

Scoring: ClassicSimilarity (TF-IDF), set on the IndexWriterConfig, because the
field norms are written at index time.

--no-wiki leaves out every wiki_* field and writes a second index, so that the
comparison shows what Wikipedia adds.

Usage (in Docker, PyLucene does not run on Windows):
  docker compose -f docker/docker-compose.yml run --rm lucene python -m lucene_index.indexer
  docker compose -f docker/docker-compose.yml run --rm lucene python -m lucene_index.indexer --no-wiki
"""

import argparse
import glob
import json
import time
from pathlib import Path

import lucene
from org.apache.lucene.document import Document, Field, IntPoint, StoredField, StringField, TextField
from lucene_index.analyzer import KEYWORDS, build_analyzer, start_vm
from lucene_index.values import SIZE_FIELDS, TEXT_FIELDS, ZONE_FIELDS, lucene_fields

from java.nio.file import Paths
from org.apache.lucene.index import DirectoryReader, IndexWriter, IndexWriterConfig
from org.apache.lucene.search.similarities import ClassicSimilarity
from org.apache.lucene.store import FSDirectory

from org.apache.lucene.document import IntPoint
from org.apache.lucene.search import BooleanClause, BooleanQuery, MatchAllDocsQuery

TREES_GLOB = "output/spark/trees_wiki/part-*.json"
INDEX_DIR = Path("output/lucene/index")
NOWIKI_DIR = Path("output/lucene/index_nowiki")

# Field types by name; every other field of lucene_fields is a keyword (KEYWORDS)
# TEXT: names, description, genus_description, distribution, uses, categories
# INTS: hardiness, heat_zone, height_min, height_max, spread_min, spread_max
TEXT = tuple(TEXT_FIELDS)
INTS = tuple(ZONE_FIELDS) + tuple(f"{name}_{end}" for name in SIZE_FIELDS for end in ("min", "max"))

def read_rows(pattern=TREES_GLOB) -> list[dict]:
    paths = glob.glob(pattern)

    rows = []
    for path in paths:
        with open(path, encoding="utf-8") as file:
            for line in file:
                row = json.loads(line)
                rows.append(row)
    rows.sort(key=lambda row: row["key"])
    return rows

def tree_document(row: dict, wiki: bool) -> Document:
    """A row of trees_wiki -> one Lucene Document (one tree).
    wiki=False leaves out the wiki_url and every wiki_* value."""
    doc = Document()

    # identification and output
    doc.add(StringField("key", row["key"], Field.Store.YES))    # exact term + stored
    doc.add(StoredField("name", row["name"]))                   # output only, searched via names
    for url in row.get("urls", []):
        doc.add(StoredField("url", url))
    if wiki and row.get("wiki_url"):
        doc.add(StoredField("wiki_url", row["wiki_url"]))

    # searchable fields; a multi-valued field is added once per value
    for field, values in lucene_fields(row, wiki).items():
        for value in values:
            if field in TEXT:
                doc.add(TextField(field, value, Field.Store.NO))      # analyzed, scored, not stored
            elif field in INTS:
                doc.add(IntPoint(field, value))                       # for range queries, not stored
                doc.add(StoredField(field, value))                    # stored for the output
            else:
                doc.add(StringField(field, value, Field.Store.YES))   # keyword: exact filter value

    return doc

def open_directory(path: Path):
    """The index folder as a Lucene Directory; Lucene wants a Java Path,
    a Python Path is converted through a string."""
    return FSDirectory.open(Paths.get(str(path.resolve())))


def build_index(rows: list[dict], path: Path, wiki: bool):
    """One Document per row into a new index in path (an old index there is replaced)."""
    path.mkdir(parents=True, exist_ok=True)

    config = IndexWriterConfig(build_analyzer())              # the same analyzer as the search
    config.setSimilarity(ClassicSimilarity())                 # TF-IDF; field norms are written now
    config.setOpenMode(IndexWriterConfig.OpenMode.CREATE)    # replace the old index, do not append

    directory = open_directory(path)
    writer = IndexWriter(directory, config)
    for row in rows:
        writer.addDocument(tree_document(row, wiki))
    writer.forceMerge(1)        # merge all segments into one
    writer.close()              # commit (the index becomes visible) and release the write lock
    directory.close()


def print_summary(path: Path, seconds: float):
    """Check of the written index: documents, size, time and how many documents have each field."""
    directory = open_directory(path)
    reader = DirectoryReader.open(directory)

    size = sum(file.stat().st_size for file in path.iterdir()) / 2**20
    print(f"  documents   {reader.numDocs()}")
    print(f"  index size  {size:.1f} MB")
    print(f"  time        {seconds:.1f} s")

    print("\n  documents with the field:")
    for field in TEXT + KEYWORDS:
        print(f"  {field:20} {reader.getDocCount(field):6}")

    reader.close()
    directory.close()

def build_query(parser, text, hardiness=None, height_max=None):
    builder = BooleanQuery.Builder()

    if text:
        text_query = MultiFieldQueryParser.parse(parser, text)
        builder.add(text_query, BooleanClause.Occur.MUST)
    else:
        builder.add(MatchAllDocsQuery(), BooleanClause.Occur.MUST)

    if hardiness is not None:
         builder.add(IntPoint.newExactQuery("hardiness", hardiness), BooleanClause.Occur.FILTER)
         

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-wiki", action="store_true",
                        help=f"leave out the wiki_* fields and write {NOWIKI_DIR} (for the comparison)")
    args = parser.parse_args()
    wiki = not args.no_wiki
    path = INDEX_DIR if wiki else NOWIKI_DIR

    start_vm()
    start = time.time()
    rows = read_rows()
    print(f"Indexing {len(rows)} trees {'with' if wiki else 'without'} Wikipedia into {path}\n")
    build_index(rows, path, wiki)
    print_summary(path, time.time() - start)

if __name__ == "__main__": 
    main()