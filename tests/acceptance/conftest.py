import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def pytest_terminal_summary(terminalreporter):
    """List the untimed warm-up (cold) times so the job log shows them without failing."""
    rows = []
    for reports in terminalreporter.stats.values():
        for rep in reports:
            props = dict(getattr(rep, "user_properties", []) or [])
            if getattr(rep, "when", None) == "call" and "cold_seconds" in props:
                rows.append((rep.nodeid.split("[", 1)[-1].rstrip("]"), props["cold_seconds"]))
    if rows:
        terminalreporter.section("cold first request (information, not a failure)")
        for name, secs in sorted(rows):
            terminalreporter.write_line(f"{secs:>8} s  {name}")
