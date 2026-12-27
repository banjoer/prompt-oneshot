from __future__ import annotations

import json
from pathlib import Path
import unittest

from helpers import add_ticket, make_fixture
from switchyard.adapters.git import GitError
from switchyard.engine.templates import post_pr_body, render_pr
from switchyard.engine.worktrees import (
    ensure_implementation_worktree,
    update_pr_body_for_workstream,
    validate_and_create_workstreams,
    verify_implementation_commit,
    worktree_path,
)


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture(self)
        self.rt = self.fixture.runtime()
        add_ticket(self.rt)

    def create(self, definitions):
        ok, error, _ = validate_and_create_workstreams(self.rt, 1, definitions)
        self.assertTrue(ok, error)

    def prepare(self, wsid="main"):
        ws = dict(self.rt.db.get_workstream(1, wsid))
        ok, error = ensure_implementation_worktree(self.rt, 1, ws)
        self.assertTrue(ok, error)
        ws = dict(self.rt.db.get_workstream(1, wsid))
        return ws, worktree_path(self.rt, ws)

    def commit(self, root: Path, rel: str, content: str, message: str):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        self.fixture.git("add", "--", rel, cwd=root)
        self.fixture.git("commit", "-m", message, cwd=root)
        return self.fixture.git("rev-parse", "HEAD", cwd=root).stdout.strip()

    def test_worktrees_and_branches_are_isolated_and_commits_verified(self):
        self.create([
            {"id": "one", "title": "One", "summary": "One", "depends_on": [], "acceptance_criteria": ["one"]},
            {"id": "two", "title": "Two", "summary": "Two", "depends_on": [], "acceptance_criteria": ["two"]},
        ])
        ws1, root1 = self.prepare("one")
        ws2, root2 = self.prepare("two")
        self.assertNotEqual(root1, root2)
        sha1 = self.commit(root1, "one.txt", "one\n", "one change")
        sha2 = self.commit(root2, "two.txt", "two\n", "two change")
        self.assertFalse((root2 / "one.txt").exists())
        self.assertFalse((root1 / "two.txt").exists())
        ok, reason, info = verify_implementation_commit(self.rt, 1, ws1, sha1, ["one.txt"])
        self.assertTrue(ok, reason)
        ok, reason, _ = verify_implementation_commit(self.rt, 1, ws1, sha1, ["two.txt"])
        self.assertFalse(ok)
        self.assertEqual(reason, "files_changed_mismatch")
        self.assertNotEqual(ws1["branch"], ws2["branch"])

    def test_protected_path_violation_and_reset_to_base(self):
        self.create([{"id": "main", "title": "Main", "summary": "Main", "depends_on": [], "acceptance_criteria": ["x"]}])
        ws, root = self.prepare()
        sha = self.commit(root, ".github/workflows/bad.yml", "bad: true\n", "protected")
        ok, reason, info = verify_implementation_commit(self.rt, 1, ws, sha, [".github/workflows/bad.yml"])
        self.assertFalse(ok)
        self.assertEqual(reason, "protected_path_violation")
        from switchyard.engine.worktrees import reset_worktree_to_accepted
        reset_worktree_to_accepted(self.rt, ws)
        self.assertEqual(self.fixture.git("rev-parse", "HEAD", cwd=root).stdout.strip(), ws["base_sha"])
        self.assertFalse((root / ".github/workflows/bad.yml").exists())

    def test_rework_reuses_original_base_and_worktree(self):
        self.create([{"id": "main", "title": "Main", "summary": "Main", "depends_on": [], "acceptance_criteria": ["x"]}])
        ws, root = self.prepare()
        original_base = ws["base_sha"]
        first = self.commit(root, "feature.txt", "one\n", "first")
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET candidate_sha=?,state='rework_needed' WHERE ticket=1 AND id='main'", (first,))
        (root / "dirty.txt").write_text("discard", encoding="utf-8")
        rework = dict(self.rt.db.get_workstream(1, "main"))
        ok, error = ensure_implementation_worktree(self.rt, 1, rework)
        self.assertTrue(ok, error)
        self.assertEqual(worktree_path(self.rt, rework), root)
        self.assertEqual(rework["base_sha"], original_base)
        self.assertFalse((root / "dirty.txt").exists())
        second = self.commit(root, "feature.txt", "two\n", "second")
        ok, reason, _ = verify_implementation_commit(self.rt, 1, rework, second, ["feature.txt"])
        self.assertTrue(ok, reason)

    def test_first_dispatch_fetches_fresh_origin_tip(self):
        self.create([{"id": "main", "title": "Main", "summary": "Main", "depends_on": [], "acceptance_criteria": ["x"]}])
        # Test setup advances main and the bare origin before the first dispatch.
        (self.fixture.repo / "prerequisite.txt").write_text("merged prerequisite\n", encoding="utf-8")
        self.fixture.git("add", "prerequisite.txt")
        self.fixture.git("commit", "-m", "Merged prerequisite")
        expected = self.fixture.git("rev-parse", "HEAD").stdout.strip()
        self.fixture.git("push", "origin", "main")
        ws, root = self.prepare()
        self.assertEqual(ws["base_sha"], expected)
        self.assertEqual((root / "prerequisite.txt").read_text(), "merged prerequisite\n")

    def test_push_guard_refuses_base_branch_and_non_factory_refs(self):
        origin_main = self.fixture.git("rev-parse", "refs/heads/main", cwd=self.fixture.origin).stdout.strip()
        for branch in ("main", "feature/unmanaged", "factory/ticket-1/../bad"):
            with self.subTest(branch=branch), self.assertRaises(GitError):
                self.rt.git.push_branch("origin", branch)
        self.assertEqual(self.fixture.git("rev-parse", "refs/heads/main", cwd=self.fixture.origin).stdout.strip(), origin_main)

    def test_pr_create_update_reuses_one_remote_pr(self):
        self.create([{"id": "main", "title": "Main", "summary": "Main", "depends_on": [], "acceptance_criteria": ["x"]}])
        ws, root = self.prepare()
        sha = self.commit(root, "feature.txt", "feature\n", "feature")
        with self.rt.db.tx() as conn:
            conn.execute("UPDATE workstreams SET candidate_sha=?,state='commit_ready' WHERE ticket=1 AND id='main'", (sha,))
        self.rt.git.push_branch("origin", ws["branch"])
        number1 = update_pr_body_for_workstream(self.rt, 1, "main")
        number2 = update_pr_body_for_workstream(self.rt, 1, "main")
        self.assertIsNotNone(number1)
        self.assertEqual(number1, number2)
        state = self.fixture.read_gh()
        pulls = [p for p in state["pulls"].values() if p["headRefName"] == ws["branch"]]
        self.assertEqual(len(pulls), 1)
        self.assertIn("<!-- switchyard:pr:ticket-1:main -->", pulls[0]["body"])

    def test_workstream_graph_rejects_cycles_duplicates_and_unknown_dependencies(self):
        invalid_sets = [
            [
                {"id": "a", "title": "A", "summary": "A", "depends_on": ["b"], "acceptance_criteria": []},
                {"id": "b", "title": "B", "summary": "B", "depends_on": ["a"], "acceptance_criteria": []},
            ],
            [{"id": "a", "title": "A", "summary": "A", "depends_on": ["missing"], "acceptance_criteria": []}],
            [
                {"id": "a", "title": "A", "summary": "A", "depends_on": [], "acceptance_criteria": []},
                {"id": "a", "title": "A2", "summary": "A2", "depends_on": [], "acceptance_criteria": []},
            ],
        ]
        for definitions in invalid_sets:
            with self.subTest(definitions=definitions):
                fixture = make_fixture(self)
                rt = fixture.runtime()
                add_ticket(rt)
                ok, error, _ = validate_and_create_workstreams(rt, 1, definitions)
                self.assertFalse(ok)
                self.assertTrue(error)


if __name__ == "__main__":
    unittest.main()
