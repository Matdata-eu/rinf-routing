"""Write the planner's OpenAPI document: `python -m rinf_routing.openapi > openapi.json`.

CI regenerates it and fails when the committed file differs (ADR 0008).
"""

import json
import sys

from .main import app

if __name__ == "__main__":
    json.dump(app.openapi(), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
