#!/usr/bin/env bash
# Which parts of the repository a pull request or push changes, so CI runs only the jobs that can
# be affected (#446). Prints `web=true|false`, `planner=…`, `stack=…` and `monitoring=…`, one per line; in a
# workflow, append them to $GITHUB_OUTPUT.
#
#   scripts/ci-changes.sh <base> <head> [workflow file]
#
# web      the web app: web/ and the OpenAPI contract its types come from
# planner  the planner and what it loads: planner/, rules/, ontology/, data/, and the web types
#          generated from its contract
# stack    what the compose stack and its scenarios run: the planner's paths, tests/acceptance/,
#          tests/fixtures/, deploy/, the compose files, and the web image's nginx and Dockerfile
#
# monitoring  the alert rules and the probe: deploy/monitoring/
#
# Everything is true when the diff can't be computed (a new branch, a force push, a shallow
# clone without the base), on a manual run (no base), or when the workflow file given or this
# script changed: better a run too many than a change nobody tested.
set -euo pipefail
base="${1:-}" head="${2:-HEAD}" workflow="${3:-}"

all() { printf 'web=true\nplanner=true\nstack=true\nmonitoring=true\n'; exit 0; }
[[ -z "$base" || "$base" =~ ^0+$ ]] && all
git cat-file -e "$base^{commit}" 2>/dev/null || git fetch -q --depth=1 origin "$base" 2>/dev/null || all
files="$(git diff --name-only "$base" "$head" 2>/dev/null)" || all

if grep -qxF -e scripts/ci-changes.sh ${workflow:+-e "$workflow"} <<<"$files"; then all; fi

has() { grep -qE "$1" <<<"$files" && echo true || echo false; }
planner_re='^(planner|rules|ontology|data)/'
echo "web=$(has '^web/|^planner/openapi\.json$')"
echo "planner=$(has "$planner_re"'|^web/src/api/types\.ts$|^scripts/sync-rules\.sh$')"
echo "stack=$(has "$planner_re"'|^tests/(acceptance|fixtures)/|^deploy/|^docker-compose[^/]*\.ya?ml$|^web/(Dockerfile|nginx\.conf|security-headers[^/]*\.conf)$')"
echo "monitoring=$(has '^deploy/monitoring/')"
