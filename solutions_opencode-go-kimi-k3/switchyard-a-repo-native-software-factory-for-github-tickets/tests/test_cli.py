from __future__ import annotations

import json
import os
import subprocess
import unittest

from helpers import ROOT, make_fixture
from switchyard import AUTHOR, PRODUCED_AT


class CliTests(unittest.TestCase):
    def cli(self, fixture, *args):
        return subprocess.run(
            [str(ROOT / "bin" / "switchyard"), *args, "--repo", str(fixture.repo)],
            cwd=ROOT,
            env=fixture.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
            timeout=30,
        )

    def test_tick_without_install_exits_3_with_no_external_calls(self):
        fixture = make_fixture(self, install=False)
        before = len(fixture.read_gh()["calls"])
        result = self.cli(fixture, "tick")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("run switchyard kickoff", result.stderr)
        self.assertEqual(len(fixture.read_gh()["calls"]), before)
        self.assertFalse((fixture.repo / ".factory" / "state" / "switchyard.db").exists())

    def test_status_and_doctor_report_missing_install_and_signoff(self):
        fixture = make_fixture(self, install=False)
        status = self.cli(fixture, "status", "--json")
        self.assertEqual(status.returncode, 3)
        data = json.loads(status.stdout)
        self.assertFalse(data["install"]["valid"])
        doctor = self.cli(fixture, "doctor")
        self.assertEqual(doctor.returncode, 1)
        self.assertIn("install_manifest", doctor.stdout)
        self.assertIn(PRODUCED_AT, doctor.stdout)
        self.assertIn(AUTHOR, doctor.stdout)
        self.assertIn("FAILED", doctor.stdout)

    def test_version_signoff_and_real_install_status(self):
        fixture = make_fixture(self, install=True)
        version = self.cli(fixture, "version")
        self.assertEqual(version.returncode, 0)
        self.assertIn("switchyard 1.0.0", version.stdout)
        self.assertIn(PRODUCED_AT, version.stdout)
        self.assertIn(AUTHOR, version.stdout)
        direct = subprocess.run(
            [str(ROOT / "bin" / "switchyard"), "--version"], cwd=ROOT, env=fixture.env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=False,
        )
        self.assertEqual(direct.returncode, 0)
        self.assertIn(AUTHOR, direct.stdout)
        status = self.cli(fixture, "status", "--json")
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        data = json.loads(status.stdout)
        self.assertTrue(data["install"]["valid"])
        self.assertIn("max_concurrent_workstreams", data["budgets"])
        for key in ("tickets", "workstreams", "open_questions", "pending_events", "pending_wakeups", "leases", "running_runs"):
            self.assertIn(key, data)


if __name__ == "__main__":
    unittest.main()
