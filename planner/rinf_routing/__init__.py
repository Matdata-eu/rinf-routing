"""RINF Routing planner: orchestrates TripleTrail queries into journey plans."""

import os

# The release the image was built from (#417): the publish workflow passes APP_VERSION, which
# the Dockerfile keeps as RR_APP_VERSION. A local run says 0.0.0.
__version__ = os.environ.get("RR_APP_VERSION") or "0.0.0"
