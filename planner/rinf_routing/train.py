"""A train's vehicles combined into one profile (docs/rules.md, "Combining a train's vehicles").

Ported from RINF Atlas api/app/compat.py (combine, combine_by, _scope, _apply,
_pantograph_spacing) at commit 46923b5. Differences: the rules come from rules/rules.ttl
(rr:scope, rr:combineBy, rr:vehicleDefault, rr:lengthFrom instead of atlas:combineOver and
friends), groups name a vehicle of the train instead of carrying its values, the scope
"traction" selects the groups of kind traction, and `set_by` names vehicles, not group indexes.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from .models import CombinedTrain, CombinedValue, GroupKind, HandoverKind, Train, VehicleRole
from .rules import Rule

NO_COMMON = "urn:rinf-routing:no-common-value"  # an empty intersection: matches no track value


class TrainError(ValueError):
    """The train cannot be combined: a group names no vehicle, or a value has the wrong shape."""


def is_empty(v: Any) -> bool:
    return v is None or v == "" or (isinstance(v, list) and not [x for x in v if x is not None and x != ""])


def _number(v: Any, key: str) -> float:
    if isinstance(v, list):
        if len(v) != 1:
            raise TrainError(f"{key}: expected one number")
        v = v[0]
    if isinstance(v, bool):
        raise TrainError(f"{key}: expected a number")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise TrainError(f"{key}: expected a number, got {v!r}") from None
    if not math.isfinite(f):
        raise TrainError(f"{key}: expected a finite number")
    return f


def _terms(v: Any, key: str, kind: str) -> list:
    out: list = []
    for x in v if isinstance(v, list) else [v]:
        if kind == "boolean" and not isinstance(x, bool):
            raise TrainError(f"{key}: expected true or false")
        if kind == "terms" and (isinstance(x, bool) or not isinstance(x, str | int | float)):
            raise TrainError(f"{key}: expected IRIs, strings or numbers")
        if x not in out:
            out.append(x)
    return out


def _norm(rule: Rule, v: Any) -> Any:
    if rule.kind == "number":
        return _number(v, rule.key)
    out = _terms(v, rule.key, rule.kind)
    fits = dict(rule.also_fits)
    for x in list(out):  # rr:alsoFits: a GA vehicle also fits GB and GC
        out += [w for w in fits.get(x, ()) if w not in out]
    return out


def combine_by(rule: Rule) -> str:
    """The rule's rr:combineBy, else what its constraint implies: the most demanding vehicle."""
    if rule.combine_by:
        return rule.combine_by
    if rule.kind == "boolean":
        return "all"
    if rule.kind == "terms":
        return "intersection"
    return "max" if rule.constraint in ("minInclusive", "minExclusive") else "min"


def _scope(rule: Rule, train: Train) -> list[int]:
    """Indexes of the groups whose value counts for the rule."""
    groups = train.groups
    if rule.scope == "leading":
        lead = [i for i, g in enumerate(groups) if VehicleRole.LEADING_CAB in g.roles]
        return lead[:1] or [0]
    if rule.scope == "tail":
        return [len(groups) - 1]
    if rule.scope == "pantograph":
        return [i for i, g in enumerate(groups) if VehicleRole.PANTOGRAPH_RAISED in g.roles]
    if rule.scope == "traction":
        return [i for i, g in enumerate(groups) if g.kind is GroupKind.TRACTION]
    if rule.scope == "train":
        return []
    return list(range(len(groups)))


def _apply(by: str, vals: list) -> Any:
    if by == "sum":
        return sum(vals)
    if by == "max":
        return max(vals)
    if by == "min":
        return min(vals)
    if by == "all":
        return all(x is True for xs in vals for x in xs)
    if by == "union":
        return sorted({x for xs in vals for x in xs}, key=str)
    common = set(vals[0])
    for xs in vals[1:]:
        common &= set(xs)
    return [x for x in vals[0] if x in common] or [NO_COMMON]


def _pantograph_spacing(train: Train, values: list[dict], own: list[float], length_key: str) -> float | None:
    """The shortest distance between raised pantographs: a unit's own spacing (two raised on
    one unit) and the distance between the centres of consecutive units with one raised."""
    vals = list(own)
    pos: list[float] = []
    at = 0.0
    for i, g in enumerate(train.groups):
        ln = values[i].get(length_key)
        if is_empty(ln):
            pos = []
            break
        ln = _number(ln, length_key)
        for _ in range(g.count):
            if VehicleRole.PANTOGRAPH_RAISED in g.roles:
                pos.append(at + ln / 2)
            at += ln
    if len(pos) > 1:
        vals.append(min(b - a for a, b in zip(pos, pos[1:], strict=False)))
    return min(vals) if vals else None


def _braked_mass_percentage(rule: Rule, train: Train, values: list[dict], scope: list[int]) -> float | None:
    """The train's braked mass percentage λ = Σ braked mass / Σ mass · 100 (#349, architect).
    ERATV 4.7.6 gives each vehicle type its braked mass B (t) and its percentage λv, so its mass is
    B · 100 / λv, for the load condition both are declared for. Empty when a vehicle lacks either
    value (also an unbraked vehicle, λv 0): never a partial sum."""
    bk = rule.braked_mass_from or "brakedMass"
    braked = mass = 0.0
    for i in scope:
        lam, bm = values[i].get(rule.key), values[i].get(bk)
        if is_empty(lam) or is_empty(bm):
            return None
        lam, bm = _number(lam, rule.key), _number(bm, bk)
        if lam <= 0 or bm <= 0:
            return None
        n = train.groups[i].count
        braked += n * bm
        mass += n * bm * 100 / lam
    return round(100 * braked / mass, 1) if mass else None


