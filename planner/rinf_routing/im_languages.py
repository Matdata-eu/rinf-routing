"""Operating languages of infrastructure managers (ADR 0016, #234), from data/im-languages.ttl.

``required(im, country)`` gives what a driver needs on an IM's lines: any one of the languages,
at the level. An entry for the IM itself wins over its country's entry. The driver cover
(POST /api/drivers/cover) reads it; nothing about a driver is stored or logged here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from rdflib import RDF, Graph, Literal

from .config import get_settings
from .network.rule_data import RR

log = logging.getLogger(__name__)

_REPO_FILE = Path(__file__).resolve().parents[2] / "data" / "im-languages.ttl"
DEFAULT_LEVEL = "B1"


@dataclass(frozen=True)
class Required:
    languages: tuple[str, ...]  # ISO 639-1, any one is enough
    level: str = DEFAULT_LEVEL
    checked: bool = False  # checked against the IM's Network Statement


def path() -> Path | None:
    configured = Path(get_settings().im_languages_path)
    if configured.exists():
        return configured
    return _REPO_FILE if _REPO_FILE.exists() else None


def read(file: Path | None = None) -> tuple[dict[str, Required], dict[str, Required]]:
    """(by IM IRI, by country IRI). A missing or broken file gives no entries, with a warning."""
    file = file or path()
    by_im: dict[str, Required] = {}
    by_country: dict[str, Required] = {}
    if file is None:
        log.warning("IM languages: no file")
        return by_im, by_country
    g = Graph()
    try:
        g.parse(file, format="turtle")
    except Exception as e:
        log.warning("IM languages: %s does not parse: %s", file, e)
        return by_im, by_country
    for e in g.subjects(RDF.type, RR.OperatingLanguages):
        req = Required(
            languages=tuple(sorted(str(x) for x in g.objects(e, RR.language))),
            level=str(g.value(e, RR.requiredLevel) or DEFAULT_LEVEL),
            checked=g.value(e, RR.checked) == Literal(True),
        )
        for im in g.objects(e, RR.infrastructureManager):
            by_im[str(im)] = req
        for c in g.objects(e, RR.forCountry):
            by_country[str(c)] = req
    return by_im, by_country


@cache
def _table() -> tuple[dict[str, Required], dict[str, Required]]:
    return read()


def required(im: str | None, country: str | None) -> Required | None:
    """What a driver needs on ``im``'s lines in ``country`` (country IRI or ISO alpha-3 code);
    None when neither is in the table."""
    by_im, by_country = _table()
    if im and im in by_im:
        return by_im[im]
    if country and "/" not in country:
        country = "http://publications.europa.eu/resource/authority/country/" + country
    return by_country.get(country) if country else None
