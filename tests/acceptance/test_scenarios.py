"""Acceptance scenarios against a running planner.

    RR_URL=http://localhost:8090 RR_DATA=fixture pytest tests/acceptance

RR_DATA selects which scenarios run: `fixture` (Fixtureland, every PR) or `rinf-prod` /
`rinf-uat` (real RINF data, nightly). Without RR_URL only the static checks in
test_scenario_files.py run. Scenarios of a milestone that is not reached yet are expected to
fail (xfail, not strict) until RR_MILESTONE includes it, so they show progress without
breaking the build.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
import warnings

import pytest
from adapter import FX, Answer, cover_request, drivers, endpoint, from_response, short, to_request
from loader import load_scenarios, load_trains

URL = os.environ.get("RR_URL", "").rstrip("/")
DATA = os.environ.get("RR_DATA", "fixture")
REACHED = {m.strip() for m in os.environ.get("RR_MILESTONE", "").split(",") if m.strip()}

SCENARIOS = [s for s in load_scenarios() if s.get("data", "fixture") == DATA and s.get("kind") != "browser"]


def cases(s: dict):
    if "cases" in s:
        for i, c in enumerate(s["cases"]):
            yield f"{s['id']}.{i + 1}", c["request"], c["expect"]
    elif "request" in s and "generate" not in s and "repeat_of" not in s:
        yield s["id"], s["request"], s["expect"]


PARAMS = []
for s in SCENARIOS:
    for cid, req, exp in cases(s):
        marks = []
        if s.get("milestone") not in REACHED:
            marks.append(pytest.mark.xfail(reason=f"milestone {s.get('milestone')} not reached", strict=False))
        PARAMS.append(pytest.param(req, exp, id=f"{cid} {s['title']}", marks=marks))


# A cold planner (first train after TripleTrail starts) may take far longer than the budget.
WARMUP_TIMEOUT = float(os.environ.get("RR_WARMUP_TIMEOUT", "300"))
# Untimed requests before the timed one: two, since the second request on a fresh staging server
# was still well above steady state (PM, 2026-12-05).
WARMUPS = max(1, int(os.environ.get("RR_WARMUPS", "2")))
# Each planner worker keeps its own Reporter cache (#365): warm-ups go on new connections so they
# spread over the workers; set RR_WARMUPS to at least the worker count (4 on staging).
CLOSE = {"Connection": "close"}
# Staging reaches the planner through an SSH tunnel that no user goes through (#371). With
# RR_SERVER_TIME_CMD (e.g. "ssh -i key root@host") the budget gates on the time measured on the
# server itself: curl there against RR_SERVER_URL (default RR_URL). The tunnel's wall time stays
# in the timings table as information.
SERVER_TIME_CMD = os.environ.get("RR_SERVER_TIME_CMD", "").strip()
SERVER_URL = os.environ.get("RR_SERVER_URL", URL).rstrip("/")


def server_seconds(path: str, body: dict) -> float:
    """One request timed by curl on the server (time_total); fails the test if curl does."""
    curl = (
        "curl -sS -o /dev/null -w '%{http_code} %{time_total}' -H 'Content-Type: application/json' "
        f"--data-binary @- {shlex.quote(SERVER_URL + path)}"
    )
    out = subprocess.run(
        [*shlex.split(SERVER_TIME_CMD), curl], input=json.dumps(body), capture_output=True, text=True, timeout=300
    )
    assert out.returncode == 0, f"server timing failed: {out.stderr.strip()[:300]}"
    code, secs = out.stdout.split()
    assert code == "200", f"server timing: HTTP {code}"
    return float(secs)


@pytest.fixture(scope="session")
def client():
    if not URL:
        pytest.skip("RR_URL not set: no planner to test against")
    httpx = pytest.importorskip("httpx")
    with httpx.Client(base_url=URL, timeout=60) as c:
        yield c


# Names of real places resolved so far, so checks can compare the planner's IRIs with names
RESOLVED: dict[str, str] = {}


def resolver(client):
    """Real places are named in the scenarios; /api/places turns a name into an IRI."""

    def resolve(name: str) -> str:
        if name in RESOLVED:
            return RESOLVED[name]
        r = client.get("/api/places", params={"q": name, "env": "uat" if DATA == "rinf-uat" else "prod"})
        if r.status_code == 404:
            pytest.skip("/api/places is not there yet: real places cannot be resolved")
        r.raise_for_status()
        hits = r.json()
        assert hits, f"no place called {name!r}"
        exact = [h for h in hits if h.get("label", "").casefold() == name.casefold()]
        RESOLVED[name] = (exact or hits)[0]["iri"]
        return RESOLVED[name]

    return resolve


@pytest.mark.parametrize("req,exp", PARAMS)
def test_scenario(client, req, exp, record_property):
    body = to_request(req, load_trains()[DATA if DATA == "fixture" else "rinf"], DATA, resolver(client))
    if "max_seconds" in exp:
        # The time budget is steady state (PM, 2026-12-05): untimed warm-up requests first (RR_WARMUPS).
        # The cold time is recorded as information, never as a failure.
        t0 = time.perf_counter()
        client.post(endpoint(req), json=body, timeout=WARMUP_TIMEOUT, headers=CLOSE)
        cold = time.perf_counter() - t0
        for _ in range(WARMUPS - 1):  # a fresh server's store warms over more than one request
            client.post(endpoint(req), json=body, timeout=WARMUP_TIMEOUT, headers=CLOSE)
        record_property("cold_seconds", f"{cold:.2f}")
        print(f"cold first request: {cold:.2f} s")
    on_server = None
    if "max_seconds" in exp and SERVER_TIME_CMD:
        on_server = server_seconds(endpoint(req), body)
        record_property("server_seconds", f"{on_server:.2f}")
    t0 = time.perf_counter()
    r = client.post(endpoint(req), json=body)
    elapsed = time.perf_counter() - t0
    if "max_seconds" in exp:
        # Wall time against the planner's own time and the answer's size, to tell the planner
        # from the network and nginx (PM, 2026-12-05).
        record_property("warm_seconds", f"{elapsed:.2f}")
        record_property("response_kb", f"{len(r.content) / 1024:.0f}")
        try:
            total = (r.json().get("timings_ms") or {}).get("total")
        except ValueError:
            total = None
        if total is not None:
            record_property("planner_seconds", f"{float(total) / 1000:.2f}")
    assert r.status_code == 200, f"{r.status_code}: {r.text[:500]}"
    diagnosis = None
    if "diagnosis" in exp:
        d = client.post("/api/journeys/diagnose", json=body)
        assert d.status_code == 200, f"diagnose: {d.status_code}: {d.text[:500]}"
        diagnosis = d.json()
    ans = from_response(r.json(), diagnosis)
    if "without_transloading" in exp:
        # The same journey with transloading off: what the user gets without a handover (#218).
        alt = {**req, "options": {**req.get("options", {}), "allowTransloading": False}}
        alt_body = to_request(alt, load_trains()[DATA if DATA == "fixture" else "rinf"], DATA, resolver(client))
        a = client.post(endpoint(alt), json=alt_body)
        assert a.status_code == 200, f"without transloading: {a.status_code}: {a.text[:500]}"
        alt_diag = None
        if "diagnosis" in exp["without_transloading"]:
            d = client.post("/api/journeys/diagnose", json=alt_body)
            assert d.status_code == 200, f"diagnose: {d.status_code}: {d.text[:500]}"
            alt_diag = d.json()
        ans.other["without_transloading"] = from_response(a.json(), alt_diag)
    if req.get("drivers"):
        driver_cover(client, req, body, ans, exp, resolver(client))
    check(ans, exp, elapsed if on_server is None else on_server)


# A command that prints the planner's log (docker compose logs planner in CI), for the privacy check
LOG_CMD = os.environ.get("RR_LOG_CMD", "").strip()


def driver_cover(client, req: dict, body: dict, ans: Answer, exp: dict, resolve=None) -> None:
    """ADR 0016: the drivers go with one analysis of the best plan, then the privacy probes."""
    assert ans.raw.get("plans"), "no plan to cover"
    team = drivers(req["drivers"], resolve)
    c = client.post("/api/drivers/cover", json=cover_request(body, ans.raw["plans"][0], team))
    assert c.status_code == 200, f"cover: {c.status_code}: {c.text[:500]}"
    ans.cover = c.json()
    if "privacy" not in exp:
        return
    # Requests the planner must refuse, each carrying the drivers' personal data in a bad field:
    # the refusal may say which field is wrong, but never echo the value (#237).
    texts = []
    for bad in privacy_probes(team):
        e = client.post("/api/drivers/cover", json=cover_request(body, ans.raw["plans"][0], bad))
        assert e.status_code >= 400, f"a bad driver record was accepted: {e.status_code}"
        texts.append(e.text)
    ans.privacy["errors"] = texts
    if LOG_CMD:
        out = subprocess.run(shlex.split(LOG_CMD), capture_output=True, text=True, timeout=120)
        ans.privacy["logs"] = out.stdout + out.stderr


def privacy_probes(team: list[dict]) -> list[list[dict]]:
    """Copies of the drivers, each with one invalid field that holds personal data."""
    probes = []
    long_name = [{**d, "name": f"{d.get('name') or d['code']} " + "x" * 300} for d in team]
    probes.append(long_name)
    bad_date = [{**d, "vehicles": [{**v, "valid_until": f"31/12/2027 {d['code']}"} for v in d["vehicles"]]} for d in team]
    probes.append(bad_date)
    bad_category = [{**d, "category": f"Z {d['code']}"} for d in team]
    probes.append(bad_category)
    return probes


# ---- expectations -------------------------------------------------------------------------

def check(ans: Answer, exp: dict, elapsed: float) -> None:
    unknown = set(exp) - set(CHECKS)
    assert not unknown, f"the runner does not check {sorted(unknown)} yet: add it to CHECKS"
    for key, value in exp.items():
        CHECKS[key](ans, value, elapsed)


def best(ans: Answer):
    """The first plan: plans come best first, and the shortest route is the best plan when it
    ranks first (ADR 0014)."""
    assert ans.plans, f"no plan; diagnosis: {ans.diagnosis}"
    return ans.plans[0]


def in_range(actual: float, want) -> bool:
    if isinstance(want, list):
        return want[0] <= actual <= want[1]
    return abs(actual - want) <= max(0.5, 0.02 * want)


def check_plan(p, want: dict) -> None:
    for k, v in want.items():
        if k == "level":
            assert p.level == v, f"level {p.level}, expected {v}"
        elif k == "level_in":
            assert p.level in v, f"level {p.level}, expected one of {v}"
        elif k == "route":
            assert p.route == v, f"route {p.route}, expected {v}"
        elif k == "length_km":
            assert in_range(p.length_km, v), f"length {p.length_km:.1f} km, expected {v}"
        elif k == "network_level":
            assert v in p.network_levels, f"network levels {p.network_levels}, expected {v}"
        elif k == "countries_include":
            assert set(v) <= p.countries, f"countries {p.countries}, expected {v}"
        elif k == "legs":
            assert len(p.legs) == len(v), f"{len(p.legs)} legs, expected {len(v)}"
            for got, w in zip(p.legs, v):
                for lk, lv in w.items():
                    assert got.get(lk) == lv, f"leg {lk} {got.get(lk)}, expected {lv}"
        elif k == "handovers":
            assert len(p.handovers) == len(v), f"handovers {p.handovers}, expected {v}"
            for got, w in zip(p.handovers, v):
                if "at" in w:
                    assert got["at"] == w["at"], f"handover at {got['at']}, expected {w['at']}"
                if "at_one_of" in w:
                    assert got["at"] in w["at_one_of"], f"handover at {got['at']}, expected one of {w['at_one_of']}"
                if "kind" in w:
                    assert got["kind"] == w["kind"]
        elif k == "findings":
            check_findings(p, v)
        else:
            raise AssertionError(f"the runner does not check plan.{k} yet")


def check_findings(p, want: list) -> None:
    if not want:
        bad = [f for f in p.findings if f.result not in ("pass", "not_applicable")]
        assert not bad, f"expected no findings, got {[(f.rule, f.result) for f in bad]}"
        return
    for w in want:
        hits = [f for f in p.findings if f.rule == w["rule"] and f.result == w["result"]]
        assert hits, f"no {w['result']} finding for {w['rule']}; got {[(f.rule, f.result) for f in p.findings]}"
        f = hits[0]
        if "category" in w:
            assert f.category == w["category"], f"{f.rule} category {f.category}"
        if "derogable" in w:
            assert f.derogable == w["derogable"], f"{f.rule} derogable {f.derogable}"
        if "at" in w and f.at:
            assert set(f.at) == set(w["at"]), f"{f.rule} at {f.at}, expected {w['at']}"
        if "message" in w:
            assert re.search(w["message"], f.message), f"message {f.message!r} !~ {w['message']!r}"
        if "passes_with" in w:
            check_passes_with(f.passes_with, w["passes_with"], f.rule)
        assert f.message.strip(), f"{f.rule}: every finding needs a sentence"


def _same_value(got: str, want) -> bool:
    """IRIs compare as strings, numbers as numbers ("400" and "400.0" are the same bound)."""
    try:
        return abs(float(got) - float(want)) < 1e-9
    except (TypeError, ValueError):
        return str(got) == str(want)


def check_passes_with(got: dict | None, want: dict, rule: str) -> None:
    assert got, f"{rule}: no passes_with, expected {want}"
    if "constraint" in want:
        assert got.get("constraint") == want["constraint"], f"{rule}: passes_with {got}, expected {want}"
    for w in want.get("values", []):
        assert any(_same_value(g, w) for g in got.get("values", [])), f"{rule}: passes_with {got}, expected {want}"


def check_segment_suggestions(p, want: list) -> None:
    """Each wanted suggestion must be among the plan's segment suggestions (#138)."""
    got = p.segment_suggestions
    for w in want:
        hits = [s for s in got if s.rule == w["rule"] and s.kind == w.get("kind", s.kind)]
        if "at" in w:
            hits = [s for s in hits if s.at and set(s.at) == set(w["at"])]
        assert hits, f"no {w.get('kind', '')} suggestion for {w['rule']}; got {[(s.rule, s.kind, s.at) for s in got]}"
        s = hits[0]
        if "level" in w:
            assert s.level == w["level"], f"{s.rule} {s.kind} suggestion reaches {s.level}, expected {w['level']}"
        if "passes_with" in w:
            check_passes_with(s.passes_with, w["passes_with"], s.rule)


