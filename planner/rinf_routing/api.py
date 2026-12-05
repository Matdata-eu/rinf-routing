"""The planner API's contract (#404, docs/api.md "Stability"): its version and how stable each
endpoint is, written into the OpenAPI document.

``API_VERSION`` is the contract's version, apart from the planner's release version: within a
major version every change is additive. Each operation carries ``x-stability-level``, the
extension oasdiff reads (CI's "API contract" check): ``stable`` is checked for breaking changes;
``alpha`` (experimental) and ``draft`` (internal) are not. Internal endpoints also carry
``x-internal: true``: they serve this project's own web app or operations, not other clients.
"""

from __future__ import annotations

from typing import Any

API_VERSION = "1.0.0"

STABLE, EXPERIMENTAL, INTERNAL = "stable", "alpha", "draft"

# Every path the app serves, by stability. A new path must be added here (tests/test_api_contract.py).
STABILITY: dict[str, str] = {
    "/api/health": STABLE,
    "/api/meta": STABLE,
    "/api/datasets": STABLE,
    "/api/datasets/{env}/change-dates": STABLE,
    "/api/places": STABLE,
    "/api/places/nearest": STABLE,
    "/api/facilities": STABLE,
    "/api/trains/combine": STABLE,
    "/api/journeys": STABLE,
    "/api/journeys/compare": STABLE,
    "/api/drivers/cover": STABLE,
    # Stopgap until TripleTrail answers it itself (tripletrail#945): its shape may change.
    "/api/journeys/diagnose": EXPERIMENTAL,
    # The network map's own reads (phase 2 in docs/PLAN.md).
    "/api/network/levels": EXPERIMENTAL,
    "/api/network/edge": EXPERIMENTAL,
    # RINF Atlas's ERATV lookups, for this project's train editor.
    "/api/eratv": INTERNAL,
    "/api/eratv/requests/{rid}": INTERNAL,
    "/api/eratv/types": INTERNAL,
    "/api/eratv/types/{type_id}": INTERNAL,
    "/api/eratv/types/{type_id}/fetch": INTERNAL,
    "/api/eratv/upload": INTERNAL,
    # Operations (docs/operations.md): health checks of the stack, not of the API.
    "/healthz": INTERNAL,
    "/readyz": INTERNAL,
}

_METHODS = {"get", "put", "post", "delete", "patch", "head", "options"}


def mark(schema: dict[str, Any]) -> dict[str, Any]:
    """The OpenAPI document with the contract's version and each operation's stability."""
    schema["info"]["version"] = API_VERSION
    schema["info"]["description"] = (
        "Stable endpoints change only additively within a major version of this API; "
        "experimental (x-stability-level alpha) and internal (draft, x-internal) ones may change "
        "at any time. See docs/api.md, section Stability."
    )
    for path, ops in schema.get("paths", {}).items():
        level = STABILITY.get(path, STABLE)
        for method, op in ops.items():
            if method not in _METHODS:
                continue
            op["x-stability-level"] = level
            if level == INTERNAL:
                op["x-internal"] = True
    return schema
