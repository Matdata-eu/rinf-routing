"""Place search and snapping (issue #18) against a mocked TripleTrail: one test per path."""

import httpx
import pytest
from fastapi.testclient import TestClient

from rinf_routing.config import Settings
from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.models import NetworkLevel, PlaceRef
from rinf_routing.network import places
from rinf_routing.tripletrail import TripleTrail

EX = "http://example.org/mini/"
OPS = {  # op -> (label, uopid, wkt, net reference)
    "A": ("Alpha Nord", "NO00001", "POINT (10.000 59.000)", "point"),
    "S": ("Sierra Junction", "NO00002", "POINT (10.025 59.002)", "area"),
    "C": ("Charlie Sud", "SE00001", "POINT (10.200 59.000)", None),
    "Q": ("Quebec", "SE00009", "POINT (10.300 59.000)", None),  # not on the network
}
# Network vertices in net-test: A and S on micro topology, C on sections of line.
VERTICES = {
    f"{EX}A#dep": [f"{EX}E1#fwd", f"{EX}E1#bwd"],
    f"{EX}A#arr": [],
    f"{EX}S#dep": [f"{EX}E3#fwd", f"{EX}E3#bwd", f"{EX}E4#fwd", f"{EX}E4#bwd"],
    f"{EX}S#arr": [],
    f"{EX}C": [f"{EX}B2"],
}


def b(**kw):
    return {k: {"value": v} for k, v in kw.items() if v is not None}


def handler(request: httpx.Request) -> httpx.Response:
    q = dict(httpx.QueryParams(request.content.decode()))["query"]
    ds = request.url.path.split("/")[1]
    rows = []
    if ds == "net-test":
        for v, nexts in VERTICES.items():
            if f'"{v}"' in q:
                rows += [b(v=v, next=n) for n in nexts] or [b(v=v)]
    elif "tt:search" in q:
        rows = [b(op=EX + k, label=v[0], uopid=v[1], wkt=v[2], best="1") for k, v in OPS.items()]
    elif "geof:distance" in q:  # nearest first: Q (not on the network), then C
        rows = [b(op=EX + k, w=OPS[k][2], d=str(i)) for i, k in enumerate(["Q", "C", "A"])]
    elif "era:hasTopoCoordinate ?x" in q:
        op = q.split("{ <", 1)[1].split(">", 1)[0]
        rows = [b(x="_:t")] if OPS[op[len(EX) :]][3] == "point" else []
    elif "VALUES ?op" in q:
        op = q.split("VALUES ?op { <", 1)[1].split(">", 1)[0]
        k = op[len(EX) :]
        rows = [b(op=op, label=OPS[k][0], uopid=OPS[k][1], wkt=OPS[k][2], country=None)]
    return httpx.Response(200, json={"results": {"bindings": rows}})


@pytest.fixture
def tt():
    return TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_query_words_search_the_last_one_as_a_prefix():
    assert places._words("Sierra jun") == "Sierra jun*"
    assert places._words('"; DROP') == "DROP*"
    assert places._words("  ") == ""


async def test_search_also_searches_the_whole_words():
    """#268: "Oslo S" with "S*" as a prefix ranks hundreds of S words above Oslo S."""
    seen = []

    def h(request):
        seen.append(dict(httpx.QueryParams(request.content.decode()))["query"])
        return httpx.Response(200, json={"results": {"bindings": []}})

    t = TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(h)))
    await places.search(t, "test", "Oslo S")
    assert 'tt:search ("Oslo S" ' in seen[0] and 'tt:search ("Oslo S*" ' in seen[0]


async def test_search_puts_an_exact_code_first(tt):
    hits = await places.search(tt, "test", "se00001")
    assert hits[0].uopid == "SE00001" and hits[0].lon == 10.2
    hits = await places.search(tt, "test", "sierra")
    assert hits[0].label == "Sierra Junction"


async def test_snap_through_the_net_point_reference(tt):
    s = await places.snap_point(tt, "test", EX + "A")
    assert s.network_level == NetworkLevel.MICRO and s.method == "point"
    assert s.depart == [EX + "A#dep"] and s.arrive == [EX + "A#arr"]
    assert s.entries == [EX + "E1#bwd", EX + "E1#fwd"]  # both directions


async def test_snap_through_the_net_area_reference(tt):
    s = await places.snap_point(tt, "test", EX + "S")
    assert s.method == "area" and len(s.entries) == 4


async def test_snap_to_sections_of_line_without_micro_topology(tt):
    s = await places.snap_point(tt, "test", EX + "C")
    assert s.network_level == NetworkLevel.SECTION_OF_LINE and s.depart == s.arrive == [EX + "C"]


