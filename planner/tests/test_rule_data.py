"""What the build copies into net-{env} for the rules, and the train profiles (issue #44)."""

import pytest

from rinf_routing.engine.stopgap import profiles
from rinf_routing.models import CombinedTrain, CombinedValue
from rinf_routing.network import rule_data
from rinf_routing.network.rule_data import Step, VehiclePath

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
    assert (Step(ERA + "maximumPermittedSpeed"),) in chains  # rr:brakingDistance's speed
    assert (Step(ERA + "gradientProfile"),) in chains  # and its gradient (rinf-atlas#164)
    assert (Step(ERA + "hasAdditionalBrakingInformation"),) in chains
    assert (Step(ERA + "notApplicable"),) in chains  # rr:impliedValue of the tail light rule
    tunnel = Step(ERA + "isPartOf", inverse=True)
    assert (tunnel, Step("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")) in chains  # rr:linked
    assert (tunnel, Step(ERA + "notApplicable")) in chains
    paths = rule_data.vehicle_paths(ttl)
    assert paths["wheelSetGauge"] == VehiclePath((ERA + "wheelSetGauge",))
    assert paths["energySupplySystem"] == VehiclePath(
        (ERA + "energySupplySystem",), none_values=frozenset({ERA + "concepts/contact-line-systems/40"})
    )


def test_list_and_field_vehicle_paths_with_factor():
    ttl = (
        HEAD
        + """
ex:pan a compat:Rule ; rr:key "pantographHead" ; compat:edgePath ex:head ;
    compat:vehiclePath ( ex:config ex:pantographHead ) .
ex:wire a compat:Rule ; rr:key "minWire" ; compat:edgePath ex:wire ;
    compat:vehiclePath ( ex:config ex:minWire ) .
ex:axle a compat:Rule ; rr:key "axleLoad" ; compat:edgePath ex:loadCapability ;
    compat:field [ compat:vehiclePath ex:axleLoadKg ; compat:factor 0.001 ; compat:edgePath ex:tonnes ] ;
    compat:selectBy [ compat:vehiclePath ( ex:speeds ex:speed ) ; compat:edgePath ex:speed ] .
ex:two a compat:Rule ; rr:key "twoFields" ; compat:edgePath ex:rec ;
    compat:field [ compat:vehiclePath ex:a ; compat:edgePath ex:a ] , [ compat:vehiclePath ex:b ; compat:edgePath ex:b ] .
"""
    )
    ex = "http://example.org/"
    assert rule_data.vehicle_paths(ttl) == {
        "pantographHead": VehiclePath((ex + "config", ex + "pantographHead")),
        "minWire": VehiclePath((ex + "config", ex + "minWire")),
        "axleLoad": VehiclePath((ex + "axleLoadKg",), 0.001),
    }


def test_a_sequence_gives_one_query_per_step():
    qs = rule_data.queries([(Step(ERA + "contactLineSystem"), Step(ERA + "energySupplySystem"))], (ERA + "Track",))
    track = f"VALUES ?kind {{ <{ERA}Track> }} ?x0 a ?kind ."
    canon = "BIND(IF(isLiteral(?x{n}) && DATATYPE(?x{n}) = <http://www.w3.org/2001/XMLSchema#boolean>, IF(?x{n}, true, false), ?x{n}) AS ?v)"
    assert qs == [
        f"CONSTRUCT {{ ?x0 <{ERA}contactLineSystem> ?v . }} WHERE {{ {track} ?x0 <{ERA}contactLineSystem> ?x1 . "
        + canon.format(n=1)
        + " }",
        f"CONSTRUCT {{ ?x1 <{ERA}energySupplySystem> ?v . }} WHERE {{ {track} "
        f"?x0 <{ERA}contactLineSystem> ?x1 . ?x1 <{ERA}energySupplySystem> ?x2 . " + canon.format(n=2) + " }",
    ]
    assert all(f"<{ERA}RunningTrack>" in q for q in rule_data.queries([(Step(ERA + "wheelSetGauge"),)]))