def _diagnosis(ans, want, _):
    d = ans.diagnosis
    assert d, "expected a diagnosis, got none"
    for k, v in want.items():
        if k == "message":
            assert re.search(v, d.get("message", "")), f"diagnosis {d.get('message')!r} !~ {v!r}"
        elif k == "frontier":
            got = {o.get("uopid", o.get("name")) if isinstance(o, dict) else o for o in d.get("frontier", [])}
            assert set(v) <= got, f"frontier {got}, expected {v}"
        else:
            assert d.get(k) == v, f"diagnosis {k} {d.get(k)}, expected {v}"


def _reference(ans, want, _):
    refs = [p for p in ans.plans if p.reference]
    assert refs, "the shortest route must be shown as reference"
    check_plan(refs[0], want)


def _seconds(_, want, elapsed):
    assert elapsed <= want, f"took {elapsed:.2f} s, budget {want} s"


def _suggestions(ans, want, _):
    got = set(best(ans).suggestions)
    assert set(want) <= got, f"suggestions {got}, expected {want}"


def _not_handover(ans, want, _):
    at = {h["at"] for h in best(ans).handovers}
    assert not at & set(want), f"handover at {at & set(want)}, which has no facility"


def _border_links_used(ans, want, _):
    """A route across a border uses a derived border link (ADR 0009), and says so."""
    used = "border" in best(ans).network_levels
    assert used == want, f"border links used: {used}, expected {want}; network levels {best(ans).network_levels}"


