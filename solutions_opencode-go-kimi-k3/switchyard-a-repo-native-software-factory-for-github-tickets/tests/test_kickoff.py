from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import unittest

from helpers import FIXED_CLOCK, install_fixture, make_fixture, write_json
from switchyard.config import AGENT_NAMES, TEMPLATE_NAMES, verify_install
from switchyard.engine.orchestrator import tick
from switchyard.forms import MANDATORY_KEYS
from switchyard.kickoff import run_kickoff


def invoke(test, fixture, answers=None, final="install"):
    script = dict(fixture.answers)
    if answers:
        script.update(answers)
    script["final_confirm"] = final
    path = fixture.root / f"ui-{len(list(fixture.root.glob('ui-*.json')))}.json"
    write_json(path, script)
    output = io.StringIO()
    rc = run_kickoff(fixture.repo, ui_script=path, env=fixture.env, out=output, err=output)
    return rc, output.getvalue()


def generation_snapshot(repo: Path):
    active = repo / ".factory" / "active"
    target = active.resolve()
    files = {}
    for path in sorted(target.rglob("*")):
        if path.is_file():
            files[str(path.relative_to(target))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return os.readlink(active), files


class KickoffTests(unittest.TestCase):
    def test_declined_interview_creates_no_install_generation_or_state(self):
        fixture = make_fixture(self, install=False)
        rc, output = invoke(self, fixture, {"autonomy_policy": {"action": "decline"}})
        self.assertEqual(rc, 10, output)
        self.assertFalse((fixture.repo / ".factory" / "active").exists())
        self.assertFalse((fixture.repo / ".factory" / "state" / "switchyard.db").exists())
        generations = fixture.repo / ".factory" / "generations"
        self.assertFalse(generations.exists() and any(generations.iterdir()))
        self.assertIn("autonomy_policy", output)

    def test_missing_cancelled_and_invalid_answers_do_not_install(self):
        for override in (
            {"reply_prefix": {"action": "cancel"}},
            {"base_branch": "does-not-exist"},
            {"max_concurrent_workstreams": 99},
        ):
            with self.subTest(override=override):
                fixture = make_fixture(self, install=False)
                script = dict(fixture.answers)
                if "reply_prefix" in override:
                    del script["validation_commands"]
                script.update(override)
                rc, output = invoke(self, fixture, script)
                self.assertEqual(rc, 10, output)
                self.assertFalse(verify_install(fixture.repo).valid)

    def test_success_installs_exact_agents_templates_and_hash_chain(self):
        fixture = make_fixture(self, install=False)
        rc, output = invoke(self, fixture)
        self.assertEqual(rc, 0, output)
        status = verify_install(fixture.repo)
        self.assertTrue(status.valid, status.reason)
        target = status.generation_path
        self.assertEqual(sorted(p.stem for p in (target / "agents").glob("*.md")), sorted(AGENT_NAMES))
        self.assertEqual(sorted(p.stem for p in (target / "templates").glob("*.md")), sorted(TEMPLATE_NAMES))
        manifest = json.loads((target / "manifest.json").read_text())
        self.assertEqual(manifest["generation_id"], status.generation_id)
        self.assertEqual(manifest["kickoff_session_id"], manifest["kickoff_session_id"])
        for rel, digest in manifest["files"].items():
            self.assertEqual(hashlib.sha256((target / rel).read_bytes()).hexdigest(), digest)
        self.assertTrue((repo_link := fixture.repo / ".factory" / "active").is_symlink())
        self.assertIn("gated-auto", output)

    def test_reinstall_always_interviews_and_autonomy_has_no_default(self):
        fixture = make_fixture(self, install=True)
        transcript_path = Path(fixture.env["FAKE_ACP_TRANSCRIPT_FILE"])
        transcript_path.write_text("")
        rc, _ = invoke(self, fixture, final="decline")
        self.assertEqual(rc, 10)
        entries = [json.loads(line) for line in transcript_path.read_text().splitlines()]
        forms = [e for e in entries if e.get("event") == "elicitation"]
        self.assertEqual([e["key"] for e in forms], MANDATORY_KEYS)
        autonomy = next(e for e in forms if e["key"] == "autonomy_policy")
        prop = autonomy["schema"]["properties"]["autonomy_policy"]
        self.assertNotIn("default", prop)
        self.assertNotIn("prefill", prop)
        sessions = {e["session"] for e in forms}
        self.assertEqual(len(sessions), 1)
        # Existing config alone can never satisfy the interview: final decline leaves it byte-identical.
        self.assertTrue(verify_install(fixture.repo).valid)

    def test_final_confirm_decline_preserves_old_install_bytes_and_staging_cleanup(self):
        fixture = make_fixture(self, install=True)
        rt = fixture.runtime()  # initialize state, then snapshot it too
        db = rt.db.path
        db_hash = hashlib.sha256(db.read_bytes()).hexdigest()
        before = generation_snapshot(fixture.repo)
        rc, _ = invoke(self, fixture, final="not-install")
        self.assertEqual(rc, 10)
        self.assertEqual(generation_snapshot(fixture.repo), before)
        self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(), db_hash)
        self.assertEqual(list((fixture.repo / ".factory" / "tmp").glob("staging-*")), [])

    def test_new_generation_never_mutates_old_generation(self):
        fixture = make_fixture(self, install=True)
        before_link, before_files = generation_snapshot(fixture.repo)
        fixture.set_clock("2026-01-14T10:01:00Z")
        rc, _ = invoke(self, fixture, {"reply_prefix": "/factory"})
        self.assertEqual(rc, 0)
        after_link, _ = generation_snapshot(fixture.repo)
        self.assertNotEqual(before_link, after_link)
        old_target = fixture.repo / ".factory" / before_link
        old_hashes = {
            str(path.relative_to(old_target)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in old_target.rglob("*") if path.is_file()
        }
        self.assertEqual(old_hashes, before_files)
        self.assertEqual(verify_install(fixture.repo).config["reply_prefix"], "/factory")

    def test_autonomy_default_and_prefill_are_stripped_before_ui_validation(self):
        fixture = make_fixture(self, install=False, scenario={"kickoff_autonomy_prefill": True})
        rc, output = invoke(self, fixture)
        self.assertEqual(rc, 0, output)
        # The accepted answer, not the adversarial prefill, determines installed policy.
        self.assertEqual(verify_install(fixture.repo).config["autonomy_policy"], "gated-auto")

    def test_secret_form_is_rejected_and_never_accepted_as_an_answer(self):
        fixture = make_fixture(self, install=False, scenario={"kickoff_secret_form": True})
        rc, _ = invoke(self, fixture)
        self.assertEqual(rc, 0)
        transcript = Path(fixture.env["FAKE_ACP_TRANSCRIPT_FILE"]).read_text()
        entries = [json.loads(line) for line in transcript.splitlines()]
        secret_response = next(e for e in entries if e.get("event") == "response" and e.get("key") == "api_key")
        self.assertEqual(secret_response["error"]["code"], -32602)
        config = verify_install(fixture.repo).config
        self.assertNotIn("api_key", json.dumps(config))

    def test_tampered_install_fails_closed_before_external_calls(self):
        fixture = make_fixture(self, install=True)
        target = (fixture.repo / ".factory" / "active").resolve()
        (target / "agents" / "orchestrator.md").write_text("hand edited", encoding="utf-8")
        calls_before = len(fixture.read_gh().get("calls", []))
        output = io.StringIO()
        rc = tick(fixture.repo, env=fixture.env, out=output, err=output)
        self.assertEqual(rc, 3)
        self.assertIn("run switchyard kickoff", output.getvalue())
        self.assertEqual(len(fixture.read_gh().get("calls", [])), calls_before)
        self.assertFalse(verify_install(fixture.repo).valid)


if __name__ == "__main__":
    unittest.main()
