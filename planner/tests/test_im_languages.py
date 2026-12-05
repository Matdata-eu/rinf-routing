"""Operating languages of the IMs (#234, ADR 0016): the curated file and its lookup."""

import re
from pathlib import Path

from rinf_routing import im_languages

FILE = Path(__file__).resolve().parents[2] / "data" / "im-languages.ttl"
C = "http://publications.europa.eu/resource/authority/country/"
# Countries with an IM in RINF PROD (2026-12-05), plus Lithuania.
PROD = "AUT BEL BGR CHE CZE DEU DNK ESP EST FIN FRA GRC HRV HUN IRL ITA LTU LUX LVA NLD NOR POL PRT ROU SVK SVN SWE"


def test_every_prod_country_has_iso_639_1_languages_at_a_cefr_level():
    by_im, by_country = im_languages.read(FILE)
    assert {c.removeprefix(C) for c in by_country} >= set(PROD.split())
    for req in [*by_im.values(), *by_country.values()]:
        assert req.languages and all(re.fullmatch(r"[a-z]{2}", lang) for lang in req.languages)
        assert req.level in ("A1", "A2", "B1", "B2", "C1", "C2")


def test_regional_countries_accept_any_of_their_languages():
    _, by_country = im_languages.read(FILE)
    assert by_country[C + "BEL"].languages == ("fr", "nl")
    assert by_country[C + "CHE"].languages == ("de", "fr", "it")
    assert by_country[C + "DEU"].languages == ("de",) and by_country[C + "DEU"].level == "B1"


def test_an_im_entry_wins_over_its_country(tmp_path, monkeypatch):
    f = tmp_path / "l.ttl"
    f.write_text(
        FILE.read_text()
        + """
<urn:im:x> a rr:OperatingLanguages ; rr:infrastructureManager <urn:im:x-role> ;
    rr:language "en" ; rr:requiredLevel "B2" ; rr:checked true .
"""
    )
    table = im_languages.read(f)
    monkeypatch.setattr(im_languages, "_table", lambda: table)
    assert im_languages.required("urn:im:x-role", "DEU") == im_languages.Required(("en",), "B2", True)
    assert im_languages.required("urn:im:other", "DEU").languages == ("de",)
    assert im_languages.required("urn:im:other", C + "ITA").languages == ("it",)
    assert im_languages.required(None, None) is None


def test_a_missing_or_broken_file_gives_no_entries(tmp_path):
    bad = tmp_path / "bad.ttl"
    bad.write_text("not turtle")
    assert im_languages.read(bad) == ({}, {})


def test_a_checked_entry_cites_its_network_statement():
    from rdflib import Graph, Literal, URIRef
    from rdflib.namespace import DCTERMS, RDF

    from rinf_routing.network.rule_data import RR

    g = Graph().parse(FILE, format="turtle")
    eur_lex = URIRef("https://eur-lex.europa.eu/eli/dir/2016/882/oj")
    checked = [e for e in g.subjects(RDF.type, RR.OperatingLanguages) if g.value(e, RR.checked) == Literal(True)]
    assert len(checked) >= 8
    for e in checked:
        sources = set(g.objects(e, DCTERMS.source)) - {eur_lex}
        assert sources and not any("era.europa.eu" in str(s) for s in sources), e
        assert g.value(e, DCTERMS.bibliographicCitation), e