def _no_not_applicable(ans, want, _):
    """segment.findings holds only what is not a pass; not_applicable stays out too (#172)."""
    listed = [(f.rule, f.at) for p in ans.plans for f in p.findings if f.result == "not_applicable"]
    assert not (want and listed), f"not_applicable findings listed: {listed}"


def _max_handovers(ans, want, _):
    most = max((len(p.handovers) for p in ans.plans), default=0)
    assert most <= want, f"a plan hands over {most} times, at most {want} allowed"


def _plans(ans, want, _):
    assert len(ans.plans) == want, f"{len(ans.plans)} plans, expected {want}"


def _plans_min(ans, want, _):
    assert len(ans.plans) >= want, f"{len(ans.plans)} plans, expected at least {want}"


def _every_finding_has(ans, want, _):
    for p in ans.plans:
        for f in p.findings:
            for k in want:
                assert getattr(f, k, None), f"finding {f.rule} has no {k}"


def _rules_not_failed(ans, want, _):
    failed = {f.rule for f in best(ans).findings if f.result == "fail"}
    assert not failed & set(want), f"{failed & set(want)} failed"


def _failed_rules_only(ans, want, _):
    """The best plan fails, but only on these rules (a known data cause, e.g. #276)."""
    failed = {f.rule for f in best(ans).findings if f.result == "fail"}
    assert failed, f"expected failures of {want}, got none"
    assert failed <= set(want), f"failed rules {sorted(failed)}, expected only {want}"


