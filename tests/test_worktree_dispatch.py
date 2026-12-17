"""Exercise failure handling with real Git and a deterministic Codex stand-in."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_launchers import ROOT, find_bash


STUB = """\
import os
from pathlib import Path
import subprocess
import sys

args = sys.argv[1:]
worktree = Path(args[args.index('--cd') + 1])
target = Path(os.environ['WORKTREE_TEST_TARGET'])
mode = os.environ['WORKTREE_TEST_MODE']
sys.stdin.read()

def git(path, *args, check=True):
    return subprocess.run(['git', '-C', str(path), *args], check=check)

if mode == 'empty-commit':
    git(worktree, 'commit', '--allow-empty', '-m', 'Empty test commit')
    sys.exit(0)

if mode == 'conflict':
    (worktree / 'seed.txt').write_text('writer content\\n', encoding='utf-8')
    (worktree / 'ignored.txt').write_text('preserve ignored output', encoding='utf-8')
    (target / 'seed.txt').write_text('target content\\n', encoding='utf-8')
    git(target, 'commit', '-am', 'Conflicting target change')
else:
    (worktree / 'output.txt').write_text('preserve writer output', encoding='utf-8')

if mode == 'child-failure':
    sys.exit(73)

git(worktree, 'add', '--', 'seed.txt' if mode == 'conflict' else 'output.txt')
result = git(worktree, 'commit', '-m', 'Test writer commit', check=False)
if mode == 'commit-failure':
    assert result.returncode != 0
    print(f'Actual git commit exit {result.returncode}; model returned success')
    sys.exit(0)
result.check_returncode()
if mode == 'dirty':
    (worktree / 'extra.txt').write_text('uncommitted output', encoding='utf-8')
if mode == 'cleanup-failure':
    git(target, 'worktree', 'lock', str(worktree))
