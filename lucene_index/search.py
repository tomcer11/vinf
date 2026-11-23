import argparse
import lucene
from java.lang import Float, Integer
from java.util import HashMap
from org.apache.lucene.document import IntPoint
from org.apache.lucene.index import DirectoryReader
from org.apache.lucene.queryparser.classic import MultiFieldQueryParser
from org.apache.lucene.search import BooleanClause, BooleanQuery, IndexSearcher, MatchAllDocsQuery
from org.apache.lucene.search.similarities import ClassicSimilarity
from lucene_index.analyzer import build_analyzer, start_vm
from lucene_index.indexer import INDEX_DIR, NOWIKI_DIR, TEXT, open_directory


BOOSTS = {"names": 3.0, "genus_description": 0.3, "description": 1.0, 
          "distribution": 1.0, "uses": 1.0, "categories": 1.0}

def open_searcher(path):
    reader = DirectoryReader.open(open_directory(path))
    searcher = IndexSearcher(reader)
    searcher.setSimilarity(ClassicSimilarity())

    return reader, searcher

def make_parser():
    boosts = HashMap()
    for (field, weight) in BOOSTS.items():
        boosts.put(field, Float(weight))

    return MultiFieldQueryParser(list(TEXT), build_analyzer(), boosts)

def build_query(parser, text, hardiness=None, height_min=None, height_max=None):
    """The free text from the parser (Boolean, Phrase, Fuzzy, field:value) as MUST,
    the numbers as Range FILTERs: they restrict the hits, but do not change the score.
    Heights in cm; the height range of a tree must lie inside [height_min, height_max].
    Trees without the value (no gardenia data) do not pass a Range filter."""
    builder = BooleanQuery.Builder()

    if text:
        builder.add(MultiFieldQueryParser.parse(parser, text), BooleanClause.Occur.MUST)
    else:                       # only filters: all trees, every score 1.0
        builder.add(MatchAllDocsQuery(), BooleanClause.Occur.MUST)

    if hardiness is not None:   # every zone of a tree is indexed (4-7 -> 4, 5, 6, 7)
        builder.add(IntPoint.newExactQuery("hardiness", hardiness), BooleanClause.Occur.FILTER)
    if height_min is not None:  # even the smallest height of the tree is at least height_min
        builder.add(IntPoint.newRangeQuery("height_min", height_min, Integer.MAX_VALUE),
                    BooleanClause.Occur.FILTER)
    if height_max is not None:  # the tree grows at most to height_max
        builder.add(IntPoint.newRangeQuery("height_max", 0, height_max), BooleanClause.Occur.FILTER)

    return builder.build()

def search(searcher, query, top=10):
    hits = searcher.search(query, top)
    stored = searcher.storedFields()

    results = []
    for hit in hits.scoreDocs:
        doc = stored.document(hit.doc)
        results.append((doc.get("key"), doc.get("name"), hit.score))

    return hits.totalHits.value(), results

def print_results(text, top=10, wiki=True, hardiness=None, height_min=None, height_max=None):
    """Search one query and print the parsed query and the top trees
    (called by this module and by the search.py of the repository root)."""
    start_vm()
    path = INDEX_DIR if wiki else NOWIKI_DIR
    reader, searcher = open_searcher(path)
    parser = make_parser()
    query = build_query(parser, text, hardiness, height_min, height_max)
    total, results = search(searcher, query, top)

    print(f"index: {path}")
    print(f"query: {query}")        # the parsed query: fields, boosts, analyzed terms
    print(f"hits:  {total}\n")
    for rank, (key, name, score) in enumerate(results, start=1):
        print(f"{rank:3}. {score:7.3f}  {name}")

    reader.close()

if __name__ == "__main__":
    arg_parser = argparse.ArgumentParser(description="Search the Lucene index of trees (TF-IDF, ClassicSimilarity).")
    arg_parser.add_argument("query", nargs="?", default="",
                            help='Lucene syntax: AND / OR / -word, "phrase"~2, word~ (fuzzy), field:value')
    arg_parser.add_argument("--hardiness", type=int, help="only trees hardy in this zone (Range)")
    arg_parser.add_argument("--height-min", type=int, help="the tree is at least this tall, in cm (Range)")
    arg_parser.add_argument("--height-max", type=int, help="the tree is at most this tall, in cm (Range)")
    arg_parser.add_argument("--top", type=int, default=10, help="number of results (default 10)")
    arg_parser.add_argument("--no-wiki", action="store_true", help="search the index without Wikipedia")
    args = arg_parser.parse_args()

    print_results(args.query, args.top, not args.no_wiki, args.hardiness, args.height_min, args.height_max)