def _matrix(ans, want, _):
    got = ans.raw.get("matrix", {})
    for train_id, level in want.items():
        ok = got.get(train_id) in level if isinstance(level, list) else got.get(train_id) == level
        assert ok, f"{train_id}: {got.get(train_id)}, expected {level}"


def _date(ans, want, _):
    """The plans were computed for the asked date (ADR 0011)."""
    assert ans.raw.get("date") == str(want), f"plans for {ans.raw.get('date')}, expected {want}"


def _changes_min(ans, want, _):
    """#294 on real data: at least this many differences from today along the best plan."""
    changes = (ans.raw.get("plans") or [{}])[0].get("changes", [])
    kinds = sorted({c["kind"] for c in changes})
    assert len(changes) >= want, f"{len(changes)} changes ({kinds}), expected at least {want}"


def _every_failure_has_suggestion(ans, want, _):
    """Mitigations (#138): each failing rule on the best plan has a segment suggestion."""
    p = best(ans)
    failed = {f.rule for f in p.findings if f.result == "fail"}
    suggested = {s.rule for s in p.segment_suggestions}
    got = [(s.rule, s.kind, s.level) for s in p.segment_suggestions]
    assert not want or failed <= suggested, f"failing rules {sorted(failed - suggested)} have no suggestion; got {got}"