def test_the_copy_writes_booleans_in_their_canonical_form():
    """rinf-atlas#214: Austria writes "0"^^xsd:boolean and "1"; the copy writes false and true, so
    TripleTrail's sh:in compares them with the profile's values."""
    from rdflib import Graph, Literal, URIRef
    from rdflib.namespace import XSD

    data = Graph().parse(
        data=f"""<urn:t> a <{ERA}RunningTrack> ; <{ERA}hasHotAxleBoxDetector> "1"^^<{XSD}boolean> .
<urn:u> a <{ERA}RunningTrack> ; <{ERA}hasHotAxleBoxDetector> "0"^^<{XSD}boolean> .
<urn:w> a <{ERA}RunningTrack> ; <{ERA}hasHotAxleBoxDetector> 7 .""",
        format="turtle",
    )
    (q,) = rule_data.queries([(Step(ERA + "hasHotAxleBoxDetector"),)])
    got = {(s, o) for s, _, o in data.query(q).graph}
    p = {(URIRef("urn:t"), Literal(True)), (URIRef("urn:u"), Literal(False)), (URIRef("urn:w"), Literal(7))}
    assert {(s, str(o), o.datatype) for s, o in got} == {(s, str(o), o.datatype) for s, o in p}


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
    assert [c for c in rule_data.chains(ttl) if c[-1].predicate != rule_data.NOT_APPLICABLE] == [
        (Step(ex + "loadCapability"),),
        (Step(ex + "loadCapability"), Step(ex + "category")),
        (Step(ex + "loadCapability"), Step(ex + "speed")),
        (Step(ex + "maxHeight"),),
        (Step(ex + "over", inverse=True), Step(ex + "maxHeight")),
    ]
    inverse = rule_data.queries([(Step(ex + "over", inverse=True),)])[0]
    assert inverse.startswith(f"CONSTRUCT {{ ?x1 <{ex}over> ?x0 . }}")


def test_an_implied_value_path_is_copied_from_the_track():
    ttl = (
        HEAD
        + """
ex:r a compat:Rule ; compat:edgePath ( ex:a ex:b ) ; compat:vehiclePath ex:b ; compat:constraint sh:in ;
    rr:impliedValue [ rr:path ex:na ; rr:when ex:b ; rr:value false ] ."""
    )
    assert set(rule_data.chains(ttl)) == {
        (Step("http://example.org/a"), Step("http://example.org/b")),
        (Step("http://example.org/na"),),
        # RINF's own not applicable for ex:b, on the node that has it (rinf-atlas#212)
        (Step("http://example.org/a"), Step(rule_data.NOT_APPLICABLE)),
    }


def test_an_implied_value_is_written_at_the_edge_path_where_rinf_states_none():
    ttl = (
        HEAD
        + """
ex:r a compat:Rule ; compat:edgePath ( ex:cls ex:supply ) ; compat:vehiclePath ex:supply ;
    compat:constraint sh:hasValue ;
    rr:impliedValue [ rr:path ( ex:cls ex:type ) ; rr:when ex:none ; rr:value ex:none ] .
ex:s a compat:Rule ; compat:edgePath ex:required ; compat:vehiclePath ex:lights ; compat:constraint sh:in ;
    rr:impliedValue [ rr:path ex:na ; rr:when ex:required ; rr:value false ] .
ex:t a compat:Rule ; compat:edgePath ( ex:a ex:b ) ; compat:vehiclePath ex:b ; compat:constraint sh:in ;
    rr:impliedValue [ rr:path ( ex:other ex:c ) ; rr:when ex:x ; rr:value ex:y ] .
ex:u a compat:Rule ; compat:edgePath ( ex:etcs ex:level ) ; compat:vehiclePath ex:level ; compat:constraint sh:in ;
    rr:impliedValue [ rr:path ex:na ; rr:when ex:etcs ; rr:value ex:levelN ] ."""
    )
    qs = rule_data.implied_queries(ttl, ("http://example.org/Track",))
    assert len(qs) == 3  # ex:t's path leaves the edge path elsewhere: left to the evaluator
    etcs = next(q for q in qs if "levelN" in q)
    assert etcs.startswith(
        "CONSTRUCT { ?x0 <http://example.org/etcs> ?d1 . ?d1 <http://example.org/level> <http://example.org/levelN> . }"
    )
    assert "FILTER NOT EXISTS { ?x0 <http://example.org/etcs> ?stated }" in etcs
    assert 'MD5(CONCAT(STR(?x0), "|http://example.org/etcs"))' in etcs
    cls = next(q for q in qs if "supply" in q)
    assert cls.startswith("CONSTRUCT { ?x1 <http://example.org/supply> <http://example.org/none> . }")
    assert (
        "?x0 <http://example.org/cls> ?x1 ." in cls and "?x1 <http://example.org/type> <http://example.org/none>" in cls
    )
    assert "FILTER NOT EXISTS { ?x1 <http://example.org/supply> ?stated }" in cls
    na = next(q for q in qs if "required" in q)
    assert na.startswith(
        'CONSTRUCT { ?x0 <http://example.org/required> "false"^^<http://www.w3.org/2001/XMLSchema#boolean> . }'
    )
    assert "?x0 <http://example.org/na> <http://example.org/required>" in na


