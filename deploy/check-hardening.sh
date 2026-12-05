#!/usr/bin/env bash
# Checks a running stack's public face (#393): security headers, refused paths and parameters,
# the body limit and nginx's per-address rate limit. Usage:
#   deploy/check-hardening.sh [URL] [--no-rate-limit]
# URL defaults to http://127.0.0.1:8090. --no-rate-limit skips the rate check, for a stack that
# raises RR_NGINX_API_RATE (fixture, staging). Exits 1 on the first failure.
set -euo pipefail
URL="${1:-http://127.0.0.1:8090}"
RATE=1
[ "${2:-}" = "--no-rate-limit" ] && RATE=0
fail() { echo "FAIL: $*"; exit 1; }
ok() { echo "ok: $*"; }

headers=$(curl -fsS -D - -o /dev/null "$URL/")
need() { grep -qi "^$1:" <<<"$headers" || fail "header $1 missing on /"; ok "$1"; }
need Content-Security-Policy
need X-Content-Type-Options
need Referrer-Policy
need Permissions-Policy
grep -qi "frame-ancestors 'none'" <<<"$headers" || fail "CSP has no frame-ancestors 'none'"; ok "frame-ancestors"
grep -qi "^Server: nginx/" <<<"$headers" && fail "nginx version shown"; ok "no server version"
a=$(curl -fsS -D - -o /dev/null "$URL/assets/" 2>/dev/null || true)
[ -z "$a" ] || grep -qi "^Content-Security-Policy:" <<<"$a" || fail "/assets/ lost the headers"
# HSTS only over TLS: sent when a TLS proxy in front says so, not over plain HTTP
grep -qi "^Strict-Transport-Security:" <<<"$headers" && fail "HSTS sent over plain HTTP"
curl -fsS -D - -o /dev/null -H "X-Forwarded-Proto: https" "$URL/" | grep -qi "^Strict-Transport-Security: max-age" \
  || fail "no HSTS behind TLS"; ok "HSTS behind TLS only"

code() { curl -s -o /dev/null -w "%{http_code}" "$@"; }
# Only TripleTrail's read-only map API is public; SPARQL, updates and the app's own datasets are not
for p in /tt/prod/sparql /tt/prod/query /tt/prod/update /tt/net-prod/tiles/x /tt/routing/query /tt/atlas/query '/tt/$/datasets'; do
  c=$(code "$URL$p"); [ "$c" = 404 ] || [ "$c" = 403 ] || fail "$p answers $c"
done; ok "SPARQL and private datasets refused"
c=$(code -X POST "$URL/tt/prod/ogc/collections"); [ "$c" = 403 ] || fail "POST on the map API answers $c"; ok "map API read only"
c=$(code "$URL/tt/prod/ogc/collections?timeout=1800"); [ "$c" = 400 ] || fail "public timeout answers $c"; ok "public timeout refused"
c=$(head -c 1100000 /dev/zero | tr '\0' a | code -X POST -H "Content-Type: application/json" --data-binary @- "$URL/api/journeys")
[ "$c" = 413 ] || fail "a 1.1 MB post answers $c"; ok "body limit"

if [ "$RATE" = 1 ]; then
  codes=$( (seq 1 60 | xargs -P 30 -I{} curl -s -m 10 -o /dev/null -w "%{http_code}\n" "$URL/api/meta" || true) | sort | uniq -c)
  grep -q " 429$" <<<"$codes" || fail "60 quick API requests were never limited: $codes"; ok "API rate limit ($(tr '\n' ' ' <<<"$codes"))"
fi
echo "all checks passed"
