from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

from helpers import ROOT


class DemoTests(unittest.TestCase):
    def test_demo_is_deterministic_self_contained_and_has_real_evidence(self):
        with tempfile.TemporaryDirectory(prefix="switchyard-demo-test-") as tmp:
            root = Path(tmp)
            env = dict(os.environ)
            for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
                env.pop(key, None)

            def run_demo():
                cp = subprocess.run(
                    [str(ROOT / "bin" / "switchyard"), "demo", "--repo", str(root)],
                    cwd=ROOT,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=180,
                    shell=False,
                )
                self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)
                self.assertIn("DEMO_REPORT=.factory/demo/report.html", cp.stdout)
                self.assertIn("DEMO_PROJECT=.factory/demo/project", cp.stdout)
                return (root / ".factory" / "demo" / "report.html").read_bytes()

            first = run_demo()
            second = run_demo()
            self.assertEqual(hashlib.sha256(first).hexdigest(), hashlib.sha256(second).hexdigest())
            report = first.decode("utf-8")
            for token in ("src=", "href=http", "<link", "@import", "url(", "fetch("):
                self.assertNotIn(token, report)
            self.assertNotIn(str(root), report)
            for text in (
                "Produced 2026-12-25", "Kimi K3", "Declined kickoff", "#101", "#102", "#103",
                "capacity_exceeded", "contradictory_validation", "changes_requested", "gates_not_satisfied",
                "Use ISO 4217", "synchronized&quot;: true", "Concurrency evidence", "COMMENT",
            ):
                self.assertIn(text, report)
            project = root / ".factory" / "demo" / "project"
            origin = root / ".factory" / "demo" / "origin.git"
            self.assertTrue((project / ".factory" / "active").is_symlink())
            self.assertTrue((origin / "HEAD").exists())
            conn = sqlite3.connect(project / ".factory" / "state" / "switchyard.db")
            try:
                states = dict(conn.execute("SELECT id,state FROM workstreams WHERE ticket=101"))
                self.assertEqual(states["csv-writer"], "merged")
                self.assertEqual(states["docs"], "review_clean")
                self.assertTrue(conn.execute("SELECT 1 FROM plans WHERE reason='capacity_exceeded'").fetchone())
                self.assertTrue(conn.execute("SELECT 1 FROM gates WHERE reason='contradictory_validation'").fetchone())
            finally:
                conn.close()
            refs = subprocess.run(
                ["git", "ls-remote", "--heads", str(origin), "factory/*"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=False,
            )
            self.assertEqual(refs.returncode, 0, refs.stderr)
            self.assertIn("factory/ticket-101/csv-writer", refs.stdout)
            self.assertIn("factory/ticket-102/rounding", refs.stdout)


if __name__ == "__main__":
    unittest.main()
