"""Offline integration tests for installers and dispatch, Python 3.11+."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CodexCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.codex = self.home / ".codex"
        self.codex.mkdir()
        self.config = self.codex / "config.toml"
        self.root = self.home / "plugin"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(".git", ".repos", "__pycache__"))
        self.env = dict(os.environ, HOME=str(self.home), CODEX_HOME=str(self.codex),
                        STATSCLAW_CODEX_ROOT=str(self.root), STATSCLAW_CODEX_DATA=str(self.home / "data"),
                        PATH=f"{self.home}:{os.environ['PATH']}", GIT_CONFIG_NOSYSTEM="1")

    def cmd(self, *args, check=True):
        return subprocess.run(args, cwd=self.home, env=self.env, capture_output=True,
                              text=True, check=check, timeout=20)

    def test_install_twice_and_uninstall(self):
        self.config.write_text('model = "local"\n')
        self.cmd("bash", "plugin/install.sh", "--no-shell-hook")
        self.assertEqual(self.config.read_text(), 'model = "local"\n')
        defaults = tomllib.loads((ROOT / "codex-config.example.toml").read_text())["profiles"]
        self.assertEqual(len(defaults), 9)
        for role, values in defaults.items():
            self.assertEqual(tomllib.loads((self.codex / f"{role}.config.toml").read_text()), values)
        custom = self.codex / "statsclaw-reviewer.config.toml"
        custom.write_text('sandbox_mode = "read-only"\n# custom\n')
        self.cmd("bash", "plugin/install.sh", "--no-shell-hook")
        self.cmd("bash", "plugin/uninstall.sh")
        self.assertEqual(list(self.codex.glob("statsclaw-*.config.toml")), [custom])
        self.assertIn("# custom", custom.read_text())
        self.assertEqual(self.config.read_text(), 'model = "local"\n')

    def test_legacy_config(self):
        template = (ROOT / "codex-config.example.toml").read_text()
        old = "# --- StatsClaw-Codex profiles (added by install.sh) ---\n" + template[template.index("# ==== StatsClaw-Codex profiles"):]
        before, after = 'model = "local"\n', '\n[other]\nkeep = true\n'
        self.config.write_text(before + old + after)
        self.cmd("bash", "plugin/install.sh", "--no-shell-hook")
        self.assertEqual(self.config.read_text(), before + after)
        backup, = self.codex.glob("config.toml.before-statsclaw-*.bak")
        self.assertEqual(backup.read_text(), before + old + after)
        custom = old.replace('approval_policy = "never"', 'approval_policy = "on-request"')
        self.config.write_text(custom)
        result = self.cmd("bash", "plugin/install.sh", "--no-shell-hook", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.config.read_text(), custom)

    def test_loop(self):
        stub = self.home / "codex"
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/args"\necho LOOP:STOP\n')
        stub.chmod(0o700)
        script = self.root / "scripts/loop.sh"
        script.write_text(script.read_text().replace("/tmp/statsclaw-loop-last.log", '"$HOME/last.log"'))
        self.cmd("bash", script, "1m", "test prompt")
        self.assertEqual((self.home / "args").read_text().splitlines(),
                         ["exec", "--profile", "statsclaw-leader", "test prompt"])

    def test_dispatch(self):
        # Stub only the model call. Worktree creation, commits, merge and cleanup are real.
        stub = self.home / "codex"
        stub.write_text("""#!/usr/bin/env bash
set -eu
printf '%s\\n' "$@" > "$HOME/args"
[[ $1 == exec && $2 == --profile && $4 == --cd ]]
cd "$5"
if [[ $3 == statsclaw-builder ]]; then
  echo OK >> artifact
  if [[ -z ${BLOCKED:-} ]]; then
    git add artifact
    git commit -qm smoke
  fi
fi
""")
        stub.chmod(0o700)
        self.cmd("git", "init", "-q", "repo")
        self.cmd("git", "-C", "repo", "config", "user.name", "Smoke")
        self.cmd("git", "-C", "repo", "config", "user.email", "smoke@example.invalid")
        self.cmd("git", "-C", "repo", "commit", "--allow-empty", "-qm", "initial")
        run = self.home / "run-check"
        run.mkdir()
        args = ("bash", "plugin/scripts/dispatch.sh")
        tail = (run, "--target-repo", self.home / "repo")
        self.cmd(*args, "reviewer", *tail)
        flags = (self.home / "args").read_text().splitlines()
        self.assertTrue({"--full-auto", "--approve-for-me", "--add-dir"}.isdisjoint(flags))
        self.cmd(*args, "builder", *tail)
        flags = (self.home / "args").read_text().splitlines()
        self.assertNotIn("--full-auto", flags)
        self.assertIn("--approve-for-me", flags)
        self.assertEqual(flags[flags.index("--add-dir")+1], str(run))
        self.assertEqual((self.home / "repo/artifact").read_text(), "OK\n")
        wt = self.home / "data/worktrees/builder-run-check"
        self.assertFalse(wt.exists())
        self.env["BLOCKED"] = "1"
        result = self.cmd(*args, "builder", *tail, check=False)
        self.assertEqual(result.returncode, 5)
        self.assertEqual((wt / "artifact").read_text(), "OK\nOK\n")