"""


@unittest.skipUnless(find_bash() and shutil.which("git"), "Bash and Git required")
class WorktreeDispatchTests(unittest.TestCase):
    def setUp(self):
        if evidence_dir := os.environ.get("STATSCLAW_TEST_ARTIFACTS"):
            self.root = Path(tempfile.mkdtemp(prefix="statsclaw git ", dir=evidence_dir)).resolve()
            print(f"{self._testMethodName}: {self.root}", flush=True)
        else:
            temporary = tempfile.TemporaryDirectory(prefix="statsclaw git ")
            self.addCleanup(temporary.cleanup)
            self.root = Path(temporary.name).resolve()
        self.target = self.root / "target repo"
        self.run_dir = self.root / "REQUEST-1"
        self.worktree = self.root / "data" / "worktrees" / "builder-REQUEST-1"
        home = self.root / "codex home"
        stub_bin = self.root / "bin"
        for path in (self.target, self.run_dir, home, stub_bin):
            path.mkdir()
        stub = stub_bin / "codex"
        stub.write_bytes(b'#!/usr/bin/env bash\nexec "$WORKTREE_TEST_PY" -B "$WORKTREE_TEST_STUB" "$@"\n')
        stub.chmod(0o755)
        stub_py = stub_bin / "codex.py"
        stub_py.write_text(STUB, encoding="utf-8")
        shutil.copyfile(ROOT / "codex-config.example.toml", home / "statsclaw-builder-v2.config.toml")
        self.environment = {
            key: value for key, value in os.environ.items()
            if not key.startswith("GIT_") and key not in ("BASH_ENV", "ENV")
        }
        self.environment.update({
            "PATH": str(stub_bin) + os.pathsep + self.environment["PATH"],
            "CODEX_HOME": home.as_posix(),
            "STATSCLAW_CODEX_ROOT": ROOT.as_posix(),
            "STATSCLAW_CODEX_DATA": (self.root / "data").as_posix(),
            "WORKTREE_TEST_PY": Path(sys.executable).as_posix(),
            "WORKTREE_TEST_STUB": stub_py.as_posix(),
            "WORKTREE_TEST_TARGET": self.target.as_posix(),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": (self.root / "empty.gitconfig").as_posix(),
        })
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Isolated Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        (self.target / ".gitignore").write_bytes(b"ignored.txt\n")
        (self.target / "seed.txt").write_bytes(b"seed\n")
        self.git("add", "--", ".gitignore", "seed.txt")
        self.git("commit", "-m", "Test seed")
        self.base = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("remote"), "")

    def git(self, *args, path=None):
        return subprocess.check_output(
            ["git", "-C", str(path or self.target), *args], env=self.environment,
            encoding="utf-8", stderr=subprocess.STDOUT,
        ).strip()

    def dispatch(self, mode):
        return subprocess.run(
            [find_bash(), "--noprofile", "--norc", (ROOT / "scripts/dispatch.sh").as_posix(),
             "builder", self.run_dir.as_posix(), "--target-repo", self.target.as_posix()],
            cwd=self.root, env=self.environment | {"WORKTREE_TEST_MODE": mode},
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
        )

    def log(self):
        (path,) = self.run_dir.glob(".dispatch-builder.*")
        return path.read_text(encoding="utf-8")

    def test_commit_failure_followed_by_success_exit_preserves_staged_files(self):
        hook = self.target / ".git/hooks/pre-commit"
        hook.write_bytes(b"#!/bin/sh\necho test-hook-rejected >&2\nexit 1\n")
        hook.chmod(0o755)
        result = self.dispatch("commit-failure")
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertIn("teammate committed no new changes", self.log())
        self.assertIn("test-hook-rejected", self.log())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain", path=self.worktree), "A  output.txt")
        self.assertEqual((self.worktree / "output.txt").read_text(), "preserve writer output")
        retry = self.dispatch("clean")
        self.assertEqual(retry.returncode, 5, retry.stderr)
        self.assertIn("existing worktree retained", retry.stderr)
        self.assertEqual(self.git("status", "--porcelain", path=self.worktree), "A  output.txt")

    def test_conflict_preserves_commit_and_ignored_file_and_aborts_merge(self):
        result = self.dispatch("conflict")
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertIn("CONFLICT", self.log())
        self.assertIn("merge-back failed", self.log())
        self.assertEqual((self.target / "seed.txt").read_text(), "target content\n")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse((self.target / ".git/MERGE_HEAD").exists())
        self.assertEqual((self.worktree / "seed.txt").read_text(), "writer content\n")
        self.assertEqual((self.worktree / "ignored.txt").read_text(), "preserve ignored output")
        self.assertNotEqual(self.git("rev-parse", "HEAD", path=self.worktree), self.base)

    def test_exact_child_error_and_untracked_output_survive(self):
        result = self.dispatch("child-failure")
        self.assertEqual(result.returncode, 73, result.stderr)
        self.assertIn("codex exec failed (exit 73)", self.log())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain", path=self.worktree), "?? output.txt")

    def test_incomplete_commit_keeps_extra_files_and_does_not_merge(self):
        result = self.dispatch("dirty")
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertIn("has uncommitted changes", self.log())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual((self.worktree / "extra.txt").read_text(), "uncommitted output")

    def test_empty_commit_is_not_integrated_or_cleaned_up(self):
        result = self.dispatch("empty-commit")
        self.assertEqual(result.returncode, 5, result.stderr)
        self.assertIn("commits contain no net file changes", self.log())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertNotEqual(self.git("rev-parse", "HEAD", path=self.worktree), self.base)

    def test_cleanup_failure_does_not_change_success(self):
        result = self.dispatch("cleanup-failure")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.target / "output.txt").read_text(), "preserve writer output")
        self.assertTrue(self.worktree.is_dir())
        self.assertIn("cleanup failed while removing", self.log())

    def test_clean_merge_removes_writer_checkout(self):
        result = self.dispatch("clean")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.target / "output.txt").read_text(), "preserve writer output")
        self.assertFalse(self.worktree.exists())
        self.assertEqual(self.git("branch", "--list", "statsclaw/*"), "")
        self.assertIn("integrated ", self.log())


if __name__ == "__main__":
    unittest.main()
