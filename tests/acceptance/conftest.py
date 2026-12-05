import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def pytest_terminal_summary(terminalreporter):
    """The timed scenarios' times, so the job log shows them whether or not a budget failed: the
    untimed warm-up (cold), the request at the runner (warm), the same request timed on the server
    (server, with RR_SERVER_TIME_CMD), the planner's own
    timings_ms.total and the answer's size. Information only."""
    rows = []
    for reports in terminalreporter.stats.values():
        for rep in reports:
            props = dict(getattr(rep, "user_properties", []) or [])
            if getattr(rep, "when", None) == "call" and "cold_seconds" in props:
                rows.append((rep.nodeid.split("[", 1)[-1].rstrip("]"), props))
    if rows:
        terminalreporter.section("timings in s (the budget gates on server, else on warm)")
        terminalreporter.write_line(
            f"{'cold':>7} {'warm':>7} {'server':>7} {'planner':>8} {'kB':>7}  scenario"
        )
        for name, p in sorted(rows, key=lambda r: r[0]):
            terminalreporter.write_line(
                f"{p['cold_seconds']:>7} {p.get('warm_seconds', '-'):>7} {p.get('server_seconds', '-'):>7} "
                f"{p.get('planner_seconds', '-'):>8} {p.get('response_kb', '-'):>7}  {name}"
            )
