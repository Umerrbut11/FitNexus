r"""How fast is the API? p50 / p95 / p99 response time per route, from the JSON request log.

FitNexus writes one JSON line per request (apps/core/observability.py: method, route, status,
ms) to logs/fitnexus.log (and the console outside dev). Then:

    python scripts\latency_report.py logs\fitnexus.log
    python scripts\latency_report.py logs\fitnexus.log --budget-ms 800   # exit 1 if a p95 is slower

p95 = 95 % of requests were at least this fast: a slow moment, which an average hides.
The route is the URL pattern (members/<uuid:pk>/), so every member's page counts as one route.
"""

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_UUID = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=/|$)"
)
_NUMBER = re.compile(r"/\d+(?=/|$)")


@dataclass(frozen=True)
class Row:
    route: str
    count: int
    errors: int
    p50: float
    p95: float
    p99: float
    max: float


def percentile(values: list[float], pct: float) -> float:
    """Nearest rank: the smallest value that at least pct % of the values are at or below."""
    ordered = sorted(values)
    return ordered[max(1, math.ceil(pct / 100 * len(ordered))) - 1]


def route_of(path: str) -> str:
    return _NUMBER.sub("/{id}", _UUID.sub("/{id}", path))


def report(lines: Iterable[str]) -> list[Row]:
    times: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    for raw in lines:
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("msg") != "request" or "ms" not in rec:
            continue
        key = f"{rec.get('method', '?')} {route_of(str(rec.get('route') or rec.get('path', '?')))}"
        times[key].append(float(rec["ms"]))
        if int(rec.get("status") or 0) >= 500:
            errors[key] += 1
    rows = [
        Row(k, len(v), errors[k], *(percentile(v, p) for p in (50, 95, 99)), max(v))
        for k, v in times.items()
    ]
    return sorted(rows, key=lambda r: (-r.p95, r.route))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="p50/p95/p99 response time per API route")
    ap.add_argument("log", type=Path, nargs="+", help="file(s) with the API's JSON log lines")
    ap.add_argument("--budget-ms", type=float, help="exit 1 if any route's p95 is above this")
    args = ap.parse_args(argv)
    lines: list[str] = []
    for path in args.log:
        lines += path.read_text(encoding="utf-8", errors="replace").splitlines()
    rows = report(lines)
    if not rows:
        print("no request lines found")
        return 0
    w = max(len(r.route) for r in rows)
    heads = "  ".join(f"{h:>7}" for h in ("p50", "p95", "p99", "max"))
    print(f"{'route':<{w}}  {'n':>6}  {'5xx':>4}  {heads}  (ms)")
    for r in rows:
        print(
            f"{r.route:<{w}}  {r.count:>6}  {r.errors:>4}  "
            f"{r.p50:>7.0f}  {r.p95:>7.0f}  {r.p99:>7.0f}  {r.max:>7.0f}"
        )
    if args.budget_ms is None:
        return 0
    slow = [r for r in rows if r.p95 > args.budget_ms]
    for r in slow:
        print(f"OVER BUDGET: {r.route} p95 {r.p95:.0f} ms > {args.budget_ms:.0f} ms")
    return 1 if slow else 0


if __name__ == "__main__":
    sys.exit(main())
