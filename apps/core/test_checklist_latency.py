"""Checklist 2027-01-02: p50/p95/p99 per route from the JSON request log (scripts/latency_report.py)."""

import importlib.util
import io
import json
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

spec = importlib.util.spec_from_file_location("latency", Path(settings.BASE_DIR) / "scripts" / "latency_report.py")
lr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lr)


def line(route: str, ms: float, status: int = 200) -> str:
    return json.dumps({"msg": "request", "method": "GET", "route": route, "status": status, "ms": ms})


class LatencyReportTests(SimpleTestCase):
    def test_percentiles(self):
        values = [float(v) for v in range(1, 101)]
        self.assertEqual([lr.percentile(values, p) for p in (50, 95, 99)], [50, 95, 99])

    def test_report_per_route_sorted_by_p95_with_5xx(self):
        lines = [line("/api/v1/members/", float(ms)) for ms in range(1, 21)]
        lines += [line("/api/v1/dashboard/", 700.0 + i, 500 if i == 0 else 200) for i in range(10)]
        lines += ["not json", json.dumps({"msg": "other", "ms": 1}), ""]
        rows = lr.report(lines)
        self.assertEqual([r.route for r in rows], ["GET /api/v1/dashboard/", "GET /api/v1/members/"])
        self.assertEqual((rows[0].errors, rows[0].p95), (1, 709.0))

    def test_budget_sets_the_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "fitnexus.log"
            log.write_text("\n".join(line("/login/", 50.0 * i) for i in range(1, 21)))
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(lr.main([str(log)]), 0)
                self.assertEqual(lr.main([str(log), "--budget-ms", "500"]), 1)
            self.assertIn("OVER BUDGET", out.getvalue())
