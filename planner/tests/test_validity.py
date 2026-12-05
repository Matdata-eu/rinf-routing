"""RINF validity periods and the edges they leave out (issue #91)."""

import asyncio

import pytest
from pydantic import ValidationError

from rinf_routing.models import JourneyRequest
from rinf_routing.network import build, materialise, queries, validity
from rinf_routing.network.tracks import TrackAssignment
from rinf_routing.network.validity import Period

ERA = "http://data.europa.eu/949/"


def test_periods_from_rows_read_dates_and_timestamps_and_leave_open_ends():
    rows = [
        {"s": "urn:de-2026", "v": "urn:v1", "start": "2026-01-01", "end": "2026-12-31"},
        {"s": "urn:de-2027", "v": "urn:v2", "start": "2027-01-01T00:00:00Z"},
        {"s": "urn:until", "v": "urn:v3", "end": "2030-06-30"},
        {"s": "urn:bad", "v": "urn:v4", "start": "soon"},
    ]
    p = validity.periods(rows)
    assert p["urn:de-2026"] == Period("2026-01-01", "2026-12-31")
    assert p["urn:de-2027"] == Period("2027-01-01", None)
    assert p["urn:until"] == Period(None, "2030-06-30")
    assert p["urn:bad"] == validity.ALWAYS


def test_both_ends_are_inclusive_and_versions_hand_over_without_overlap():
    old, new = Period("2026-01-01", "2026-12-31"), Period("2027-01-01")
    assert old.contains("2026-12-31") and not new.contains("2026-12-31")
    assert new.contains("2027-01-01") and not old.contains("2027-01-01")


def test_several_validities_of_one_entity_give_their_hull():
    rows = [
        {"s": "urn:x", "v": "urn:a", "start": "2020-01-01", "end": "2021-12-31"},
        {"s": "urn:x", "v": "urn:b", "start": "2023-01-01", "end": "2024-12-31"},
    ]
    assert validity.periods(rows)["urn:x"] == Period("2020-01-01", "2024-12-31")


def test_an_edge_names_every_entity_of_its_row():
    micro = {"id": "urn:r#ab", "source": "urn:a#bwd", "target": "urn:b#fwd", "element": "urn:b"}
    assert validity.row_entities(micro) == {"urn:r", "urn:a", "urn:b"}
    attach = {"id": "urn:op#dep#urn:e#fwd", "source": "urn:op#dep", "target": "urn:e#fwd"}
    assert validity.row_entities(attach) == {"urn:op", "urn:e"}
    reverse = {"id": "urn:op#reverse#urn:e", "source": "urn:e#fwd", "target": "urn:e#bwd", "element": "urn:e"}
    assert validity.row_entities(reverse) == {"urn:op", "urn:e"}
    sol = {"id": "urn:t", "source": "urn:a", "target": "urn:b", "c_track": "urn:t", "part": "urn:sol"}
    assert validity.row_entities(sol) == {"urn:t", "urn:a", "urn:b", "urn:sol"}


def test_next_change_is_the_first_start_or_day_after_an_end():
    ps = [Period("2026-01-01", "2026-12-31"), Period("2027-01-01"), Period("2015-01-01", "2050-01-01")]
    assert validity.next_change(ps, "2026-12-04") == "2027-01-01"
    assert validity.next_change(ps, "2027-01-01") == "2050-01-02"
    assert validity.next_change([validity.ALWAYS], "2026-12-04") is None
    assert validity.next_change([Period(None, "9999-12-31"), Period(None, "2027-02-30")], "2026-12-04") is None


def _row(track, source, target):
    return {
        "id": track,
        "source": source,
        "target": target,
        "cost": "1000",
        "reverse_cost": "1000",
        "c_level": "sol",
        "c_track": track,
        "part": None,
    }


def test_edges_keep_the_version_valid_on_the_day_and_carry_its_period():
    periods = {
        "urn:t2026": Period("2026-01-01", "2026-12-31"),
        "urn:op2026": Period("2026-01-01", "2026-12-31"),
        "urn:t2027": Period("2027-01-01"),
        "urn:op2027": Period("2027-01-01"),
    }
    rows = [_row("urn:t2026", "urn:x", "urn:op2026"), _row("urn:t2027", "urn:x", "urn:op2027")]
    none = TrackAssignment({}, {})
    edges = materialise.edges_from_rows(rows, none, {}, periods=periods, day="2026-12-04")
    assert [(e.id, e.valid_from, e.valid_until) for e in edges] == [("urn:t2026", "2026-01-01", "2026-12-31")]
    ttl = materialise.edge_turtle(edges[0])
    assert 'rr:validFrom "2026-01-01"^^xsd:date' in ttl and 'rr:validUntil "2026-12-31"^^xsd:date' in ttl
    later = materialise.edges_from_rows(rows, none, {}, periods=periods, day="2027-01-01")
    assert [(e.id, e.valid_from, e.valid_until) for e in later] == [("urn:t2027", "2027-01-01", None)]
    assert "rr:validUntil" not in materialise.edge_turtle(later[0])


def test_an_element_keeps_only_its_tracks_valid_on_the_day():
    row = {
        "id": "urn:r#ab",
        "source": "urn:a#fwd",
        "target": "urn:e#fwd",
        "cost": "5",
        "c_level": "micro",
        "element": "urn:e",
    }
    tracks = TrackAssignment({"urn:e": {"urn:t2026", "urn:t2027"}}, {})
    periods = {"urn:t2026": Period(None, "2026-12-31"), "urn:t2027": Period("2027-01-01")}
    edges = materialise.edges_from_rows([row], tracks, {}, periods=periods, day="2026-12-04")
    assert [(e.track, e.valid_until) for e in edges] == [("urn:t2026", "2026-12-31")]


@pytest.mark.parametrize("bad", ['2026-12-04"^^<x> } } DROP ALL #', "2026-02-30", "04/12/2026", "", "2026-12-4"])
def test_a_date_that_is_not_iso_is_refused_before_any_query(bad):
    with pytest.raises(validity.InvalidDate):
        validity.iso_day(bad)

    class NoQueries:
        async def select(self, *a, **k):
            raise AssertionError("queried with a bad date")

    with pytest.raises(validity.InvalidDate):
        asyncio.run(build.network_for(NoQueries(), "prod", bad))
    with pytest.raises(ValueError):
        queries.dated_edge_query(bad if bad != "2026-02-30" else "x")


def test_the_journey_request_refuses_a_date_with_a_quote():
    base = {
        "origin": {"iri": "urn:a"},
        "destination": {"iri": "urn:b"},
        "trains": [{"id": "t", "label": "t", "vehicles": [], "groups": []}],
    }
    assert JourneyRequest(**base, date="2026-12-04").date == "2026-12-04"
    for bad in ('2026-12-04" } #', "2026-02-30"):
        with pytest.raises(ValidationError):
            JourneyRequest(**base, date=bad)


def test_change_dates_count_what_starts_and_what_ends_from_the_day_after():
    ps = [Period("2026-01-01", "2026-12-31"), Period("2027-01-01"), Period("2027-01-01", "2027-06-30"), Period()]
    assert validity.change_dates(ps, "2026-12-05") == [("2027-01-01", 2, 1), ("2027-07-01", 0, 1)]
    assert validity.change_dates(ps, "2025-01-01", "2026-12-31") == [("2026-01-01", 1, 0)]
    assert validity.change_dates([validity.ALWAYS, Period(None, "9999-12-31")], "0001-01-01") == []