def _changes(ans, want, _):
    """#294: the best plan lists these differences from today ({kind, element}, the element as a
    Fixtureland local name such as sol-C-X). A changed entry may also name today_element (local
    name), key, result and today_result, and value and today_value (numbers compare as numbers)."""
    changes = (ans.raw.get("plans") or [{}])[0].get("changes", [])
    got = sorted((c["kind"], c["element"]) for c in changes)
    for w in want:
        hits = [c for c in changes if c["kind"] == w["kind"] and c["element"] == FX + w["element"]]
        assert hits, f"no {w} among the changes {got}"
        if "today_element" in w:
            hits = [c for c in hits if c.get("today_element") == FX + w["today_element"]]
        for k in ("key", "result", "today_result"):
            if k in w:
                hits = [c for c in hits if c.get(k) == w[k]]
        for k in ("value", "today_value"):
            if k in w:
                hits = [c for c in hits if _same_value(c.get(k), w[k])]
        assert hits, f"no change matches {w}; got {[c for c in changes if c['element'] == FX + w['element']]}"


def _first_leg_km(ans, want, _):
    """The best plan's first leg (before the first handover) is this long."""
    legs = best(ans).legs
    assert legs, "the best plan has no legs"
    assert in_range(legs[0]["length_km"], want), f"first leg {legs[0]['length_km']:.1f} km, expected {want}"


