"""Writes the licences of every Python package installed next to the planner (#421), for the
planner image's /app/THIRD_PARTY_LICENSES.txt:

    python scripts/third_party_python.py > THIRD_PARTY_LICENSES.txt

Reads only the installed packages' own metadata and licence files, so it needs nothing else.
"""

import re
import sys
from importlib import metadata

OWN = {"rinf-routing-planner"}
LICENCE_FILE = re.compile(r"(^|/)(licen[cs]e|copying|notice|authors)[^/]*$", re.I)


def _name(dist: metadata.Distribution) -> str:
    return dist.metadata["Name"] or "?"


def _licence(dist: metadata.Distribution) -> str:
    m = dist.metadata
    expr = m.get("License-Expression")
    if expr:
        return expr
    text = (m.get("License") or "").strip()
    if text and "\n" not in text and len(text) < 100:
        return text
    found = [c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
    return "; ".join(found) or ("see the licence text below" if text else "not stated")


def _texts(dist: metadata.Distribution) -> list[tuple[str, str]]:
    out = []
    for f in dist.files or []:
        if LICENCE_FILE.search(str(f)):
            try:
                out.append((str(f), f.locate().read_text(encoding="utf-8", errors="replace")))
            except OSError:
                continue
    if not out and "\n" in (dist.metadata.get("License") or ""):
        out.append(("License (package metadata)", dist.metadata["License"]))
    return out


def main() -> None:
    dists = sorted(
        {_name(d).lower(): d for d in metadata.distributions() if _name(d).lower() not in OWN}.values(),
        key=lambda d: _name(d).lower(),
    )
    w = sys.stdout.write
    w("Third-party software in the RINF Routing planner image\n")
    w("Python packages, with their licences as each package states them.\n\n")
    for d in dists:
        w(f"{'=' * 78}\n{_name(d)} {d.version}\nLicence: {_licence(d)}\n")
        home = d.metadata.get("Home-page") or next(
            (u.split(",", 1)[1].strip() for u in d.metadata.get_all("Project-URL") or [] if "," in u), ""
        )
        if home:
            w(f"Source: {home}\n")
        for path, text in _texts(d):
            w(f"\n--- {path}\n{text.rstrip()}\n")
        w("\n")


if __name__ == "__main__":
    main()