def test_the_shipped_rules_imply_not_electrified_and_red_lights_not_required():
    qs = rule_data.implied_queries(rule_data.read_rules())
    era = "http://data.europa.eu/949/"
    assert any(
        q.startswith(f"CONSTRUCT {{ ?x1 <{era}energySupplySystem> <{era}concepts/contact-line-systems/40> . }}")
        for q in qs
    )
    assert any(
        q.startswith(
            f'CONSTRUCT {{ ?x0 <{era}redLightsRequired> "false"^^<http://www.w3.org/2001/XMLSchema#boolean> . }}'
        )
        for q in qs
    )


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


def test_list_paths_share_one_node_per_prefix_and_factor_divides():
    ex = "http://example.org/"
    paths = {
        "pantographHead": VehiclePath((ex + "config", ex + "pantographHead")),
        "minWire": VehiclePath((ex + "config", ex + "minWire")),
        "axleLoad": VehiclePath((ex + "axleLoadKg",), 0.001),
    }
    p = profiles.profile({"pantographHead": [ex + "h1600"], "minWire": 5.5, "axleLoad": 20}, paths)
    node = p.iri + "-1"
    assert set(p.triples) == {
        f"<{p.iri}> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://w3id.org/rinf-routing/ns#TrainProfile> .",
        f"<{p.iri}> <{ex}config> <{node}> .",
        f"<{node}> <{ex}pantographHead> <{ex}h1600> .",
        f'<{node}> <{ex}minWire> "5.5"^^<http://www.w3.org/2001/XMLSchema#double> .',
        f'<{p.iri}> <{ex}axleLoadKg> "20000.0"^^<http://www.w3.org/2001/XMLSchema#double> .',
    }
    from rdflib import Graph

    assert len(Graph().parse(data=p.ntriples, format="nt")) == len(p.triples)
    # Plain predicates still work, and the name still follows the content only.
    assert profiles.profile({"minWire": 5.5}, paths).iri != profiles.profile({"minWire": 6.0}, paths).iri
    assert profiles.profile({"wheelSetGauge": [G1435]}, PATHS) == profiles.profile(
        {"wheelSetGauge": [G1435]}, {"wheelSetGauge": VehiclePath((ERA + "wheelSetGauge",))}
    )


def test_a_requires_rule_writes_true_as_both_values():
    ttl = (
        HEAD
        + """
ex:quiet a compat:Rule ; rr:key "quiet" ; compat:vehiclePath ex:quietVehicle ; compat:edgePath ex:requiresQuiet ;
    compat:constraint sh:in ; rr:requires true .
"""
    )
    paths = rule_data.vehicle_paths(ttl)
    assert paths["quiet"].requires
    ex = "http://example.org/"
    true = '"true"^^<http://www.w3.org/2001/XMLSchema#boolean>'
    false = '"false"^^<http://www.w3.org/2001/XMLSchema#boolean>'
    has = profiles.profile({"quiet": True}, paths)
    lacks = profiles.profile({"quiet": [False]}, paths)
    assert {t for t in has.triples if "quietVehicle" in t} == {
        f"<{has.iri}> <{ex}quietVehicle> {true} .",
        f"<{has.iri}> <{ex}quietVehicle> {false} .",
    }
    assert {t for t in lacks.triples if "quietVehicle" in t} == {f"<{lacks.iri}> <{ex}quietVehicle> {false} ."}


