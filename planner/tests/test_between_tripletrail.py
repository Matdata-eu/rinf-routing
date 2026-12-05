"""Route knowledge "between A and B" (issue #235) on Fixtureland and a real TripleTrail: Alpha to
Foxtrot runs over the sections Alpha-Bravo and Bravo-Foxtrot.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

from test_router_tripletrail import DS, FX, pytestmark, tt  # noqa: F401

from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.network import between, rule_data


async def test_alpha_to_foxtrot_is_two_sections(tt):  # noqa: F811
    router = TripleTrailRouter(tt, rule_data.read_rules())
    got = await between.sections_between(tt, router, NetworkSnapper(tt), DS, f"{FX}op-A", f"{FX}op-F")
    assert got == [f"{FX}sol-A-B", f"{FX}sol-B-F"]
