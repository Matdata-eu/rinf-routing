"""Curated network data (#225): the LHS file, its edges, transfer links and finding."""

from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DCTERMS

from rinf_routing.engine.stopgap.reporter import NOT_IN_RINF, not_in_rinf
from rinf_routing.levels import level_of
from rinf_routing.models import Level
from rinf_routing.network import curated, links
from rinf_routing.network.rule_data import RR

ROOT = Path(__file__).resolve().parents[2]
LHS = "http://w3id.org/rinf-routing/curated/lhs/"
ERA = "http://data.europa.eu/949/"


def _lhs() -> Graph:
    return curated.read(ROOT / "data" / "curated")


def test_the_lhs_is_four_curated_1520_sections_between_five_points():
    g = _lhs()
    edges = curated.edges(g)
    assert [(e.source.rsplit("op-", 1)[1], e.target.rsplit("op-", 1)[1]) for e in edges] == [
        ("bilgoraj", "slawkow-poludniowy"),
        ("hrubieszow", "zamosc-bortatycze"),
        ("most-na-bugu", "hrubieszow"),
        ("zamosc-bortatycze", "bilgoraj"),
    ]
    # the kilometre posts: the border on the Bug 0.000, Sławków Południowy LHS 394.650
    assert round(sum(e.cost for e in edges)) == 394_650
    assert all(e.level == "sol" and e.reverse_cost == e.cost and e.track.startswith(LHS + "track-") for e in edges)
    assert all(e.geom.startswith("LINESTRING(") and e.country.endswith("/POL") for e in edges)
    for e in edges:
        t = URIRef(e.track)
        assert g.value(t, URIRef(ERA + "wheelSetGauge")) == URIRef(ERA + "concepts/nominal-track-gauges/40")
    # every element is marked and cited
    for s in set(g.subjects(RR.curated, None)):
        assert g.value(s, RR.curated) == Literal(True) and g.value(s, DCTERMS.source) is not None, s
    assert len(set(g.subjects(RR.curated, Literal(True)))) == 18
    assert not set(
        g.subjects(RR.source, None)
    )  # rr:source is an edge's source vertex  # the IM, 5 points, 4 x (section, track, contact line)


def test_not_electrified_gives_the_energy_rules_none_value():
    g = curated.with_implied(_lhs(), (ROOT / "rules" / "rules.ttl").read_text())
    cls = URIRef(LHS + "cls-hrubieszow--zamosc-bortatycze")
    assert g.value(cls, URIRef(ERA + "energySupplySystem")) == URIRef(ERA + "concepts/contact-line-systems/40")


def test_each_point_transfers_to_the_plk_station_both_ways():
    ops = [
        links.Op("urn:plk:hrubieszow", "g", "PL 06610", "station", micro=True),
        links.Op("urn:plk:slawkow", "g", "PL07425", "station"),
    ]
    edges, unmatched = curated.transfers(_lhs(), ops)
    assert unmatched == ["PL06596", "PL06640"]
    arcs = {(e.source, e.target) for e in edges}
    assert arcs == {
        (LHS + "op-hrubieszow", "urn:plk:hrubieszow#dep"),
        ("urn:plk:hrubieszow#arr", LHS + "op-hrubieszow"),
        (LHS + "op-slawkow-poludniowy", "urn:plk:slawkow"),
        ("urn:plk:slawkow", LHS + "op-slawkow-poludniowy"),
    }
    assert not any("most-na-bugu" in a or "most-na-bugu" in b for a, b in arcs)  # 1520 mm only
    assert all(e.level == "border" and e.cost == 0 and e.link.startswith("urn:rr:curated-transfer:") for e in edges)
    assert len(edges) == 4


def test_no_folder_is_no_curated_data(tmp_path):
    assert len(curated.read(tmp_path / "none")) == 0
    (tmp_path / "bad.ttl").write_text("not turtle")
    assert len(curated.read(tmp_path)) == 0
    assert curated.edges(Graph()) == []


def test_a_curated_track_is_unknown_not_in_rinf():
    f = not_in_rinf("urn:t", ["https://example.org/a"])
    assert f.rule == NOT_IN_RINF and f.key == "notInRinf" and f.elements == ["urn:t"]
    assert f.message == "Not in RINF: curated from public sources (https://example.org/a)."
    assert level_of([f]) is Level.B
