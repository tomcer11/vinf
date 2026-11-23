"""
Tests of lucene_index/values.py: a row of output/spark/trees_wiki -> values
of the Lucene fields. Pure Python, no Lucene needed (runs on Windows too).

  python -m unittest tests.test_lucene_values
"""

import unittest

from lucene_index.values import lucene_fields, size_cm, strip_name, zones

ROW = {
    "key": "acer palmatum",
    "name": "Acer palmatum",
    "family": "Sapindaceae",
    "genus": "Acer",
    "sources": ["tso", "gardenia"],
    "urls": ["https://www.treesandshrubsonline.org/articles/acer/acer-palmatum/"],
    "common_names": ["Japanese maple"],
    "tso_authors": "Thunb.",
    "tso_description": "Deciduous tree with palmate leaves.",
    "tso_hardiness": "hardiness:5-8",
    "tso_conservation": "conservation:lc",
    "gardenia_hardiness": "hardiness:6-9",
    "gardenia_height": "height:4.6m-7.6m",
    "gardenia_exposure": ["exposure:full_sun", "exposure:partial_sun"],
    "wiki_title": "Acer palmatum",
    "wiki_common_names": ["Japanese Maple", "palmate maple"],
    "wiki_lead": "Acer palmatum is a species of woody plant native to Japan.",
    "wiki_status": "conservation:lc",
    "wiki_uses": "Popular for bonsai.",
    "wiki_categories": ["Flora of Japan", "Garden plants"],
}


class StripName(unittest.TestCase):
    def test_prefix_removed(self):
        self.assertEqual(strip_name("exposure:full_sun"), "full_sun")
        self.assertEqual(strip_name("drainage:moist_but_well-drained"), "moist_but_well-drained")


class Zones(unittest.TestCase):
    def test_range_written_out(self):
        self.assertEqual(zones("hardiness:4-7"), [4, 5, 6, 7])

    def test_sub_zones_dropped(self):
        self.assertEqual(zones("hardiness:6b"), [6])
        self.assertEqual(zones("hardiness:8b-9a"), [8, 9])

    def test_odd_tso_values(self):
        self.assertEqual(zones("hardiness:8-_9-10"), [8, 9, 10])
        self.assertEqual(zones("hardiness:5_-4"), [4, 5])

    def test_empty(self):
        self.assertEqual(zones(""), [])


class SizeCm(unittest.TestCase):
    def test_meters(self):
        self.assertEqual(size_cm("height:4.6m-6.1m"), (460, 610))

    def test_centimeters(self):
        self.assertEqual(size_cm("height:90cm-150cm"), (90, 150))

    def test_mixed_units(self):
        self.assertEqual(size_cm("height:120cm-3.7m"), (120, 370))

    def test_single_value(self):
        self.assertEqual(size_cm("spread:3m"), (300, 300))

    def test_empty(self):
        self.assertIsNone(size_cm(""))


class LuceneFields(unittest.TestCase):
    def setUp(self):
        self.fields = lucene_fields(ROW)

    def test_names_from_all_sources_without_duplicates(self):
        names = self.fields["names"]
        self.assertEqual(names, ["Acer palmatum", "Japanese maple", "palmate maple"])

    def test_description_merges_sources(self):
        self.assertEqual(self.fields["description"], [ROW["tso_description"], ROW["wiki_lead"]])

    def test_lists_and_strings(self):
        self.assertEqual(self.fields["uses"], ["Popular for bonsai."])
        self.assertEqual(self.fields["categories"], ["Flora of Japan", "Garden plants"])

    def test_keywords_without_prefix(self):
        self.assertEqual(self.fields["exposure"], ["full_sun", "partial_sun"])
        self.assertEqual(self.fields["conservation"], ["lc"])
        self.assertEqual(self.fields["family"], ["sapindaceae"])
        self.assertEqual(self.fields["genus"], ["acer"])

    def test_source(self):
        self.assertEqual(self.fields["source"], ["tso", "gardenia", "wiki"])

    def test_hardiness_union(self):
        self.assertEqual(self.fields["hardiness"], [5, 6, 7, 8, 9])

    def test_sizes(self):
        self.assertEqual(self.fields["height_min"], [460])
        self.assertEqual(self.fields["height_max"], [760])

    def test_empty_fields_left_out(self):
        for name in ("spread_min", "heat_zone", "soil", "distribution", "genus_description"):
            self.assertNotIn(name, self.fields)

    def test_not_indexed_keys_left_out(self):
        for name in ("key", "urls", "tso_authors", "wiki_title"):
            self.assertNotIn(name, self.fields)

    def test_without_wiki(self):
        fields = lucene_fields(ROW, wiki=False)
        self.assertEqual(fields["names"], ["Acer palmatum", "Japanese maple"])
        self.assertEqual(fields["description"], [ROW["tso_description"]])
        self.assertEqual(fields["source"], ["tso", "gardenia"])
        self.assertEqual(fields["conservation"], ["lc"])
        self.assertNotIn("uses", fields)
        self.assertNotIn("categories", fields)


if __name__ == "__main__":
    unittest.main()
