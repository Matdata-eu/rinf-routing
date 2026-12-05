"""The web container's security headers (#393): the Content-Security-Policy allows the inline
script of index.html by its hash, so a change to that script must update the policy."""

import base64
import hashlib
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"


def _policy() -> str:
    text = (WEB / "security-headers.conf").read_text()
    m = re.search(r'add_header Content-Security-Policy "([^"]+)" always;', text)
    assert m, "security-headers.conf has no Content-Security-Policy"
    return m.group(1)


def test_every_inline_script_of_index_html_is_allowed_by_its_hash():
    html = (WEB / "index.html").read_text()
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert scripts, "index.html has no inline script: drop its hash from the policy"
    policy = _policy()
    for body in scripts:
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"'sha256-{digest}'" in policy, f"update the policy's script hash to sha256-{digest}"


def test_the_policy_keeps_its_safety_parts():
    policy = _policy()
    for part in ("default-src 'self'", "object-src 'none'", "frame-ancestors 'none'", "base-uri 'self'"):
        assert part in policy
    assert "'unsafe-eval'" not in policy
    assert "'unsafe-inline'" not in policy.split("script-src", 1)[1].split(";", 1)[0]


def test_every_location_that_adds_headers_includes_them_again():
    # nginx drops the server's add_header in a location with an add_header of its own
    conf = (WEB / "nginx.conf").read_text()
    for block in re.findall(r"location [^{]+\{(.*?)\n    \}", conf, re.S):
        if "add_header" in block:
            assert "include /etc/nginx/snippets/security-headers" in block