def test_an_input_writes_its_value_where_the_select_by_sub_rules_read_it():
    ttl = (
        HEAD
        + """
ex:maxSpeed a rr:Input ; rr:key "maxSpeed" ; compat:vehiclePath ( ex:speeds ex:speed ) .
ex:axle a compat:Rule ; rr:key "axleLoad" ; compat:edgePath ex:loadCapability ;
    compat:field [ compat:vehiclePath ex:axleLoad ; compat:edgePath ex:tonnes ] ;
    compat:selectBy [ rr:key "maxSpeed" ; compat:vehiclePath ( ex:speeds ex:speed ) ; compat:edgePath ex:speed ] .
"""
    )
    ex = "http://example.org/"
    paths = rule_data.vehicle_paths(ttl)
    assert paths == {
        "maxSpeed": VehiclePath((ex + "speeds", ex + "speed")),
        "axleLoad": VehiclePath((ex + "axleLoad",)),
    }
    nt = profiles.profile({"maxSpeed": 100, "axleLoad": 22.5}, paths).ntriples
    speed = next(line for line in nt.splitlines() if f"<{ex}speed>" in line)
    assert speed.endswith(' "100"^^<http://www.w3.org/2001/XMLSchema#integer> .')
    assert f"<{ex}speeds>" in nt


def test_option_rules_write_the_values_every_picked_choice_accepts():
    ttl = (
        HEAD
        + """
ex:brake a compat:Rule ; rr:key "brake" ; compat:vehiclePath ex:brakeUse ; compat:edgePath ex:braking ;
    compat:constraint sh:in ;
    rr:option [ rr:choice ex:NotFitted ; rr:anyTrack true ] ,
        [ rr:choice ex:EmergencyOnly ; rr:matches ex:yes, ex:emergency ; rr:maybe ex:conditions ] ,
        [ rr:choice ex:Service ; rr:matches ex:yes ; rr:maybe ex:conditions ] .
"""
    )
    ex = "http://example.org/"
    paths = rule_data.vehicle_paths(ttl)
    vp = paths["brake"]
    assert vp.option_values([ex + "EmergencyOnly"]) == [ex + "conditions", ex + "emergency", ex + "yes"]
    assert vp.option_values([ex + "EmergencyOnly", ex + "Service"]) == [ex + "conditions", ex + "yes"]
    assert vp.option_values([ex + "NotFitted", ex + "Service"]) == [ex + "conditions", ex + "yes"]
    assert vp.option_values([ex + "NotFitted"]) == []
    with pytest.raises(ValueError):
        vp.option_values([ex + "Unknown"])
    nt = profiles.profile({"brake": [ex + "Service"]}, paths).ntriples
    assert f"<{ex}brakeUse> <{ex}yes> ." in nt and f"<{ex}emergency>" not in nt
    assert f"<{ex}brakeUse>" not in profiles.profile({"brake": [ex + "NotFitted"]}, paths).ntriples


def test_a_none_value_leaves_the_rule_out_and_braking_distance_rules_are_not_written():
    ttl = (
        HEAD
        + """
ex:energy a compat:Rule ; rr:key "energy" ; compat:vehiclePath ex:supply ; compat:edgePath ex:supply ;
    compat:constraint sh:hasValue ; compat:noneValue ex:notElectrified .
ex:braking a compat:Rule ; rr:key "brakingDeceleration" ; compat:vehiclePath ex:decel ;
    compat:edgePath ex:maxDistance ; rr:brakingDistance [ rr:speedPath ex:speed ] .
"""
    )
    ex = "http://example.org/"
    paths = rule_data.vehicle_paths(ttl)
    assert "brakingDeceleration" not in paths
    assert paths["energy"].none_values == frozenset({ex + "notElectrified"})
    electric = profiles.profile({"energy": [ex + "AC25"]}, paths).ntriples
    assert f"<{ex}supply> <{ex}AC25> ." in electric
    for train in ([ex + "AC25", ex + "notElectrified"], [ex + "notElectrified"]):  # bi-mode, diesel
        assert f"<{ex}supply>" not in profiles.profile({"energy": train}, paths).ntriples


def test_the_without_value_also_writes_the_values_a_train_without_the_system_runs_on():
    """#110: "No ETCS installed" (level N) runs on levels N, 0 and NTC in TripleTrail too."""
    ttl = (
        HEAD
        + """
ex:etcs a compat:Rule ; rr:key "etcs" ; compat:vehiclePath ex:level ; compat:edgePath ex:level ;
    compat:constraint sh:hasValue ; rr:withoutValue ex:N ; rr:withoutMatches ex:N, ex:L0, ex:NTC .
"""
    )
    ex = "http://example.org/"
    paths = rule_data.vehicle_paths(ttl)
    nt = profiles.profile({"etcs": [ex + "N"]}, paths).ntriples
    assert all(f"<{ex}level> <{ex}{v}> ." in nt for v in ("N", "L0", "NTC"))
    l2 = profiles.profile({"etcs": [ex + "L2"]}, paths).ntriples
    assert f"<{ex}level> <{ex}L2> ." in l2 and f"<{ex}L0>" not in l2


