"""
A row of output/spark/trees_wiki -> values of the Lucene fields.
Pure Python (no lucene import), so that the tests run on Windows too.
"""

import re

from indexing.tokenizer import value_tokens

# Lucene text field -> keys of a row (analyzed, full-text)
TEXT_FIELDS = {
    "names": ("name", "common_names", "synonyms", "cultivars",
            "wiki_title", "wiki_common_names", "wiki_synonyms"),
    "description": ("tso_description", "gardenia_description", "gardenia_highlights",
                    "wiki_lead", "wiki_description"),
    "genus_description": ("tso_genus_description",),
    "distribution": ("tso_distribution", "tso_habitat", "gardenia_origin",
                    "wiki_distribution", "wiki_ecology"),
    "uses": ("wiki_uses",),
    "categories": ("wiki_categories",),
}

# Lucene keyword field -> keys with short values, prefix dropped (exposure:full_sun -> full_sun)
KEYWORD_FIELDS = {
    "rhs": ("tso_rhs",),
    "conservation": ("tso_conservation", "wiki_status"),
    "plant_type": ("gardenia_plant_type",),
    "exposure": ("gardenia_exposure",),
    "season": ("gardenia_season",),
    "water": ("gardenia_water",),
    "soil": ("gardenia_soil",),
    "ph": ("gardenia_ph",),
    "drainage": ("gardenia_drainage",),
}

# Lucene int field -> keys with zone ranges (hardiness:4-7)
ZONE_FIELDS = {
    "hardiness": ("tso_hardiness", "gardenia_hardiness"),
    "heat_zone": ("gardenia_heat_zones",),
}

SIZE_FIELDS = {"height": "gardenia_height", "spread": "gardenia_spread"}
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)(cm|m)\b")

def items(value) -> list[str]:
    """None, '' or [] -> []; 'text' -> ['text']; a list -> the list without empty strings."""
    values = value if isinstance(value, list) else [value]
    return [item for item in values if item]


def unique(values: list[str]) -> list[str]:
    """Duplicates dropped, case ignored, the first one kept."""
    seen = set()
    result = []
    for value in values:
        key = value.lower()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result

def zones(value: str) -> list[int]:
    zones_list = value_tokens(value)
    result = []
    for zone in zones_list:
        result.append(int(zone.partition(":")[2]))
    return result
    

def size_cm(value: str) -> tuple[int, int] | None:
    """'height:4.6m-6.1m' -> (460, 610), 'height:120cm-3.7m' -> (120, 370),
    'spread:3m' -> (300, 300), '' -> None."""
    sizes = [round(float(number) * (100 if unit == "m" else 1))
             for number, unit in SIZE_RE.findall(value)]
    return (min(sizes), max(sizes)) if sizes else None


def strip_name(value: str) -> str:
    """'exposure:full_sun' -> 'full_sun'."""
    return value.partition(":")[2]


def lucene_fields(row: dict, wiki: bool = True) -> dict[str, list]:
    """A trees_wiki row -> {Lucene field: list of values}; only non-empty fields.
    wiki=False leaves out every wiki_* key (the index without Wikipedia)."""
    if not wiki:
        row = {key: value for key, value in row.items() if not key.startswith("wiki_")}
    out = {}

    for field, keys in TEXT_FIELDS.items():
        out[field] = unique([text for key in keys for text in items(row.get(key))])

    for field, keys in KEYWORD_FIELDS.items():
        out[field] = unique([strip_name(value) for key in keys for value in items(row.get(key))])
    for field in ("family", "genus"):
        out[field] = [value.lower() for value in items(row.get(field))]
    out["source"] = items(row.get("sources")) + (["wiki"] if row.get("wiki_title") else [])

    for field, keys in ZONE_FIELDS.items():
        out[field] = sorted({zone for key in keys for zone in zones(row.get(key, ""))})

    for name, key in SIZE_FIELDS.items():
        size = size_cm(row.get(key, ""))
        if size:
            out[f"{name}_min"], out[f"{name}_max"] = [size[0]], [size[1]]

    return {field: values for field, values in out.items() if values}
