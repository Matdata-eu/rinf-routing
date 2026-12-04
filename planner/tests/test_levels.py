from dataclasses import dataclass

import pytest

from rinf_routing.levels import best_of, level_of, tier_admits, worst_of
from rinf_routing.models import Level, RuleCategory, RuleResult

T, OP = RuleCategory.TECHNICAL, RuleCategory.OPERATIONAL


@dataclass
class F:
    result: RuleResult
    category: RuleCategory = T
    derogable: bool = False


@pytest.mark.parametrize(
    ("findings", "expected"),
    [
        ([], Level.A),
        ([F(RuleResult.PASS)], Level.A),
        ([F(RuleResult.PASS), F(RuleResult.UNKNOWN)], Level.B),
        ([F(RuleResult.NOT_CHECKED, OP)], Level.B),
        ([F(RuleResult.NOT_APPLICABLE), F(RuleResult.PASS)], Level.A),
        ([F(RuleResult.FAIL, OP), F(RuleResult.UNKNOWN)], Level.C),
        ([F(RuleResult.FAIL, T, True), F(RuleResult.FAIL, OP)], Level.D),
        ([F(RuleResult.FAIL, T, True), F(RuleResult.FAIL, T, False)], Level.E),
    ],
)
def test_level_of(findings, expected):
    assert level_of(findings) is expected


def test_aggregation():
    assert worst_of([Level.A, Level.C, Level.B]) is Level.C
    assert best_of([Level.E, Level.B, Level.D]) is Level.B
    assert best_of([]) is Level.B


@pytest.mark.parametrize(("tier", "admitted"), [(1, "A"), (2, "AB"), (3, "ABC"), (4, "ABCD"), (5, "ABCDE")])
def test_tiers(tier, admitted):
    assert {lvl.value for lvl in Level if tier_admits(tier, lvl)} == set(admitted)
