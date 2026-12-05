"""ERATV vehicle types (docs/api.md, "ERATV").

Ported from RINF Atlas api/app2/eratv2.py at commit 46923b5, unchanged in behaviour. The types
and lookups are `atlas:EratvType` and `atlas:EratvRequest` records in TripleTrail's `atlas`
dataset, written by RINF Atlas's worker (ADR 0002). The planner never contacts ERATV: it queues
a lookup (a Type ID, or an uploaded XML export) and the worker does it.

A file a user uploads is not trusted: it never replaces a type fetched from ERATV, it does not
answer a later lookup of that Type ID and it is not listed (`source = upload`).

  GET  /api/eratv                         whether lookups are on, how many types are stored
  GET  /api/eratv/types?q=                stored types (name or Type ID), without uploads
  GET  /api/eratv/types/{type_id}         one stored type: summary, Turtle, values not converted
  POST /api/eratv/types/{type_id}/fetch   look a type up (stored: answers at once)
  POST /api/eratv/upload?filename=        an XML export downloaded from ERATV (request body)
  GET  /api/eratv/requests/{id}           how a lookup is going
"""

from __future__ import annotations

import base64
import json
import os
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request

from .models import EratvInfo, EratvRequest, EratvType, EratvTypeItem
from .tripletrail import TripleTrail

router = APIRouter(tags=["ERATV"])

A = "https://rinf-atlas.matdata.eu/ns#"  # the worker's vocabulary
XSD = "http://www.w3.org/2001/XMLSchema#"
TYPE_ID = re.compile(r"^\d{2}-\d{3}-\d{4}-\d(?:-\d{3}){1,2}$")
RID = re.compile(r"^[0-9a-f]{32}$")
QUEUE_LIMIT = 20
MAX_UPLOAD = 5 * 1024 * 1024
VIEW_URL = "https://eratv.era.europa.eu/Eratv/Home/View/"


def _tt(request: Request) -> tuple[TripleTrail, str]:
    return request.app.state.tt, request.app.state.settings.atlas_dataset


def lit(s: str) -> str:
    return json.dumps(s)  # a JSON string is a valid SPARQL string literal


def _type_id(raw: str) -> str:
    tid = raw.strip()
    if not TYPE_ID.match(tid):
        raise HTTPException(400, "a Type ID looks like 11-256-0001-3-002-001")
    return tid


def _type_iri(tid: str) -> str:
    return f"urn:atlas:eratv:type:{tid}"


def _req_iri(rid: str) -> str:
    return f"urn:atlas:eratv:request:{rid}"


def _int(v: str | None) -> int:
    return int(float(v)) if v else 0


async def _request(tt: TripleTrail, ds: str, iri: str) -> EratvRequest:
    props = {
        "type_id": "typeId",
        "status": "status",
        "reason": "reason",
        "message": "message",
        "requested_at": "requestedAt",
        "finished_at": "finishedAt",
    }
    opt = " ".join(f"OPTIONAL {{ <{iri}> <{A}{p}> ?{f} }}" for f, p in props.items())
    rows = await tt.select(ds, f"SELECT * WHERE {{ <{iri}> a <{A}EratvRequest> . {opt} }}")
    if not rows:
        raise HTTPException(404, "no such lookup (they are kept for a day)")
    r = rows[0]
    return EratvRequest(
        id=iri.rsplit(":", 1)[-1],
        typeId=r.get("type_id"),
        status=r.get("status"),
        reason=r.get("reason"),
        message=r.get("message"),
        requestedAt=r.get("requested_at"),
        finishedAt=r.get("finished_at"),
    )


async def _queue(
    tt: TripleTrail,
    ds: str,
    type_id: str | None,
    xml: bytes | None = None,
    filename: str | None = None,
    refresh: bool = False,
) -> EratvRequest:
    busy = await tt.select(
        ds,
        f"""SELECT (COUNT(?r) AS ?n) WHERE {{ ?r a <{A}EratvRequest> ; <{A}status> ?s
  FILTER(?s IN ("queued", "running")) }}""",
    )
    if busy and _int(busy[0].get("n")) >= QUEUE_LIMIT:
        raise HTTPException(429, "many ERATV lookups are waiting; try again in a minute")
    if xml is None:
        same = await tt.select(
            ds,
            f"""SELECT ?r WHERE {{ ?r a <{A}EratvRequest> ; <{A}typeId> {lit(type_id or "")} ;
  <{A}status> ?s ; <{A}requestedAt> ?at FILTER(?s IN ("queued", "running"))
  FILTER NOT EXISTS {{ ?r <{A}xml> ?x }} }} ORDER BY ?at LIMIT 1""",
        )
        if same:
            return await _request(tt, ds, same[0]["r"])
    iri = _req_iri(uuid.uuid4().hex)
    now = datetime.now(UTC).isoformat()
    triples = [
        f"<{iri}> a <{A}EratvRequest>",
        f'<{iri}> <{A}status> "queued"',
        f'<{iri}> <{A}requestedAt> "{now}"^^<{XSD}dateTime>',
        f'<{iri}> <{A}refresh> "{1 if refresh else 0}"^^<{XSD}integer>',
    ]
    if type_id:
        triples.append(f"<{iri}> <{A}typeId> {lit(type_id)}")
    if xml is not None:
        triples.append(f"<{iri}> <{A}xml> {lit(base64.b64encode(xml).decode())}")
    if filename:
        triples.append(f"<{iri}> <{A}filename> {lit(filename)}")
    await tt.update(ds, "INSERT DATA { " + " . ".join(triples) + " }")
    return await _request(tt, ds, iri)