def _handover_among_plans(ans, want, _):
    """Some plan hands over at one of these places (the planner ranks the shortest first, #218)."""
    got = {h["at"] for p in ans.plans for h in p.handovers}
    assert got & set(want), f"handovers at {sorted(got)}, expected one of {want}"


def _without_transloading(ans, want, elapsed):
    """The same journey with transloading off, checked like a scenario of its own."""
    other = ans.other.get("without_transloading")
    assert other is not None, "the variant without transloading was not asked"
    check(other, want, elapsed)
def _cover(ans, want, _):
    """ADR 0016: the cover names these drivers for these stretches ({driver, from, to})."""
    assert ans.cover is not None, "no driver cover was asked for"
    got = [
        (p["driver"], short(p["from_place"]), short(p["to_place"]))
        for leg in ans.cover.get("legs", [])
        for p in leg.get("cover", [])
    ]
    for w in want:
        # a real place is named in the scenario and comes back as an IRI
        wanted = (w["driver"], RESOLVED.get(w["from"], w["from"]), RESOLVED.get(w["to"], w["to"]))
        assert (w["driver"], w["from"], w["to"]) in got or wanted in got, f"cover {got} lacks {w}"


def _not_qualified(ans, want, _):
    """A driver who can take no stretch of the plan, for a reason matching the pattern."""
    assert ans.cover is not None, "no driver cover was asked for"
    for w in want:
        parts = [
            p
            for leg in ans.cover.get("legs", [])
            for c in leg.get("coverage", [])
            if c["driver"] == w["driver"]
            for p in c.get("parts", [])
        ]
        assert parts, f"{w['driver']} is not in the coverage"
        assert not any(p["ok"] for p in parts), f"{w['driver']} can take a stretch: {parts}"
        reasons = sorted({r for p in parts for r in p.get("reasons", [])})
        assert any(re.search(w["reason"], r) for r in reasons), f"{w['driver']}: reasons {reasons} !~ {w['reason']!r}"


def _privacy(ans, want, _):
    """ADR 0007/0016, #237: no driver's code or name in an error the planner returns, nor in its log
    (the log needs RR_LOG_CMD; without it that half is reported as not checked)."""
    secrets = want.get("absent_from_server_logs", [])
    if want.get("absent_from_errors"):
        for text in ans.privacy.get("errors", []):
            leaked = [x for x in secrets + ["31/12/2027"] if x in text]
            assert not leaked, f"an error echoes driver data {leaked}: {text[:300]}"
    if secrets:
        logs = ans.privacy.get("logs")
        if logs is None:
            warnings.warn("RR_LOG_CMD not set: the planner log was not checked for driver data", stacklevel=1)
        else:
            leaked = [x for x in secrets if x in logs]
            assert not leaked, f"the planner log names drivers {leaked}"


CHECKS = {
    "best": lambda ans, w, _: check_plan(best(ans), w),
    "findings": lambda ans, w, _: check_findings(best(ans), w),
    "reference": _reference,
    "diagnosis": _diagnosis,
    "max_seconds": _seconds,
    "suggestions_include": _suggestions,
    "segment_suggestions": lambda ans, w, _: check_segment_suggestions(best(ans), w),
    "not_handover_at": _not_handover,
    "border_links_used": _border_links_used,
    "no_not_applicable_findings": _no_not_applicable,
    "max_handovers_in_any_plan": _max_handovers,
    "plans": _plans,
    "plans_min": _plans_min,
    "every_finding_has": _every_finding_has,
    "findings_rules_not_failed": _rules_not_failed,
    "failed_rules_only": _failed_rules_only,
    "matrix": _matrix,
    "changes": _changes,
    "date": _date,
    "changes_min": _changes_min,
    "every_failure_has_suggestion": _every_failure_has_suggestion,
    "first_leg_km": _first_leg_km,
    "handover_among_plans": _handover_among_plans,
    "without_transloading": _without_transloading,
    "cover": _cover,
    "not_qualified": _not_qualified,
    "privacy": _privacy,
}