def _output(v: Any) -> Any:
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def combine(rules: Iterable[Rule], train: Train) -> CombinedTrain:
    """The train as one profile: per rule the groups that count (rr:scope) and how their values
    make the train's (rr:combineBy). Identical vehicles count once each for a sum. A value
    entered for the whole train wins. A rule is not checked (value null) when a vehicle that
    counts has no value for it, and not applicable (``applicable`` false) when its scope selects
    no vehicle of the train."""
    by_id = {v.id: v for v in train.vehicles}
    missing_ids = [g.vehicle for g in train.groups if g.vehicle not in by_id]
    if missing_ids:
        raise TrainError(f"groups name vehicles the train does not have: {', '.join(missing_ids)}")
    values = [by_id[g.vehicle].values for g in train.groups]
    out: list[CombinedValue] = []
    for r in rules:
        key, by = r.key, combine_by(r)
        entered = train.values.get(key)
        if not is_empty(entered):
            out.append(CombinedValue(key=key, value=_output(_norm(r, entered))))
            continue
        scope = _scope(r, train)
        if r.fitted_with:  # only the vehicles fitted with the brake the input is about (#156)
            brake, not_fitted = r.fitted_with
            scope = [
                i
                for i in scope
                if not is_empty(values[i].get(brake)) and not set(_list_of(values[i].get(brake))) <= set(not_fitted)
            ]
            if not scope:
                out.append(CombinedValue(key=key, value=None))
                continue
        if not scope and r.scope != "train":
            # no vehicle the rule is about (no raised pantograph): not applicable (ADR 0004)
            out.append(CombinedValue(key=key, value=None, applicable=False))
            continue
        # a vehicle in scope without a value counts as rr:vehicleDefault (a unit with its
        # pantograph raised raises one), also when it is the only one (#154)
        default = r.vehicle_default
        have, missing = [], []
        for i in scope:
            v = values[i].get(key)
            if is_empty(v) and default is not None:
                v = default
            (missing if is_empty(v) else have).append((i, v))
        if by == "ratio":
            val = _braked_mass_percentage(r, train, values, scope)
            out.append(CombinedValue(key=key, value=_output(val), set_by=_ids(train, scope) if val is not None else []))
            continue
        if by == "spacing":
            own = [_number(v, key) for _, v in have]
            val = _pantograph_spacing(train, values, own, r.length_from or "trainLength")
            setters = scope if val is not None else []
            out.append(CombinedValue(key=key, value=_output(val), set_by=_ids(train, setters)))
            continue
        if not have or missing:
            out.append(CombinedValue(key=key, value=None))
            continue
        vals = [_norm(r, v) for _, v in have]
        if by == "sum":
            result = sum(x * train.groups[i].count for x, (i, _) in zip(vals, have, strict=True))
            setters = [i for i, _ in have]
        else:
            result = _apply(by, vals)
            # the groups that set the value: without them it would be different
            setters = [
                i for k, (i, _) in enumerate(have) if len(have) == 1 or _apply(by, vals[:k] + vals[k + 1 :]) != result
            ]
            # tied vehicles (two with the same highest axle load): each of them sets it
            setters = setters or [
                i for k, (i, _) in enumerate(have) if by in ("intersection", "union", "all") or vals[k] == result
            ]
        out.append(CombinedValue(key=key, value=_output(result), set_by=_ids(train, setters)))
    return CombinedTrain(train=train.id, values=out)


def _list_of(v: Any) -> list:
    return list(v) if isinstance(v, list | tuple) else [v]


def _ids(train: Train, groups: list[int]) -> list[str]:
    seen: list[str] = []
    for i in groups:
        vid = train.groups[i].vehicle
        if vid not in seen:
            seen.append(vid)
    return seen


def consist(train: Train, kind: GroupKind) -> list[tuple[str, int]]:
    """The train's groups of one kind, front to back, as (vehicle, count); consecutive groups of
    the same vehicle count as one (10 + 10 wagons is 20 wagons)."""
    out: list[tuple[str, int]] = []
    for g in train.groups:
        if g.kind is not kind:
            continue
        if out and out[-1][0] == g.vehicle:
            out[-1] = (g.vehicle, out[-1][1] + g.count)
        else:
            out.append((g.vehicle, g.count))
    return out


def classify(a: Train, b: Train) -> HandoverKind | None:
    """The kind of handover from train ``a`` to train ``b`` (ADR 0015, #210): the same load
    (vehicles, counts and order) behind other traction is a traction change; another load is
    transloading; trains without load groups (passenger trains) change trains. None when nothing
    changes: the same load and the same traction."""
    load_a, load_b = consist(a, GroupKind.LOAD), consist(b, GroupKind.LOAD)
    if not load_a and not load_b:
        return HandoverKind.CHANGE_OF_TRAINS if a.id != b.id else None
    if load_a != load_b:
        return HandoverKind.TRANSLOADING
    return HandoverKind.TRACTION_CHANGE if consist(a, GroupKind.TRACTION) != consist(b, GroupKind.TRACTION) else None
