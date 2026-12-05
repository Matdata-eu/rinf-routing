#!/usr/bin/env bash
# Vendor the shared rules and vocabulary from the public rules repository, pinned (#440).
#
#   scripts/sync-rules.sh <tag>      copy that tag's files here and pin it in rules/PIN
#   scripts/sync-rules.sh --check    CI: fail when the vendored files differ from the pin
#
# The rules, the rr: vocabulary, the shapes, the rule cases and the authoring guide live in
# Matdata-eu/rinf-routing-rules (CC BY 4.0). Change them there, tag a release, then run this
# with the tag, review the diff, run the tests and commit. rules/PIN holds the tag and its
# commit: a tag that was moved after the pin fails the check instead of changing our rules.
# RULES_REPO overrides the repository (a local path for tests).
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
repo="${RULES_REPO:-https://github.com/Matdata-eu/rinf-routing-rules.git}"
pin="$root/rules/PIN"
# source path in the rules repository -> path here
files=(
  "rules/rules.ttl:rules/rules.ttl"
  "rules/tests:rules/tests"
  "rules/README.md:rules/README.md"
  "ontology/rr.ttl:ontology/rr.ttl"
  "ontology/rr-shapes.ttl:ontology/rr-shapes.ttl"
  "docs/rules.md:docs/rules.md"
  "LICENSE:rules/LICENSE"
)

fetch() { # <ref> <dir>: the repository at that ref, and its commit on stdout
  git -c advice.detachedHead=false clone -q --depth 1 --branch "$1" "$repo" "$2"
  git -C "$2" rev-parse HEAD
}

copy() { # <checkout> <destination root>
  for f in "${files[@]}"; do
    src="$1/${f%%:*}" dst="$2/${f#*:}"
    rm -rf "$dst"
    mkdir -p "$(dirname "$dst")"
    cp -r "$src" "$dst"
  done
}

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

if [ "${1:-}" = "--check" ]; then
  read -r ref commit < "$pin"
  got="$(fetch "$ref" "$tmp/src")"
  if [ "$got" != "$commit" ]; then
    echo "::error::rules/PIN pins $ref at $commit, but $repo now has $ref at $got (a moved tag?)" >&2
    exit 1
  fi
  copy "$tmp/src" "$tmp/want"
  status=0
  for f in "${files[@]}"; do
    dst="${f#*:}"
    if ! diff -r "$tmp/want/$dst" "$root/$dst" > "$tmp/diff" 2>&1; then
      echo "::error file=$dst::differs from rinf-routing-rules $ref; change it there and run scripts/sync-rules.sh <tag>" >&2
      head -40 "$tmp/diff" >&2
      status=1
    fi
  done
  [ "$status" = 0 ] && echo "vendored rules match rinf-routing-rules $ref ($commit)"
  exit "$status"
fi

ref="${1:?usage: scripts/sync-rules.sh <tag> | --check}"
commit="$(fetch "$ref" "$tmp/src")"
copy "$tmp/src" "$root"
printf '%s %s\n' "$ref" "$commit" > "$pin"
echo "rules from rinf-routing-rules $ref ($commit); review the diff and run the tests"
