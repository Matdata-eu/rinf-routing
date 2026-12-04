"""Build or refresh a network by hand: ``python -m rinf_routing.network build --env prod``."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from dataclasses import asdict

from ..config import get_settings
from ..tripletrail import TripleTrail
from . import build, sync


async def run(args: argparse.Namespace) -> None:
    settings = get_settings()
    tt = TripleTrail(settings)
    try:
        for env in args.env or settings.environments:
            if args.command == "build":
                version = await sync.data_version(tt, settings.atlas_dataset, env)
                report = await build.build(
                    tt, env, version, threshold_m=args.threshold, routing_dataset=settings.app_dataset
                )
            else:
                report = await sync.refresh(
                    tt, settings.atlas_dataset, env, settings.app_dataset, threshold_m=args.threshold
                )
            print(json.dumps(asdict(report) if report else {"env": env, "up_to_date": True}, indent=2))
    finally:
        await tt.aclose()


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m rinf_routing.network", description=__doc__)
    ap.add_argument("command", choices=["build", "refresh"], help="build always, or only when the data changed")
    ap.add_argument("--env", action="append", help="environment (repeat); default: RR_ENVS")
    ap.add_argument("--threshold", type=float, default=300.0, help="link distance in metres")
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
