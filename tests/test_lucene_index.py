"""
Tests of the Lucene index on three small trees: the analyzers, the documents
and every query type (Boolean, Phrase, Fuzzy, a keyword field, Range) over a
real index written by lucene_index.indexer into a temporary folder.

PyLucene runs only in Docker; on Windows these tests are skipped.

  docker compose -f docker/docker-compose.yml run --rm lucene python -m unittest tests.test_lucene_index
"""

import tempfile
import unittest
from pathlib import Path

try:
    from lucene_index.analyzer import build_analyzer, start_vm, tokens
    from lucene_index.indexer import build_index, tree_document
    from lucene_index.search import build_query, make_parser, open_searcher, search
    HAVE_LUCENE = True
except ImportError:     # no PyLucene (Windows)
    HAVE_LUCENE = False

FAGUS = {
    "key": "fagus sylvatica", "name": "Fagus sylvatica", "family": "Fagaceae", "genus": "Fagus",
    "sources": ["tso", "gardenia"], "urls": ["https://www.treesandshrubsonline.org/articles/fagus/fagus-sylvatica/"],
    "common_names": ["European beech"],
    "tso_description": "Large deciduous tree with smooth grey bark.",
    "tso_hardiness": "hardiness:4-7", "gardenia_height": "height:15.2m-18.3m",
    "gardenia_soil": ["soil:clay", "soil:loam"],
    "wiki_title": "Fagus sylvatica", "wiki_url": "https://en.wikipedia.org/wiki/Fagus_sylvatica",
    "wiki_uses": "Planted for timber.", "wiki_categories": ["Trees of Europe"],
}
BETULA = {
    "key": "betula papyrifera", "name": "Betula papyrifera", "family": "Betulaceae", "genus": "Betula",
    "sources": ["tso"], "urls": ["https://www.treesandshrubsonline.org/articles/betula/betula-papyrifera/"],
    "common_names": ["Paper birch"],
    "tso_description": "Deciduous tree with white paper bark peeling in thin layers.",
    "tso_hardiness": "hardiness:2-6",
}
MAGNOLIA = {
    "key": "magnolia grandiflora", "name": "Magnolia grandiflora", "family": "Magnoliaceae", "genus": "Magnolia",
    "sources": ["gardenia"], "urls": ["https://www.gardenia.net/plant/magnolia-grandiflora"],
    "common_names": ["Southern magnolia"],
    "gardenia_description": "Evergreen tree with large white fragrant flowers.",
    "gardenia_hardiness": "hardiness:7-9", "gardenia_height": "height:6m-9m",
    "gardenia_soil": ["soil:clay"],
}
ROWS = [BETULA, FAGUS, MAGNOLIA]


@unittest.skipUnless(HAVE_LUCENE, "PyLucene runs only in Docker")
class Analyzers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start_vm()
        cls.analyzer = build_analyzer()

    def test_text_fields_are_stemmed(self):
        self.assertEqual(tokens(self.analyzer, "description", "Magnolia's well-drained soils, Österreich"),
                         ["magnolia", "well", "drain", "soil", "osterreich"])

    def test_names_are_not_stemmed(self):
        self.assertEqual(tokens(self.analyzer, "names", "Fagus sylvatica"), ["fagus", "sylvatica"])
        self.assertEqual(tokens(self.analyzer, "description", "Fagus sylvatica"), ["fagu", "sylvatica"])

    def test_keyword_fields_stay_one_term(self):
        self.assertEqual(tokens(self.analyzer, "family", "Fagaceae"), ["fagaceae"])
        self.assertEqual(tokens(self.analyzer, "drainage", "moist_but_well-drained"), ["moist_but_well-drained"])