def test_alternatives_write_to_their_group_also_with_the_without_value():
    """#110: ETCS or class B is one TripleTrail rule, "No ETCS installed" too (levels N, 0, NTC)."""
    ttl = (
        HEAD
        + """
ex:etcs a compat:Rule ; rr:key "etcs" ; compat:vehiclePath ex:level ; compat:edgePath ex:level ;
    compat:constraint sh:hasValue ; rr:anyOf "protection" ; rr:withoutValue ex:N ; rr:withoutMatches ex:N, ex:L0 .
ex:classB a compat:Rule ; rr:key "classB" ; compat:vehiclePath ex:b ; compat:edgePath ex:b ;
    compat:constraint sh:hasValue ; rr:anyOf "protection" .
"""
    )
    ex, rr = "http://example.org/", "http://w3id.org/rinf-routing/ns#"
    paths = rule_data.vehicle_paths(ttl)
    both = profiles.profile({"etcs": [ex + "L2"], "classB": [ex + "PZB"]}, paths).ntriples
    assert f"<{rr}protection> <{ex}L2> ." in both and f"<{rr}protection> <{ex}PZB> ." in both
    assert f"<{ex}level>" not in both and f"<{ex}b>" not in both
    without = profiles.profile({"etcs": [ex + "N"], "classB": [ex + "PZB"]}, paths).ntriples
    assert f"<{rr}protection> <{ex}L0> ." in without and f"<{rr}protection> <{ex}PZB> ." in without
    assert f"<{ex}level>" not in without and f"<{ex}b>" not in without


def test_a_rule_reads_its_own_field_and_an_input_field_reads_the_input():
    ttl = (
        HEAD
        + """
ex:spacing a rr:Input ; rr:key "pantographSpacing" ; compat:vehiclePath ex:spacing .
ex:raised a compat:Rule ; rr:key "raisedPantographs" ; compat:edgePath ex:rule ;
    compat:field [ compat:vehiclePath ( ex:config ex:raised ) ; compat:edgePath ex:max ] ,
        [ rr:key "pantographSpacing" ; compat:vehiclePath ex:spacing ; compat:edgePath ex:minSpacing ] .
"""
    )
    ex = "http://example.org/"
    assert rule_data.vehicle_paths(ttl) == {
        "pantographSpacing": VehiclePath((ex + "spacing",)),
        "raisedPantographs": VehiclePath((ex + "config", ex + "raised")),
    }


IMPLIED = (
    HEAD
    + """
ex:r a compat:Rule ; compat:edgePath ex:required ; compat:vehiclePath ex:lights ; compat:constraint sh:in ;
    rr:impliedValue [ rr:path ex:na ; rr:when ex:required ; rr:value false ] .
ex:s a compat:Rule ; compat:edgePath ex:gauge ; compat:vehiclePath ex:gauge ; compat:constraint sh:in ;
    rr:impliedValue [ rr:path ex:na ; rr:when ex:gauge ; rr:value ex:none ] ."""
)


def test_an_implied_value_path_is_copied_only_where_it_names_what_the_rules_look_for():
    # A track's era:notApplicable names dozens of parameters (6.5 M triples on PROD); the rules
    # look for two of them here (#136).
    only = rule_data.implied_only(IMPLIED)
    na = (Step("http://example.org/na"),)
    stated = {c: v for c, v in only.items() if c[-1].predicate == rule_data.NOT_APPLICABLE}
    assert {c: v for c, v in only.items() if c not in stated} == {
        na: frozenset({"<http://example.org/required>", "<http://example.org/gauge>"})
    }
    q = next(q for q in rule_data.queries(rule_data.chains(IMPLIED), only=only) if "/na>" in q)
    assert "VALUES ?x1 { <http://example.org/gauge> <http://example.org/required> }" in q
    plain = [
        q
        for q in rule_data.queries(rule_data.chains(IMPLIED), only=only)
        if "/gauge>" in q and "/na>" not in q and "notApplicable" not in q
    ]
    assert plain and all("VALUES ?x1" not in q for q in plain)


