#!/usr/bin/env bash
# Release notes for version $1 (e.g. 0.4.0 or v0.4.0), on standard output: the CHANGELOG.md
# section "## [0.4.0] - <date>", then the commits since the previous tag grouped by their
# Conventional Commits type. Modelled on TripleTrail's .github/scripts/release-notes.sh.
# With --check, it only checks that CHANGELOG.md has that section.
set -euo pipefail

check=false
if [ "${1:-}" = --check ]; then
  check=true
  shift
fi
version=${1:?usage: release-notes.sh [--check] <version>}
version=${version#v}
cd "$(git rev-parse --show-toplevel)"

section() {
  awk -v v="$version" '
    /^## / {
      if (found) exit
      h = $0; sub(/^## \[?/, "", h); sub(/[] ].*$/, "", h)
      if (h == v) { found = 1; next }
    }
    found { print }
  ' CHANGELOG.md
}

if $check; then
  if [ -z "$(section | tr -d '[:space:]')" ]; then
    echo "CHANGELOG.md has no section \"## [$version]\": rename \"## Unreleased\" to \"## [$version] - $(date +%F)\" and start a new \"## Unreleased\"" >&2
    exit 1
  fi
  exit 0
fi

section
end=HEAD
if git rev-parse -q --verify "refs/tags/v$version" >/dev/null; then
  end=v$version
fi
previous=$(git describe --tags --abbrev=0 "$end^" 2>/dev/null || true)
if [ -z "$previous" ]; then
  # The first release: CHANGELOG.md says it all, and the full history is on GitHub.
  exit 0
fi
echo
echo "## Commits since $previous"
log() { git log --first-parent --no-merges --format='%s (%h)' "$previous..$end"; }
for group in "feat:Features" "fix:Fixes" "perf:Performance" "other:Other changes"; do
  type=${group%%:*}
  title=${group#*:}
  if [ "$type" = other ]; then
    lines=$(log | grep -Ev '^(feat|fix|perf)(\(|!|:)' || true)
  else
    lines=$(log | grep -E "^$type(\\(|!|:)" || true)
  fi
  if [ -n "$lines" ]; then
    printf '\n### %s\n\n' "$title"
    echo "$lines" | sed 's/^/- /'
  fi
done