@unittest.skipUnless(HAVE_LUCENE, "PyLucene runs only in Docker")
class TreeDocument(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start_vm()

    def test_key_and_name_stored(self):
        doc = tree_document(FAGUS, wiki=True)
        self.assertEqual(doc.get("key"), "fagus sylvatica")
        self.assertEqual(doc.get("name"), "Fagus sylvatica")
        self.assertEqual(doc.get("wiki_url"), FAGUS["wiki_url"])

    def test_numbers_stored_for_the_output(self):
        doc = tree_document(FAGUS, wiki=True)
        self.assertEqual([field.numericValue().intValue() for field in doc.getFields("hardiness")
                          if field.fieldType().stored()], [4, 5, 6, 7])

    def test_without_wiki(self):
        doc = tree_document(FAGUS, wiki=False)
        self.assertIsNone(doc.get("wiki_url"))
        self.assertEqual(len(doc.getFields("uses")), 0)
        self.assertEqual([field.stringValue() for field in doc.getFields("source")], ["tso", "gardenia"])


@unittest.skipUnless(HAVE_LUCENE, "PyLucene runs only in Docker")
class Search(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start_vm()
        cls.folder = tempfile.TemporaryDirectory()
        build_index(ROWS, Path(cls.folder.name, "wiki"), wiki=True)
        build_index(ROWS, Path(cls.folder.name, "nowiki"), wiki=False)
        cls.reader, cls.searcher = open_searcher(Path(cls.folder.name, "wiki"))
        cls.nowiki_reader, cls.nowiki_searcher = open_searcher(Path(cls.folder.name, "nowiki"))
        cls.parser = make_parser()

    @classmethod
    def tearDownClass(cls):
        cls.reader.close()
        cls.nowiki_reader.close()
        cls.folder.cleanup()

    def keys(self, text, searcher=None, **ranges):
        """The keys of the hits, best first."""
        query = build_query(self.parser, text, **ranges)
        _, results = search(searcher or self.searcher, query)
        return [key for key, _, _ in results]

    def scores(self, text, **ranges):
        _, results = search(self.searcher, build_query(self.parser, text, **ranges))
        return {key: score for key, _, score in results}

    def test_classic_similarity(self):
        self.assertEqual(self.searcher.getSimilarity().toString(), "ClassicSimilarity")

    def test_or_is_the_default(self):
        self.assertEqual(set(self.keys("grey white")), {"fagus sylvatica", "betula papyrifera", "magnolia grandiflora"})

    def test_boolean_and_not(self):
        self.assertEqual(set(self.keys("deciduous AND bark")), {"fagus sylvatica", "betula papyrifera"})
        self.assertEqual(self.keys("white -evergreen"), ["betula papyrifera"])

    def test_phrase(self):
        self.assertEqual(self.keys('"paper bark"'), ["betula papyrifera"])
        self.assertEqual(self.keys('"bark paper"'), [])
        self.assertEqual(self.keys("paper bark")[0], "betula papyrifera")      # OR: fagus has bark too
        self.assertIn("fagus sylvatica", self.keys("paper bark"))

    def test_fuzzy(self):
        self.assertEqual(self.keys("names:magnolai"), [])
        self.assertEqual(self.keys("names:magnolai~"), ["magnolia grandiflora"])

    def test_common_names(self):
        # "beech" and "magnolia" are only in the names field
        self.assertEqual(self.keys("beech"), ["fagus sylvatica"])
        self.assertEqual(self.keys("magnolia"), ["magnolia grandiflora"])

    def test_keyword_field_in_the_query(self):
        self.assertEqual(set(self.keys("soil:Clay")), {"fagus sylvatica", "magnolia grandiflora"})
        self.assertEqual(self.keys("family:fagaceae"), ["fagus sylvatica"])

    def test_range_hardiness(self):
        self.assertEqual(self.keys("", hardiness=3), ["betula papyrifera"])
        self.assertEqual(set(self.keys("", hardiness=7)), {"fagus sylvatica", "magnolia grandiflora"})
        self.assertEqual(self.keys("", hardiness=10), [])

    def test_range_height_in_cm(self):
        self.assertEqual(self.keys("", height_max=1000), ["magnolia grandiflora"])
        self.assertEqual(self.keys("", height_min=1500), ["fagus sylvatica"])
        self.assertEqual(self.keys("", height_min=500, height_max=2000), ["fagus sylvatica", "magnolia grandiflora"])

    def test_tree_without_a_height_does_not_pass_a_range(self):
        self.assertNotIn("betula papyrifera", self.keys("", height_min=0))

    def test_filter_does_not_change_the_score(self):
        without = self.scores("tree")
        with_filter = self.scores("tree", hardiness=7)
        self.assertEqual(set(with_filter), {"fagus sylvatica", "magnolia grandiflora"})
        for key, score in with_filter.items():
            self.assertAlmostEqual(score, without[key])

    def test_only_filters_score_one(self):
        self.assertEqual(set(self.scores("", hardiness=7).values()), {1.0})

    def test_wiki_fields_only_in_the_wiki_index(self):
        self.assertEqual(self.keys("timber"), ["fagus sylvatica"])
        self.assertEqual(self.keys("timber", self.nowiki_searcher), [])
        self.assertEqual(self.keys('categories:"trees of europe"'), ["fagus sylvatica"])


if __name__ == "__main__":
    unittest.main()
