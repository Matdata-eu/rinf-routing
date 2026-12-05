#!/usr/bin/env python3
"""Generate Fixtureland: a small synthetic RINF network with a known answer per outcome level.

    python3 tests/fixtures/fixtureland/build.py      # rewrites network.ttl and vehicles.ttl

The generated files are committed; CI checks that they match this script
(`python3 build.py --check`). Change the network here, never by hand in the .ttl.

The network is described in README.md next to this file, with the expected answer of
every journey in tests/acceptance/scenarios/fixture/.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ERA = "http://data.europa.eu/949/"
BASE = "http://example.org/fixtureland/"
GRAPH = BASE + "graph"  # load network.ttl into this named graph

# ERA concept IRIs used by the fixture. Labels are repeated in the file so that the
# explanations can be checked without ERA's concept schemes loaded.
GAUGE = {
    1435: (ERA + "concepts/nominal-track-gauges/30", "1435 mm"),
    # TODO(qa): confirm the code of 1520 mm in ERA's nominal-track-gauges scheme.
    1520: (ERA + "concepts/nominal-track-gauges/40", "1520 mm"),
}
GAUGING = {
    "GA": ERA + "concepts/gaugings/10",
    "GB": ERA + "concepts/gaugings/20",
    "GC": ERA + "concepts/gaugings/30",
}
DC3 = (ERA + "concepts/energy-supply-systems/DC30", "DC 3 kV")  # ERA code DC30 (#125)
AC25 = (ERA + "concepts/energy-supply-systems/AC10", "AC 25 kV-50 Hz")  # ERA calls it AC10 (#125)
# The energy rule's compat:noneValue: a diesel vehicle declares it as its only value, which
# makes the energy rule not_applicable instead of not_checked (ADR 0004).
NOT_ELECTRIFIED = (ERA + "concepts/contact-line-systems/40", "Not electrified")

# Every other rule of rules/rules.ttl gets a passing value on both sides, so that a plain track
# and a complete train reach level A (values from the pass cases in rules/tests/). A rule that
# should fail or be unknown is set in SOLS below, never here.
LCLC = ERA + "concepts/load-capability-line-categories/"
ETCS_L1 = ERA + "concepts/etcs-levels/20"
TBL1 = ERA + "concepts/protection-legacy-systems/rinf/TBL1"
PANTO_1600 = ERA + "concepts/pantograph-heads/rinf/1600"
TD = ERA + "concepts/train-detection/"
TEMP = ERA + "concepts/temperature-ranges/"
ESC_20 = ERA + "concepts/etcs-system-compatibilities/20"
VOICE_20 = ERA + "concepts/radio-system-compatibilities-voice/20"
DATA_20 = ERA + "concepts/radio-system-compatibilities-data/20"
RADIO_30 = ERA + "concepts/legacy-radio-systems/30"
STRIP_CARBON = ERA + "concepts/contact-strip-materials/20"
RR = "http://w3id.org/rinf-routing/ns#"
TRACK_FULL = {  # on every track: (property, value) pairs
    "minimumWheelDiameter": 330,
    "maximumTrainDeceleration": 1.2,
    "protectionLegacySystem": f"<{TBL1}>",
    "tsiPantographHead": f"<{PANTO_1600}>",
    "redLightsRequired": False,
    "isQuietRoute": False,
    "eddyCurrentBraking": f"<{ERA}concepts/eddy-current-braking/10>",
    "magneticBraking": f"<{ERA}concepts/magnetic-braking/10>",
    "safeConsistLengthInformationNecessary": f"<{ERA}concepts/safe-consist-length/00>",
    "maximumPermittedSpeed": 100,  # km/h; at 0.8 m/s² a train needs 482 m to stop
    "maximumBrakingDistance": 1200,
    "hasSevereWeatherConditions": False,  # snowIceHail (rinf-atlas#213)
    "hasHotAxleBoxDetector": False,  # hotAxleBox (rinf-atlas#214)
    "permittedContactForce": '"N/A"',  # contactForce: a placeholder, nothing to check (rinf-atlas#212)
    "minimumHorizontalRadius": 300,
    "temperatureRange": f"<{TEMP}20>",
    "voiceRadioCompatible": f"<{VOICE_20}>",
    "dataRadioCompatible": f"<{DATA_20}>",
    "legacyRadioSystem": f"<{RADIO_30}>",
    "automaticDroppingDeviceRequired": True,
    "contactStripMaterial": f"<{STRIP_CARBON}>",
}
OVERHEAD = ERA + "concepts/contact-line-systems/10"  # overhead contact line
CONTACT_LINE_FULL = {  # on every contact line with an energy supply
    "contactLineSystemType": f"<{OVERHEAD}>",
    "maxTrainCurrent": 1000,
    "maxCurrentStandstillPantograph": 300,  # standstillCurrent (rinf-atlas#212)
    "maximumContactWireHeight": 6.2,
    "minimumContactWireHeight": 5.0,
    "currentLimitationRequired": False,
    "conditionalRegenerativeBrake": f"<{ERA}concepts/regenerative-braking/10>",
}
ALL_VEHICLES_FULL = {  # rr:scope AllVehicles, TailVehicle and WholeTrain: every vehicle has them
    "minWheelDiameter": 840,
    "trainDetectionSystemType": [TD + "track-circuit", TD + "wheeldetector", TD + "loop"],
    "lineCategory": [LCLC + "40"],
    "axleLoad": 20,
    "redTailLights": True,
    "quiet": True,
    "eddyCurrentBrake": [RR + "BrakeNotFitted"],
    "magneticBrake": [RR + "BrakeNotFitted"],
    "massPerMetre": 5.0,
    "fireCategory": ["http://data.europa.eu/949/concepts/rolling-stock-fire/eratv/20"],
    "minimumHorizontalRadius": 150,
    "temperatureRange": [TEMP + "40"],  # TRX covers T2 on the tracks
    "snowIceHail": [ERA + "concepts/ice-conditions/Nominal"],  # fine where conditions are not severe
    "hotAxleBox": [ERA + "concepts/axle-monitoring/eratv/Trackside"],
}
CAB_FULL = {  # rr:scope LeadingCab: the locomotives
    "etcsLevel": [ETCS_L1],
    "protectionLegacySystem": [TBL1],
    "trainIntegrity": True,
    "safeConsistLength": [f"{ERA}concepts/safe-consist-length/04"],
    "etcsSystemCompatibility": [ESC_20],
    "voiceRadioCompatible": [VOICE_20],
    "dataRadioCompatible": [DATA_20],
    "legacyRadioSystem": [RADIO_30],
}
PANTOGRAPH_FULL = {  # rr:scope RaisedPantographs: the electric locomotive
    "pantographHead": [PANTO_1600],
    "maxTrainCurrent": 800,
    "maximumContactWireHeight": 6.5,
    "minimumContactWireHeight": 4.8,
    "currentLimitation": True,
    "regenerativeBrake": [RR + "BrakeService"],
    "raisedPantographs": 1,
    "pantographSpacing": 40,
    "automaticDroppingDevice": True,
    "contactStripMaterial": [STRIP_CARBON],
    "contactLineSystemType": [OVERHEAD],
    "standstillCurrent": 200,  # rinf-atlas#212
    "contactForce": 90,
}

# Operational points: key -> (name, lon, lat, uopid). Placed in the North Sea so that
# nothing on a real basemap is mistaken for them.
OPS = {
    "A": ("Alpha", 3.00, 56.00),
    "B": ("Bravo", 3.15, 56.00),
    "C": ("Charlie", 3.30, 56.08),
    "D": ("Delta", 3.30, 56.03),
    "E": ("Echo", 3.30, 55.97),
    "F": ("Foxtrot", 3.30, 55.92),
    "G": ("Golf", 3.15, 55.85),
    "H": ("Hotel", 3.15, 56.15),
    "I": ("India", 3.00, 56.15),      # no contact line data at all
    "X": ("Xray", 3.60, 56.00),       # no section of line valid today touches it
    "U1": ("Uniform", 2.00, 55.50),   # 1520 mm origin of the grain train
    "U2": ("Victor", 2.40, 55.50),    # transloading facility, 1520 meets 1435
    "U3": ("Whiskey", 2.90, 55.50),   # 1435 mm port
    "U4": ("Yankee", 2.20, 55.40),    # 1520 meets 1435 too, but no facility
    "J": ("Juliett", 2.00, 57.00),    # staged journeys (#217): 25 kV AC origin
    "K": ("Kilo", 2.30, 57.00),       # border yard, 25 kV AC meets 3 kV DC, traction change
    "L": ("Lima", 2.60, 57.00),       # 3 kV DC destination
    "N": ("November", 2.00, 57.30),   # 1520 mm origin
    "O": ("Oscar", 2.30, 57.30),      # 1520 meets 1435, no facility at all
    "P": ("Papa", 2.60, 57.30),       # 1435 mm destination
    "Q": ("Quebec", 2.00, 57.60),     # versioned track (#298): its 2099 version is shorter
    "R": ("Romeo", 2.30, 57.60),
    # A versioned operational point (#403): RINF republishes Germany's points for 2027 under new
    # IRIs that share era:canonicalURI, so a place found today is not on the 2099 network.
    "T": ("Tango", 2.60, 57.60),
    "T2099": ("Tango", 2.60, 57.60),
}
# Versions of one operational point: key -> (shared key, valid from, valid until).
OP_VERSIONS = {"T": ("T", None, "2098-12-31"), "T2099": ("T", "2099-01-01", None)}

GOOD = {
    "gauge": [1435],
    "energy": AC25,
    "gauging": ["GA", "GB", "GC"],
    "maxLength": 750,
}
DIESEL_1520 = {"gauge": [1520], "energy": NOT_ELECTRIFIED, "gauging": ["GA", "GB", "GC"], "maxLength": 1050}
DIESEL_1435 = {"gauge": [1435], "energy": NOT_ELECTRIFIED, "gauging": ["GA", "GB", "GC"], "maxLength": 750}

# Sections of line: (start, end, km, track parameters, what the section is for)
SOLS = [
    ("A", "B", 10, GOOD, "level A: every rule passes"),
    ("B", "C", 10, {**GOOD, "gauging": None, "notYetAvailable": ["gaugingProfile"]},
     "level B: the gauging profile is not yet available"),
    ("B", "D", 10, {**GOOD, "maxLength": 400}, "level C: maximum train length 400 m"),
    ("B", "E", 10, {**GOOD, "gauging": ["GA"]}, "level D: only GA, a derogable technical rule"),
    ("B", "F", 10, {**GOOD, "gauge": [1520]}, "level E: 1520 mm, the short way to Foxtrot"),
    ("A", "G", 20, GOOD, "level A: the long way to Foxtrot, first half"),
    ("G", "F", 20, GOOD, "level A: the long way to Foxtrot, second half"),
    ("B", "H", 10, {**GOOD, "energy": NOT_ELECTRIFIED}, "not electrified: E for electric, A for diesel"),
    ("A", "I", 10, {**GOOD, "energy": None}, "no contact line data: unknown, B for electric"),
    ("U1", "U2", 30, DIESEL_1520, "grain leg 1: 1520 mm to the transloading point"),
    ("U2", "U3", 50, DIESEL_1435, "grain leg 2: 1435 mm to the port"),
    ("U1", "U4", 10, DIESEL_1520, "the shorter 1520 mm way, to a place without facility"),
    ("U4", "U3", 10, DIESEL_1435, "the shorter 1435 mm way from that place"),
    ("C", "X", 10, {**GOOD, "validFrom": "2099-01-01"},
     "planned: valid only from 2099-01-01, so Xray is not connected today (issue #91)"),
    ("J", "K", 20, GOOD, "staged: 25 kV AC up to the border yard"),
    ("K", "L", 20, {**GOOD, "energy": DC3}, "staged: 3 kV DC beyond it, so a traction change at Kilo"),
    ("N", "O", 20, DIESEL_1520, "staged: 1520 mm up to Oscar"),
    ("O", "P", 20, DIESEL_1435, "staged: 1435 mm beyond, but Oscar has no facility"),
    # Two versions of one section and track, as RINF republishes them (Germany 2026/2027):
    # separate IRIs sharing era:canonicalURI. From 2099 the track allows 400 m, not 750 m (#298).
    ("Q", "R", 10, {**GOOD, "validUntil": "2098-12-31", "canonical": True},
     "versioned: today's version, 750 m, valid until 2098-12-31"),
    ("Q", "R", 10, {**GOOD, "maxLength": 400, "validFrom": "2099-01-01", "canonical": True,
                    "version": "2099"},
     "versioned: the 2099 version of the same track, 400 m"),
    ("R", "T", 10, {**GOOD, "validUntil": "2098-12-31"}, "versioned point: to today's Tango"),
    ("R", "T2099", 10, {**GOOD, "validFrom": "2099-01-01"}, "versioned point: to the 2099 Tango (#403)"),
]

# Facilities where a journey may hand over (plan: rr:Facility, linked by primary location code).
# TODO(qa): align the facility terms with ontology/rr.ttl once facilities are modelled.
FACILITIES = {
    "U2": ("Victor grain terminal", ["Transloading"]),
    "K": ("Kilo border yard", ["TractionChange"]),
}

# Vehicle types: key -> values. Missing keys mean the vehicle has no value (not checked).
VEHICLES = {
    "loco-e25": {"label": "Electric locomotive 25 kV", "gauge": [1435], "energy": AC25,
                 "gauging": ["GC"], "length": 20},
    "loco-e3dc": {"label": "Electric locomotive 3 kV DC", "gauge": [1435], "energy": DC3,
                  "gauging": ["GC"], "length": 20},
    "loco-diesel-1435": {"label": "Diesel locomotive 1435", "gauge": [1435], "gauging": ["GC"],
                         "energy": NOT_ELECTRIFIED,
                         "length": 20},
    "wagon-1435": {"label": "Flat wagon 1435", "gauge": [1435], "gauging": ["GC"], "length": 20},
    "wagon-1435-incomplete": {"label": "Flat wagon 1435, gauging unknown", "gauge": [1435],
                              "length": 20, "incomplete": True},
    "loco-m62-1520": {"label": "Diesel locomotive M62 (1520)", "gauge": [1520], "gauging": ["GA"],
                      "energy": NOT_ELECTRIFIED,
                      "length": 17.6},
    "hopper-1520": {"label": "Grain hopper 1520", "gauge": [1520], "gauging": ["GA"], "length": 14},
    # A vehicle lists every profile it fits in: a GA wagon also fits GB and GC, so the grain
    # train's common profile with its GC locomotive is GC.
    "hopper-1435": {"label": "Grain hopper 1435", "gauge": [1435], "gauging": ["GA", "GB", "GC"],
                    "length": 14},
}


def lit(v) -> str:
    if isinstance(v, bool):
        return f'"{str(v).lower()}"^^xsd:boolean'
    if isinstance(v, (int, float)):
        return f'"{float(v)}"^^xsd:double'
    return '"' + str(v).replace('"', '\\"') + '"'


def network() -> str:
    out = [HEADER, f"# Load into the named graph <{GRAPH}>.\n"]
    for iri, label in GAUGE.values():
        out.append(f"<{iri}> skos:prefLabel {lit(label)}@en .")
    for label, iri in GAUGING.items():
        out.append(f"<{iri}> skos:prefLabel {lit(label)}@en .")
    out.append(f"<{AC25[0]}> skos:prefLabel {lit(AC25[1])}@en .")
    out.append(f"<{DC3[0]}> skos:prefLabel {lit(DC3[1])}@en .")
    out.append(f"<{NOT_ELECTRIFIED[0]}> skos:prefLabel {lit(NOT_ELECTRIFIED[1])}@en .\n")
    for key, (name, lon, lat) in OPS.items():
        shared, start, end = OP_VERSIONS.get(key, (key, None, None))
        versioned = key in OP_VERSIONS
        out.append(
            f"fx:op-{key} a era:OperationalPoint ; rdfs:label {lit(name)}@en ; "
            f"era:opName {lit(name)}@en ;\n    era:uopid {lit('FX' + shared)} ; "
            f"era:inCountry country:XXX ;\n    geo:hasGeometry [ geo:asWKT "
            f'"POINT({lon} {lat})"^^geo:wktLiteral ]'
            + (f" ;\n    era:canonicalURI fx:canonical-op-{shared} ; era:validity fx:validity-op-{key}" if versioned else "")
            + " ."
        )
        if versioned:
            ends = [f"time:{k} [ a time:Instant ; time:inXSDDate {lit(d)}^^xsd:date ]"
                    for k, d in (("hasBeginning", start), ("hasEnd", end)) if d]
            out.append(f"fx:validity-op-{key} a era:TemporalFeature ; " + " ; ".join(ends) + " .")
    out.append("")
    for start, end, km, p, why in SOLS:
        tag = f"{start}-{end}" + (f"-{p['version']}" if p.get("version") else "")
        sol, trk = f"fx:sol-{tag}", f"fx:track-{tag}"
        dated = p.get("validFrom") or p.get("validUntil")
        s_name, e_name = OPS[start][0], OPS[end][0]
        out.append(f"# {s_name} - {e_name}: {why}")
        out.append(
            f"{sol} a era:SectionOfLine ; rdfs:label {lit(f'{s_name} <-> {e_name}')}@en ;\n"
            f"    era:opStart fx:op-{start} ; era:opEnd fx:op-{end} ;\n"
            f"    era:lengthOfSectionOfLine {lit(km)} ; era:inCountry country:XXX ;\n"
            f"    era:infrastructureManager fx:im ; era:hasPart {trk}"
            + (f" ;\n    era:canonicalURI fx:canonical-sol-{start}-{end}" if p.get("canonical") else "")
            + (f" ;\n    era:validity fx:validity-{tag} ." if dated else " .")
        )
        t = [f"{trk} a era:RunningTrack ; rdfs:label {lit(f'{start}-{end} track 1')}@en",
             f"era:isPartOf {sol}"]
        for g in p["gauge"]:
            t.append(f"era:wheelSetGauge <{GAUGE[g][0]}>")
        for g in p.get("gauging") or []:
            t.append(f"era:gaugingProfile <{GAUGING[g]}>")
        if p.get("energy"):
            t.append(f"era:contactLineSystem fx:cls-{tag}")
        if p.get("maxLength") is not None:
            t.append(f"era:maxPermittedTrainLength {lit(p['maxLength'])}")
        for prop in p.get("notYetAvailable", []):
            t.append(f"era:notYetAvailable era:{prop}")
        if dated:
            t.append(f"era:validity fx:validity-{tag}")
        if p.get("canonical"):
            t.append(f"era:canonicalURI fx:canonical-track-{start}-{end}")
        for prop, val in TRACK_FULL.items():
            t.append(f"era:{prop} {val if isinstance(val, str) else lit(val)}")
        t.append(f"era:trackLoadCapability fx:lc-{tag}")
        t.append(f"era:etcs fx:etcs-{tag}")
        t.append(f"era:trainDetectionSystem fx:tds-{tag}")
        t.append(f"era:trackRaisedPantographsDistanceAndSpeed fx:rp-{tag}")
        out.append(" ;\n    ".join(t) + " .")
        out.append(f"fx:lc-{tag} era:loadCapabilityLineCategory <{LCLC}90> ; "
                   f"era:loadCapabilitySpeed {lit(100)} .")
        out.append(f"fx:etcs-{tag} era:etcsLevelType <{ETCS_L1}> ; "
                   f"era:trainIntegrityOnBoardRequired {lit(False)} ; "
                   f"era:etcsSystemCompatibility <{ESC_20}> .")
        out.append(f"fx:tds-{tag} era:trainDetectionSystemType <{TD}track-circuit> .")
        out.append(f"fx:rp-{tag} era:raisedPantographsSpeed {lit(160)} ; "
                   f"era:raisedPantographsNumber {lit(2)} ; era:raisedPantographsDistance {lit(35)} .")
        if dated:
            ends = [f"time:{k} [ a time:Instant ; time:inXSDDate {lit(p[v])}^^xsd:date ]"
                    for k, v in (("hasBeginning", "validFrom"), ("hasEnd", "validUntil")) if p.get(v)]
            out.append(f"fx:validity-{tag} a era:TemporalFeature ; " + " ; ".join(ends) + " .")
        if p.get("energy") == NOT_ELECTRIFIED:
            # As RINF publishes it (rinf-plus, 2026-12-04: 24,870 such nodes): a contact line
            # node typed "not electrified", with no energy supply system.
            out.append(f"fx:cls-{tag} a era:ContactLineSystem ; "
                       f"era:contactLineSystemType <{NOT_ELECTRIFIED[0]}> .")
        elif p.get("energy"):
            extra = "".join(
                f" ;\n    era:{k} {v if isinstance(v, str) else lit(v)}" for k, v in CONTACT_LINE_FULL.items()
            )
            out.append(f"fx:cls-{tag} a era:ContactLineSystem ; "
                       f"era:energySupplySystem <{p['energy'][0]}>{extra} .")
        out.append("")
    out.append('fx:im rdfs:label "Fixtureland Infrastructure"@en .')
    return "\n".join(out) + "\n"


def vehicles_json() -> str:
    """The vehicles as the planner's Vehicle model: values keyed by the rules' rr:key."""
    out = {}
    for key, v in VEHICLES.items():
        values: dict = {}
        if v.get("gauge"):
            values["wheelSetGauge"] = [GAUGE[g][0] for g in v["gauge"]]
        if v.get("gauging"):
            values["gaugingProfile"] = [GAUGING[g] for g in v["gauging"]]
        if v.get("energy"):
            values["energySupplySystem"] = [v["energy"][0]]
        if "length" in v:
            values["trainLength"] = v["length"]  # summed over the train (rr:combineBy)
        if not v.get("incomplete"):
            values.update(ALL_VEHICLES_FULL)
        if key.startswith("loco-"):
            values.update(CAB_FULL)
        if v.get("energy") in (AC25, DC3):  # electric: raises a pantograph
            values.update(PANTOGRAPH_FULL)
        out[key] = {"id": key, "label": v["label"], "values": values}
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def facilities() -> str:
    out = [HEADER, "@prefix rr: <http://w3id.org/rinf-routing/ns#> .\n"]
    for op, (name, kinds) in FACILITIES.items():
        k = " , ".join(f"rr:{x}" for x in kinds)
        out.append(f"fx:facility-{op} a rr:Facility ; rdfs:label {lit(name)}@en ;\n"
                   f"    rr:atOperationalPoint fx:op-{op} ; rr:uopid {lit('FX' + op)} ; rr:kind {k} .\n")
    return "\n".join(out)


def vehicles() -> str:
    out = [HEADER]
    for key, v in VEHICLES.items():
        t = [f"fx:vt-{key} a era:VehicleType ; rdfs:label {lit(v['label'])}@en"]
        for g in v.get("gauge", []):
            t.append(f"era:wheelSetGauge <{GAUGE[g][0]}>")
        for g in v.get("gauging", []):
            t.append(f"era:gaugingProfile <{GAUGING[g]}>")
        if v.get("energy"):
            t.append(f"era:energySupplySystem <{v['energy'][0]}>")
        if "length" in v:
            t.append(f"era:lengthOfVehicle {lit(v['length'])}")
        out.append(" ;\n    ".join(t) + " .\n")
    return "\n".join(out)


HEADER = """# GENERATED by tests/fixtures/fixtureland/build.py. Do not edit by hand.
@prefix era: <http://data.europa.eu/949/> .
@prefix fx: <http://example.org/fixtureland/> .
@prefix geo: <http://www.opengis.net/ont/geosparql#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix time: <http://www.w3.org/2006/time#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix country: <http://publications.europa.eu/resource/authority/country/> .
"""


def main() -> int:
    files = {HERE / "network.ttl": network(), HERE / "vehicles.ttl": vehicles(),
             HERE / "vehicles.json": vehicles_json(),
             HERE / "facilities.ttl": facilities()}
    if "--check" in sys.argv:
        stale = [p.name for p, text in files.items() if not p.exists() or p.read_text() != text]
        if stale:
            print("out of date, run build.py:", ", ".join(stale))
            return 1
        print("Fixtureland files are up to date.")
        return 0
    for p, text in files.items():
        p.write_text(text)
        print("wrote", p.relative_to(HERE.parents[2]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
