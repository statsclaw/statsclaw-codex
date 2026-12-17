"""Test launcher argument passing without a model service or user config."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
ROLES = (
    "leader", "planner", "builder", "tester", "simulator",
    "scriber", "reviewer", "distiller", "shipper",
)


def find_bash():
    if override := os.environ.get("STATSCLAW_TEST_BASH"):
        return override
    if os.name == "nt":
        if git := shutil.which("git"):
            for parent in Path(git).resolve().parents:
                bash = parent / "bin" / "bash.exe"
                if bash.is_file():
                    return str(bash)
        return None
    return shutil.which("bash")


def profile_template(role):
    suffix = ".reviewer" if role == "reviewer" else ""
    return ROOT / f"codex-config{suffix}.example.toml"


class ProfileConfigTests(unittest.TestCase):
    def test_each_role_declares_a_unique_v2_profile_with_expected_policy(self):
        self.assertEqual({file.stem for file in (ROOT / "agents").glob("*.md")}, set(ROLES))
        for role in ROLES:
            with self.subTest(role=role):
                agent = (ROOT / "agents" / f"{role}.md").read_text(encoding="utf-8")
                frontmatter = agent.split("---", 2)[1]
                self.assertRegex(frontmatter, rf"(?m)^profile: statsclaw-{role}-v2$")
                self.assertIsNone(re.search(r"(?m)^model:", frontmatter))
                expected_mode = "read-only" if role == "reviewer" else "workspace-write"
                with profile_template(role).open("rb") as file:
                    settings = tomllib.load(file)
                self.assertEqual(settings, {
                    "approval_policy": "never",
                    "sandbox_mode": expected_mode,
                })


@unittest.skipUnless(find_bash(), "Bash is required for launcher tests")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="statsclaw launch ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "test codex home"
        self.target = self.root / "target 中文"
        self.run_dir = self.root / "task inputs 中文"
        self.stub_bin = self.root / "stub bin"
        for directory in (self.home, self.target, self.run_dir, self.stub_bin):
            directory.mkdir()
        self.record = self.root / "invocation.json"
        self.base_config = self.home / "config.toml"
        self.base_config.write_text('[profiles.statsclaw-planner]\nmodel = "legacy"\n', encoding="utf-8")
        for role in ROLES:
            shutil.copyfile(profile_template(role), self.home / f"statsclaw-{role}-v2.config.toml")

        stub = self.stub_bin / "codex"
        stub.write_bytes(b'#!/usr/bin/env bash\nexec "$TEST_PYTHON" -B "$TEST_CODEX_STUB" "$@"\n')
        stub.chmod(0o755)
        stub_python = self.stub_bin / "stub.py"
        stub_python.write_text(
            'import json, os, sys\n'
            'from pathlib import Path\n'
            'args = sys.argv[1:]\n'
            'prompt = sys.stdin.buffer.read().decode("utf-8").replace("\\r\\n", "\\n")\n'
            'record = {"args": args, "prompt": prompt, "home": os.environ["CODEX_HOME"]}\n'
            'Path(os.environ["TEST_RECORD"]).write_text(json.dumps(record), encoding="utf-8")\n'
            'message = os.environ.get("TEST_MESSAGE", "")\n'
            'if "--output-last-message" in args:\n'
            '    output = Path(args[args.index("--output-last-message") + 1])\n'
            '    output.write_text(message, encoding="utf-8")\n'
            'if message:\n'
            '    print(message)\n'
            'sys.exit(int(os.environ.get("TEST_EXIT", "0")))\n',
            encoding="utf-8",
        )
        self.environment = dict(os.environ)
        for startup_file in ("BASH_ENV", "ENV"):
            self.environment.pop(startup_file, None)
        self.environment.update({
            "CODEX_HOME": self.home.as_posix(),
            "STATSCLAW_CODEX_ROOT": ROOT.as_posix(),
            "STATSCLAW_CODEX_DATA": (self.root / "runtime").as_posix(),
            "TEST_PYTHON": Path(sys.executable).as_posix(),
            "TEST_CODEX_STUB": stub_python.as_posix(),
            "TEST_RECORD": self.record.as_posix(),
            "PATH": str(self.stub_bin) + os.pathsep + self.environment["PATH"],
        })

    def run_script(self, script, *args, **environment):
        result = subprocess.run(
            [find_bash(), "--noprofile", "--norc", str(ROOT / "scripts" / script), *args],
            cwd=self.root,
            env=self.environment | environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        self.assertIn('model = "legacy"', self.base_config.read_text(encoding="utf-8"))
        return result

    def invocation(self):
        data = json.loads(self.record.read_text(encoding="utf-8"))
        self.assertEqual(Path(data["home"]).resolve(), self.home)
        return data

    def check_argument(self, args, flag, value):
        self.assertEqual(args[args.index(flag) + 1], value)

    def test_dispatch_transmits_absolute_paths_policy_and_task(self):
        task = '--literal task with "quotes"\n第二行'
        result = self.run_script(
            "dispatch.sh", "planner", self.run_dir.name, "--target-repo", self.target.name,
            "--task", task, "--model", "test-override-model",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        call = self.invocation()
        args = call["args"]
        self.assertEqual((args[0], args[-1]), ("exec", "-"))
        self.check_argument(args, "--profile", "statsclaw-planner-v2")
        self.check_argument(args, "--cd", self.target.as_posix())
        self.check_argument(args, "--add-dir", self.run_dir.as_posix())
        self.check_argument(args, "--sandbox", "workspace-write")
        self.check_argument(args, "--config", 'approval_policy="never"')
        self.check_argument(args, "--model", "test-override-model")
        self.assertIn(task, call["prompt"])
        self.assertIn(self.run_dir.as_posix() + "/request.md", call["prompt"])
        self.assertIn(ROOT.as_posix() + "/agents/planner.md", call["prompt"])
        self.assertNotIn("--full-auto", args)
        self.assertNotIn("--ask-for-approval", args)

    def test_reviewer_output_is_promoted_only_on_success(self):
        review = self.run_dir / "review.md"
        review.write_text("previous review", encoding="utf-8")
        failed = self.run_script("dispatch.sh", "reviewer", self.run_dir.name,
                                 TEST_EXIT="9", TEST_MESSAGE="failed review")
        self.assertEqual(failed.returncode, 4, failed.stderr)
        self.assertIn("codex exec failed (exit 9)", failed.stderr)
        self.assertEqual(review.read_text(encoding="utf-8"), "previous review")

        failed = self.run_script("dispatch.sh", "reviewer", self.run_dir.name)
        self.assertEqual(failed.returncode, 4, failed.stderr)
        self.assertIn("reviewer returned no review", failed.stderr)
        self.assertEqual(review.read_text(encoding="utf-8"), "previous review")

        success = self.run_script("dispatch.sh", "reviewer", self.run_dir.name,
                                  TEST_MESSAGE="## STOP\nMissing evidence.")
        self.assertEqual(success.returncode, 0, success.stderr)
        self.assertEqual(review.read_text(encoding="utf-8"), "## STOP\nMissing evidence.")
        args = self.invocation()["args"]
        self.check_argument(args, "--sandbox", "read-only")
        self.assertNotIn("--add-dir", args)
        self.assertFalse(list(self.run_dir.glob(".review.*")))

    def test_dispatch_preflight_and_explicit_profile(self):
        for args, code, message in (
            (("planner", self.run_dir.name, "--model"), 2, "--model requires a value"),
            (("reviewer", self.run_dir.name, "--worktree"), 2, "reviewer cannot use"),
            (("builder", self.run_dir.name), 2, "--worktree requires --target-repo"),
            (("../planner", self.run_dir.name), 3, "unknown agent role"),
            (("planner", self.run_dir.name, "--profile", "missing"), 4, "Missing Codex profile"),
        ):
            with self.subTest(args=args):
                result = self.run_script("dispatch.sh", *args)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertFalse(self.record.exists())

        shutil.copyfile(profile_template("planner"), self.home / "custom.config.toml")
        result = self.run_script("dispatch.sh", "planner", self.run_dir.name,
                                 "--profile", "custom")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = self.invocation()["args"]
        self.check_argument(args, "--profile", "custom")
        self.assertNotIn("--model", args)

    def test_loop_uses_leader_profile_and_stops_on_marker_or_failure(self):
        result = self.run_script("loop.sh", "1h08m", "--literal text\n任务", TEST_MESSAGE="LOOP:STOP")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("4080s", result.stdout)
        self.assertIn("STOP marker", result.stdout)
        call = self.invocation()
        self.assertEqual(call["prompt"], "--literal text\n任务\n")
        self.check_argument(call["args"], "--profile", "statsclaw-leader-v2")
        self.check_argument(call["args"], "--cd", self.root.as_posix())
        self.check_argument(call["args"], "--sandbox", "workspace-write")
        self.check_argument(call["args"], "--config", 'approval_policy="never"')

        result = self.run_script("loop.sh", "60s", "fail once", TEST_EXIT="7")
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(result.stdout.count("tick @"), 1)
        self.assertIn("codex exec failed (exit 7)", result.stderr)

    def test_loop_rejects_bad_intervals(self):
        for interval in ("17", "bad1m", "30s", "1mZ"):
            with self.subTest(interval=interval):
                result = self.run_script("loop.sh", interval, "inner")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(self.record.exists())


if __name__ == "__main__":
    unittest.main()
