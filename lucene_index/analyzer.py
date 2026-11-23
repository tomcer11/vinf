"""
Lucene analyzers, the replacement of indexing/tokenizer.py. A tokenizer
followed by a chain of filters, built from named components by CustomAnalyzer:

  text     standard -> englishPossessive -> lowercase -> asciiFolding -> stop -> porterStem
           "Magnolia's well-drained soils" -> magnolia well drain soil
  names    the same without stop words and stemming, so that a fuzzy query
           compares whole names (fagus stays fagus, not fagu)
  keyword  the whole value as one lowercase term (family, genus, exposure, ...)

A PerFieldAnalyzerWrapper picks the analyzer by the field name (text by default).
The same analyzer is used by the indexer and by the QueryParser of the search,
otherwise the terms of a query would not match the terms of the index.

Check of the analyzers (in Docker, PyLucene does not run on Windows):
  docker compose -f docker/docker-compose.yml run --rm lucene python -m lucene_index.analyzer
"""

import lucene
from java.util import HashMap
from org.apache.lucene.analysis.custom import CustomAnalyzer
from org.apache.lucene.analysis.miscellaneous import PerFieldAnalyzerWrapper
from org.apache.lucene.analysis.tokenattributes import CharTermAttribute
from lucene_index.values import KEYWORD_FIELDS

KEYWORDS = tuple(KEYWORD_FIELDS) + ("key", "family", "genus", "source")

def start_vm():
    if lucene.getVMEnv() is None:
        lucene.initVM()

def custom_analyzer(tokenizer, *filters):
    builder = CustomAnalyzer.builder()
    builder.withTokenizer(tokenizer, [])

    for name in filters:
        builder.addTokenFilter(name, [])

    builder.withPositionIncrementGap(100)

    return builder.build()

def build_analyzer():
    text_analyzer = custom_analyzer("standard", "englishPossessive", "lowercase", 
                                                 "asciiFolding", "stop", "porterStem")
    names_analyzer = custom_analyzer("standard", "englishPossessive", "lowercase", 
                                                 "asciiFolding")
    keyword_analyzer = custom_analyzer("keyword", "lowercase")

    per_field = HashMap()
    per_field.put("names", names_analyzer)

    for keyword in KEYWORDS:
        per_field.put(keyword, keyword_analyzer)

    return PerFieldAnalyzerWrapper(text_analyzer, per_field)

def tokens(analyzer, field, text) -> list[str]:
    stream = analyzer.tokenStream(field, text)
    term = stream.addAttribute(CharTermAttribute.class_)
    stream.reset()
    
    result = []
    while stream.incrementToken():
        result.append(term.toString())
    
    stream.end()
    stream.close()

    return result

if __name__ == "__main__":
    start_vm()
    analyzer = build_analyzer()
    test = [("description", "Magnolia's well-drained soils, Österreich"),
            ("names", "Fagus sylvatica"),
            ("description", "Fagus sylvatica"),
            ("family", "Fagaceae")]

    for i in test:
        print(i[0], i[1], tokens(analyzer, i[0], i[1]))