@router.get("/api/eratv", response_model=EratvInfo)
async def eratv_info(request: Request) -> EratvInfo:
    tt, ds = _tt(request)
    n = await tt.select(
        ds,
        f"""SELECT (COUNT(?t) AS ?n) WHERE {{ ?t a <{A}EratvType> ; <{A}source> ?s
  FILTER(?s != "upload") }}""",
    )
    ready = await tt.select(
        ds,
        f"""SELECT ?v WHERE {{ ?s a <{A}Setting> ; <{A}env> "eratv" ;
  <{A}key> "vocab-version" ; <{A}value> ?v }} LIMIT 1""",
    )
    return EratvInfo(
        lookup=request.app.state.settings.eratv_lookup,
        stored=_int(n[0].get("n")) if n else 0,
        ready=bool(ready),
        source="https://eratv.era.europa.eu/",
    )


@router.get("/api/eratv/types", response_model=list[EratvTypeItem])
async def eratv_types(
    request: Request, q: str = Query("", max_length=100), limit: int = Query(20, ge=1, le=100)
) -> list[EratvTypeItem]:
    tt, ds = _tt(request)
    q = q.strip().lower()
    rows = await tt.select(
        ds,
        f"""SELECT ?id ?name ?cat ?man ?at WHERE {{ ?t a <{A}EratvType> ; <{A}typeId> ?id ;
  <{A}source> ?s ; <{A}fetchedAt> ?at FILTER(?s != "upload")
  OPTIONAL {{ ?t <{A}name> ?name }} OPTIONAL {{ ?t <{A}category> ?cat }} OPTIONAL {{ ?t <{A}manufacturer> ?man }} }}""",
    )
    items = [
        EratvTypeItem(
            typeId=r["id"], name=r.get("name"), category=r.get("cat"), manufacturer=r.get("man"), fetchedAt=r.get("at")
        )
        for r in rows
    ]
    if q:

        def hit(x: EratvTypeItem) -> bool:
            return x.typeId.lower().startswith(q) or q in (x.name or "").lower() or q in (x.manufacturer or "").lower()

        items = sorted(
            (x for x in items if hit(x)),
            key=lambda x: (not x.typeId.lower().startswith(q), (x.name or "").lower().find(q) % 1000, x.typeId),
        )
    else:
        items.sort(key=lambda x: x.fetchedAt or "", reverse=True)
    return items[:limit]


@router.get("/api/eratv/types/{type_id}", response_model=EratvType)
async def eratv_type(request: Request, type_id: str) -> EratvType:
    tt, ds = _tt(request)
    tid = _type_id(type_id)
    iri = _type_iri(tid)
    fields = {
        "summary": "summary",
        "unmapped": "unmapped",
        "coverage": "coverage",
        "ttl": "turtle",
        "fetched_at": "fetchedAt",
        "converted_at": "convertedAt",
        "source": "source",
    }
    opt = " ".join(f"OPTIONAL {{ <{iri}> <{A}{p}> ?{f} }}" for f, p in fields.items())
    rows = await tt.select(ds, f"SELECT * WHERE {{ <{iri}> a <{A}EratvType> . {opt} }}")
    if not rows:
        raise HTTPException(404, f"{tid} is not stored; look it up first")
    r = rows[0]
    return EratvType(
        typeId=tid,
        summary=json.loads(r.get("summary") or "{}"),
        unmapped=json.loads(r.get("unmapped") or "[]"),
        coverage=float(r["coverage"]) if r.get("coverage") else None,
        ttl=r.get("ttl"),
        fetchedAt=r.get("fetched_at"),
        convertedAt=r.get("converted_at"),
        source=r.get("source"),
        url=VIEW_URL + tid,
    )


@router.post("/api/eratv/types/{type_id}/fetch", response_model=EratvRequest)
async def eratv_fetch(request: Request, type_id: str, refresh: bool = False) -> EratvRequest:
    tt, ds = _tt(request)
    tid = _type_id(type_id)
    if not refresh:
        # a copy a user uploaded is not trusted, so it does not answer a lookup
        rows = await tt.select(
            ds,
            f"""SELECT ?at WHERE {{ <{_type_iri(tid)}> <{A}source> ?s ; <{A}fetchedAt> ?at
  FILTER(?s != "upload") }}""",
        )
        if rows:
            return EratvRequest(id=None, typeId=tid, status="done", message="already stored", finishedAt=rows[0]["at"])
    if not request.app.state.settings.eratv_lookup:
        raise HTTPException(503, "looking types up in ERATV is turned off here; upload the type's XML export")
    return await _queue(tt, ds, tid, refresh=refresh)


@router.post("/api/eratv/upload", response_model=EratvRequest)
async def eratv_upload(request: Request, filename: str = "") -> EratvRequest:
    tt, ds = _tt(request)
    too_big = HTTPException(413, "an ERATV XML export is smaller than 5 MB")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_UPLOAD:
        raise too_big
    body = bytearray()
    async for chunk in request.stream():  # stop reading at the limit, whatever the header says
        body += chunk
        if len(body) > MAX_UPLOAD:
            raise too_big
    data = bytes(body)
    if not data:
        raise HTTPException(400, "send the XML export as the request body")
    if b"<" not in data[:1024]:
        raise HTTPException(400, "this is not an XML file")
    name = os.path.basename(filename)[:200] or None
    if name and re.search(r"_(DRAFT|CANCELLED)\.xml$", name, re.I):
        raise HTTPException(400, "only published types are used: this file is a draft or a cancelled record")
    return await _queue(tt, ds, None, xml=data, filename=name)


@router.get("/api/eratv/requests/{rid}", response_model=EratvRequest)
async def eratv_request(request: Request, rid: str) -> EratvRequest:
    tt, ds = _tt(request)
    if not RID.match(rid):
        raise HTTPException(404, "no such lookup (they are kept for a day)")
    return await _request(tt, ds, _req_iri(rid))
