"""What the build copies into net-{env} for the rules, and the train profiles (issue #44)."""

import pytest

from rinf_routing.engine.stopgap import profiles
from rinf_routing.models import CombinedTrain, CombinedValue
from rinf_routing.network import rule_data
from rinf_routing.network.rule_data import Step

ERA = "http://data.europa.eu/949/"
HEAD = """PREFIX compat: <http://w3id.org/tripletrail/compat#>
PREFIX sh: <http://www.w3.org/ns/shacl#>
PREFIX era: <http://data.europa.eu/949/>
PREFIX rr: <http://w3id.org/rinf-routing/ns#>
PREFIX ex: <http://example.org/>
"""


def test_the_shipped_rules_give_their_paths_and_vehicle_predicates():
    ttl = rule_data.read_rules()
    chains = rule_data.chains(ttl)
    assert (Step(ERA + "contactLineSystem"), Step(ERA + "energySupplySystem")) in chains
    assert (Step(ERA + "wheelSetGauge"),) in chains
    assert (Step(ERA + "trackLoadCapability"), Step(ERA + "loadCapabilityLineCategory")) in chains
    paths = rule_data.vehicle_paths(ttl)
    assert paths["wheelSetGauge"] == ERA + "wheelSetGauge"
    assert paths["energySupplySystem"] == ERA + "energySupplySystem"


def test_a_sequence_gives_one_query_per_step():
    qs = rule_data.queries([(Step(ERA + "contactLineSystem"), Step(ERA + "energySupplySystem"))], (ERA + "Track",))
    track = f"VALUES ?kind {{ <{ERA}Track> }} ?x0 a ?kind ."
    assert qs == [
        f"CONSTRUCT {{ ?x0 <{ERA}contactLineSystem> ?x1 . }} WHERE {{ {track} ?x0 <{ERA}contactLineSystem> ?x1 . }}",
        f"CONSTRUCT {{ ?x1 <{ERA}energySupplySystem> ?x2 . }} WHERE {{ {track} "
        f"?x0 <{ERA}contactLineSystem> ?x1 . ?x1 <{ERA}energySupplySystem> ?x2 . }}",
    ]
    assert all(f"<{ERA}RunningTrack>" in q for q in rule_data.queries([(Step(ERA + "wheelSetGauge"),)]))


def test_alternative_inverse_and_sub_rule_paths():
    ttl = (
        HEAD
        + """
ex:height a compat:Rule ; compat:vehiclePath ex:h ;
    compat:edgePath [ sh:alternativePath ( ex:maxHeight ( [ sh:inversePath ex:over ] ex:maxHeight ) ) ] .
ex:load a compat:Rule ; compat:vehiclePath ex:cat ; compat:edgePath ex:loadCapability ;
    compat:field ex:loadCat ; compat:selectBy ex:loadSpeed .
ex:loadCat a compat:Rule ; compat:vehiclePath ex:cat ; compat:edgePath ex:category .
ex:loadSpeed a compat:Rule ; compat:vehiclePath ex:speed ; compat:edgePath ex:speed .
"""
    )
    ex = "http://example.org/"
    assert rule_data.chains(ttl) == [
        (Step(ex + "loadCapability"),),
        (Step(ex + "loadCapability"), Step(ex + "category")),
        (Step(ex + "loadCapability"), Step(ex + "speed")),
        (Step(ex + "maxHeight"),),
        (Step(ex + "over", inverse=True), Step(ex + "maxHeight")),
    ]
    inverse = rule_data.queries([(Step(ex + "over", inverse=True),)])[0]
    assert inverse.startswith(f"CONSTRUCT {{ ?x1 <{ex}over> ?x0 . }}")


def test_a_repeated_path_is_refused():
    ttl = HEAD + "ex:r a compat:Rule ; compat:vehiclePath ex:v ; compat:edgePath [ sh:zeroOrMorePath ex:next ] ."
    with pytest.raises(rule_data.UnsupportedPath):
        rule_data.chains(ttl)


PATHS = {"wheelSetGauge": ERA + "wheelSetGauge", "energySupplySystem": ERA + "energySupplySystem"}
G1435 = ERA + "concepts/nominal-track-gauges/30"
AC25 = ERA + "concepts/energy-supply-systems/AC25"


def test_a_profile_holds_only_rule_values_and_is_named_by_them():
    p = profiles.profile({"wheelSetGauge": [G1435], "energySupplySystem": [AC25], "label": "Grain train"}, PATHS)
    assert p.iri.startswith("urn:rr:profile:") and len(p.iri) == len("urn:rr:profile:") + 64
    assert p.triples == tuple(
        sorted(
            [
                f"<{p.iri}> <{ERA}energySupplySystem> <{AC25}> .",
                f"<{p.iri}> <{ERA}wheelSetGauge> <{G1435}> .",
                f"<{p.iri}> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://w3id.org/rinf-routing/ns#TrainProfile> .",
            ]
        )
    )
    assert "Grain" not in p.ntriples


def test_the_same_values_give_the_same_profile_in_any_order():
    a = profiles.profile({"wheelSetGauge": [G1435, ERA + "x"], "energySupplySystem": AC25}, PATHS)
    b = profiles.profile({"energySupplySystem": [AC25], "wheelSetGauge": [ERA + "x", G1435]}, PATHS)
    c = profiles.profile({"energySupplySystem": [AC25], "wheelSetGauge": [G1435]}, PATHS)
    assert a == b and a.iri != c.iri


def test_numbers_and_missing_values():
    p = profiles.profile({"lengthOfTrain": 600, "wheelSetGauge": None}, PATHS | {"lengthOfTrain": ERA + "length"})
    assert f'<{p.iri}> <{ERA}length> "600"^^<http://www.w3.org/2001/XMLSchema#integer> .' in p.triples
    assert not any("wheelSetGauge" in t for t in p.triples)


def test_from_a_combined_train():
    train = CombinedTrain(train="t", values=[CombinedValue(key="wheelSetGauge", value=[G1435], set_by=["loco"])])
    assert profiles.from_combined(train, PATHS) == profiles.profile({"wheelSetGauge": [G1435]}, PATHS)


def test_a_value_cannot_inject_sparql():
    evil = "http://x> . <urn:a> <urn:b> <urn:c"
    p = profiles.profile({"wheelSetGauge": [evil, "urn:ok:1", 'http://x/"y'], "energySupplySystem": "x}"}, PATHS)
    assert f"<{ERA}wheelSetGauge> <urn:ok:1> ." in " ".join(p.triples)
    assert f'<{ERA}wheelSetGauge> "http://x> . <urn:a> <urn:b> <urn:c" .' in " ".join(p.triples)
    assert f'<{ERA}wheelSetGauge> "http://x/\\"y" .' in " ".join(p.triples)
    assert f'<{ERA}energySupplySystem> "x}}" .' in " ".join(p.triples)
    # Every line is one well-formed triple: the evil value stayed inside its literal.
    from rdflib import Graph

    assert len(Graph().parse(data=p.ntriples, format="nt")) == len(p.triples)


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan")])
def test_non_finite_numbers_are_refused(bad):
    with pytest.raises(ValueError):
        profiles.profile({"wheelSetGauge": bad}, PATHS)