async def test_a_point_off_the_network_is_not_snappable(tt):
    with pytest.raises(places.NotSnappable):
        await places.snap_point(tt, "test", EX + "Q")


async def test_a_map_click_takes_the_nearest_point_on_the_network(tt):
    s = await NetworkSnapper(tt).snap("test", PlaceRef(lon=10.29, lat=59.0))
    assert s.place_iri == EX + "C" and s.label == "Charlie Sud"  # Q is nearer but off the network
    assert s.depart == s.arrive == s.vertices == [EX + "C"]


def test_places_endpoints_validate_and_answer(tt, monkeypatch):
    from dataclasses import replace

    from rinf_routing.main import app

    monkeypatch.setenv("RR_NETWORK_WATCH_S", "0")
    with TestClient(app) as c:
        app.state.tt = tt
        assert c.get("/api/places", params={"q": ""}).status_code == 422
        assert c.get("/api/places", params={"q": "x", "env": "nope"}).status_code == 422
        app.state.settings = replace(app.state.settings, environments=("test",))
        r = c.get("/api/places", params={"q": "SE00001", "env": "test"})
        assert r.status_code == 200 and r.json()[0]["uopid"] == "SE00001"
        r = c.get("/api/places/nearest", params={"lon": 10.29, "lat": 59.0, "env": "test"})
        assert r.status_code == 200 and r.json()["iri"] == EX + "C"


@pytest.mark.parametrize(
    "iri",
    [
        "http://example.org/x> } SERVICE <http://evil.example/> { ?s ?p ?o",
        "http://example.org/a b",
        'http://example.org/"x',
        "file:///etc/passwd",
        "",
    ],
)
async def test_a_crafted_iri_is_refused_before_any_query(iri):
    def no_query(request):
        raise AssertionError("no query may be sent")

    tt = TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(no_query)))
    with pytest.raises(places.NotSnappable):
        await NetworkSnapper(tt).snap("test", PlaceRef(iri=iri))
    assert await places.details(tt, "test", iri) is None


def _versions_tt(validities: dict[str, tuple[str | None, str | None]]):
    """A TripleTrail where every op in ``validities`` shares one era:canonicalURI."""

    def h(request):
        q = dict(httpx.QueryParams(request.content.decode()))["query"]
        if "era:canonicalURI" in q:
            rows = [b(v=op) for op in validities] if any(f"<{op}>" in q for op in validities) else []
        else:  # validity.query
            rows = [
                b(s=op, v="_:v" + op[-1], start=start, end=end)
                for op, (start, end) in validities.items()
                if f"<{op}>" in q and (start or end)
            ]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    return TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(h)))


async def test_a_point_snaps_to_its_version_valid_on_the_date():
    """#403: RINF republishes Germany's points for 2027 under new IRIs sharing
    era:canonicalURI; a place found today names today's version."""
    t = _versions_tt({EX + "T": (None, "2098-12-31"), EX + "U": ("2099-01-01", None)})
    assert await places.version_on(t, "test", EX + "T", "2099-06-01") == EX + "U"
    assert await places.version_on(t, "test", EX + "U", "2026-12-05") == EX + "T"
    assert await places.version_on(t, "test", EX + "T", "2026-12-05") == EX + "T"


async def test_a_point_without_other_versions_stays_itself():
    t = _versions_tt({})
    assert await places.version_on(t, "test", EX + "A", "2099-06-01") == EX + "A"
    assert await places.version_on(t, "test", "not an iri", "2099-06-01") == "not an iri"


async def test_search_finds_curated_points_of_the_network():
    """#403: curated points (the LHS, #225) live in net-{env} only, not in the RINF graphs."""
    lhs = "http://w3id.org/rinf-routing/curated/lhs/op-hrubieszow"

    def h(request):
        q = dict(httpx.QueryParams(request.content.decode()))["query"]
        ds = request.url.path.split("/")[1]
        rows = []
        if ds == "net-test" and "graph/curated" in q:
            rows = [b(op=lhs, label="Hrubieszów LHS", uopid="PL-LHS-HR", wkt="POINT (23.9 50.8)")]
        elif "tt:search" in q and "rubiesz" in q:
            rows = [b(op=EX + "H", label="Hrubieszów Towarowy", uopid="PL06610", wkt="POINT (23.9 50.8)", best="1")]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    t = TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(h)))
    assert [p.label for p in await places.search(t, "test", "hrubieszów")] == ["Hrubieszów Towarowy", "Hrubieszów LHS"]
    assert [p.uopid for p in await places.search(t, "test", "pl-lhs")] == ["PL-LHS-HR"]
    assert await places.search(t, "test", "zamość") == []
    assert (await places.details(t, "test", lhs)).label == "Hrubieszów LHS"