def test_a_path_that_a_rule_reads_in_full_is_not_restricted():
    ttl = (
        IMPLIED + "\nex:t a compat:Rule ; compat:edgePath ex:na ; compat:vehiclePath ex:na ; compat:constraint sh:in ."
    )
    assert na_free(rule_data.implied_only(ttl)) == {}


def na_free(only: dict) -> dict:
    """Without the chains to RINF's own era:notApplicable (rinf-atlas#212)."""
    return {c: v for c, v in only.items() if c[-1].predicate != rule_data.NOT_APPLICABLE}


def test_rinfs_own_not_applicable_is_copied_for_each_rules_property():
    """rinf-atlas#212 (architect): the copy keeps era:notApplicable statements that name the last
    property of a rule's path, on the node that would carry the value."""
    ttl = (
        HEAD
        + "\nex:r a compat:Rule ; compat:edgePath ( ex:line ex:current ) ; compat:vehiclePath ex:c ; compat:constraint sh:minInclusive ."
    )
    chain = (Step("http://example.org/line"), Step(rule_data.NOT_APPLICABLE))
    assert rule_data.implied_only(ttl) == {chain: frozenset({"<http://example.org/current>"})}


def test_the_shipped_rules_copy_only_the_not_applicable_values_they_look_for():
    only = rule_data.implied_only(rule_data.read_rules())
    assert only[(Step(ERA + "notApplicable"),)] >= {f"<{ERA}redLightsRequired>"}


class _Constructs:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    async def construct(self, dataset, query, timeout=None):
        self.asked.append(query)
        return next((a for k, a in self.answers.items() if k in query), "")


async def test_load_streams_each_query_to_the_sink_and_counts_distinct_triples():
    t1 = "<http://example.org/t1>"
    tt = _Constructs(
        {
            "ex.org": "",
            "/required> ?x1": f"{t1} <http://example.org/required> true .\n",
            "/gauge> ?x1": f"{t1} <http://example.org/gauge> <http://example.org/g> .\n",
            "/na> ?x1": f"{t1} <http://example.org/na> <http://example.org/gauge> .\n",
        }
    )
    sent: list[str] = []

    async def sink(nt: str) -> None:
        sent.append(nt)

    data = await rule_data.load(tt, "prod", IMPLIED, sink=sink)
    assert data.ntriples == "" and len(sent) == 3
    assert data.stats["triples"] == 3 and data.stats["queries"] == len(tt.asked) - len(
        rule_data.implied_queries(IMPLIED)
    )
    kept = await rule_data.load(_Constructs(tt.answers), "prod", IMPLIED)
    assert kept.ntriples.count("\n") == 3 and kept.stats == data.stats


def test_a_value_alias_writes_the_track_value_it_stands_for():
    """rr:valueAlias (#176): ERATV's axle counters run where RINF says wheel detector."""
    from rinf_routing.network.rule_data import read_rules, vehicle_paths

    vp = vehicle_paths(read_rules())["trainDetectionSystemType"]
    axle = "http://data.europa.eu/949/concepts/train-detection/eratv/axle-counters"
    wheel = "http://data.europa.eu/949/concepts/train-detection/20"
    assert vp.with_aliases([axle]) == [axle, wheel]
    assert vp.with_aliases([wheel]) == [wheel]


def test_unknown_values_are_left_out_of_the_copy():
    """rr:unknownValue (#174): a curve radius of 0 says nothing, so the build does not copy it and
    TripleTrail never excludes a siding for it."""
    from rinf_routing.network.rule_data import Step, queries, read_rules, unknown_values

    radius = (Step("http://data.europa.eu/949/minimumHorizontalRadius"),)
    skip = unknown_values(read_rules())
    assert set(skip[radius]) == {'"0"^^<http://www.w3.org/2001/XMLSchema#integer>'}
    (q,) = queries([radius], skip=skip)
    assert 'FILTER(?x1 NOT IN ("0"^^<http://www.w3.org/2001/XMLSchema#integer>))' in q
    assert all("NOT IN" not in q for q in queries([(Step("http://data.europa.eu/949/wheelSetGauge"),)], skip=skip))
