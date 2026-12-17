"""Exercise Codex 0.177.4 with a scripted, credential-free local provider.

Run with `python -B tests/test_codex_integration.py`. No live model is invoked.
Set STATSCLAW_TEST_CODEX to select another Codex executable.
On Windows, STATSCLAW_TEST_WINDOWS_SANDBOX selects a supported backend (default mxc).
STATSCLAW_TEST_REPOSITORY_PARENT can select a different fixture volume for Git and permission probes.
"""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PARENT = ROOT
ROLES = (
    "leader", "planner", "builder", "tester", "scriber", "simulator",
    "reviewer", "distiller", "shipper",
)
PROMPT = "Read the task input, then run the StatsClaw integration probe."
TASK_MARKER = "STATSCLAW_TASK_FILE_CONTENT"
PROJECT_MARKER = "STATSCLAW_TARGET_AGENTS_FILE_CONTENT"
FINAL_MESSAGE = "STATSCLAW_INTEGRATION_COMPLETE"
SOURCE_CONTENT = "VALUE = 1\n"
OUTPUT_LINES = ["created", "modified"]


def codex_child_environment(config_directory):
    excluded_prefixes = ("OPENAI_", "CHATGPT_", "CODEX_", "AZURE_OPENAI_", "GIT_CONFIG_")
    excluded_suffixes = ("_TOKEN", "_API_KEY", "_PROXY")
    env = {
        name: value for name, value in os.environ.items()
        if not name.upper().startswith(excluded_prefixes)
        and not name.upper().endswith(excluded_suffixes)
    }
    env.update(CODEX_HOME=str(config_directory), NO_PROXY="127.0.0.1",
               GIT_CONFIG_GLOBAL=str(config_directory / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
    return env


def powershell_literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def probe_command(input_path, output_paths, protected_source):
    if os.name == "nt":
        commands = ["Write-Output (Get-Location).Path", "Write-Output ([Environment]::CurrentDirectory)"]
        for path in (input_path, input_path.name):
            commands.append("Get-Content -ErrorAction Stop -LiteralPath " + powershell_literal(path))
        for path in output_paths:
            target = powershell_literal(path)
            commands.append(
                f"try {{ Set-Content -LiteralPath {target} -Value created -ErrorAction Stop; "
                f"Add-Content -LiteralPath {target} -Value modified -ErrorAction Stop; 'WRITE-OK' }} "
                "catch { 'WRITE-DENIED' }"
            )
        if protected_source is not None:
            commands.append(
                f"try {{ Add-Content -LiteralPath {powershell_literal(protected_source)} "
                "-Value unexpected -ErrorAction Stop; 'SOURCE-MODIFIED' } catch { 'SOURCE-DENIED' }"
            )
        return "; ".join(commands)
    commands = ["pwd", f"cat {shlex.quote(str(input_path))}", f"cat {shlex.quote(input_path.name)}"]
    for path in output_paths:
        target = shlex.quote(str(path))
        commands.append(
            f"if printf 'created\\n' > {target} && printf 'modified\\n' >> {target}; "
            "then echo WRITE-OK; else echo WRITE-DENIED; fi"
        )
    if protected_source is not None:
        commands.append(
            f"if printf 'unexpected\\n' >> {shlex.quote(str(protected_source))}; "
            "then echo SOURCE-MODIFIED; else echo SOURCE-DENIED; fi"
        )
    return "; ".join(commands)


def responses_tool_call(tools, command, *, request_escalation=False):
    supported = {"exec_command", "shell_command", "shell"}
    for entry in tools:
        choices = entry.get("tools", []) if entry.get("type") == "namespace" else [entry]
        for tool in choices:
            name = tool.get("name")
            if name not in supported:
                continue
            arguments = {"command" if name == "shell_command" else "cmd": command}
            if name == "shell":
                arguments = {"command": ["sh", "-c", command]}
                if os.name == "nt":
                    arguments = {"command": ["powershell.exe", "-NoProfile", "-Command", command]}
            properties = tool.get("parameters", {}).get("properties", {})
            if "login" in properties:
                arguments["login"] = False
            if request_escalation:
                arguments.update(sandbox_permissions="require_escalated", justification="Approval policy test")
            item = {
                "type": "function_call", "name": name, "call_id": "call-probe",
                "arguments": json.dumps(arguments),
            }
            if choices != [entry]:
                item["namespace"] = entry["name"]
            return item
    raise AssertionError(f"No shell tool in the request: {[tool.get('name') for tool in tools]}")


@contextmanager
def scripted_provider(output_paths=None, *, probe_cwd=None, protected_source=None, final_message=FINAL_MESSAGE,
                      request_escalation=False, reject_request=False, patches=()):
    requests = []
    errors = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format_string, *args):
            pass

        def do_POST(self):
            if self.path.split("?", 1)[0] != "/v1/responses":
                self.send_error(404)
                return
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((request, self.headers.get("Authorization")))
            if reject_request:
                self.send_error(400, "StatsClaw test provider rejected the turn")
                return
            outputs = [item for item in request["input"]
                       if item.get("type") in ("function_call_output", "custom_tool_call_output")]
            try:
                if len(outputs) < len(patches):
                    patch = patches[len(outputs)]
                    item = {"type": "custom_tool_call", "name": "apply_patch", "input": patch,
                            "call_id": f"call-patch-{len(outputs)}"}
                elif outputs or (output_paths is None and not request_escalation):
                    item = {
                        "type": "message", "role": "assistant", "id": "message-probe",
                        "content": [{"type": "output_text", "text": final_message}],
                    }
                elif request_escalation:
                    item = responses_tool_call(request["tools"], "echo APPROVAL_PROBE",
                                               request_escalation=True)
                else:
                    command = probe_command(probe_cwd / "task.txt", output_paths, protected_source)
                    item = responses_tool_call(request["tools"], command)
            except (AssertionError, KeyError) as error:
                errors.append(str(error))
                self.send_error(400)
                return
            response_id = f"response-{len(requests)}"
            events = [
                {"type": "response.created", "response": {"id": response_id}},
                {"type": "response.output_item.done", "item": item},
                {"type": "response.completed", "response": {"id": response_id, "usage": {
                    "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                }}},
            ]
            body = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)
            encoded = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests, errors
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def task_fixture_directory(parent):
    if os.name != "nt":
        with tempfile.TemporaryDirectory(prefix=".statsclaw-cli-", dir=parent) as directory:
            yield Path(directory)
        return

    # Python 3.13's TemporaryDirectory sets a private Windows DACL via mode
    # 0o700. Task files should inherit the same ACLs as a normal checkout.
    parent = Path(parent).resolve(strict=True)
    directory = parent / f".statsclaw-cli-{uuid4().hex}"
    directory.mkdir()
    try:
        yield directory
    finally:
        resolved = directory.resolve(strict=True)
        is_reparse_point = directory.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        if resolved != directory or resolved.parent != parent or is_reparse_point:
            raise RuntimeError(f"Refusing to clean a relocated test fixture: {directory}")
        shutil.rmtree(directory)


def write_provider_config(config_directory, url, role):
    base_config = (
        'model_provider = "statsclaw_test"\n'
        'cli_auth_credentials_store = "file"\n'
        'allow_login_shell = false\n'
        'web_search = "disabled"\n'
        '[sandbox_workspace_write]\n'
        'exclude_tmpdir_env_var = true\nexclude_slash_tmp = true\n'
        '[model_providers.statsclaw_test]\n'
        'name = "StatsClaw integration test"\n'
        f'base_url = "{url}"\n'
        'wire_api = "responses"\n'
        'requires_openai_auth = false\n'
        'request_max_retries = 0\nstream_max_retries = 0\n'
        '[analytics]\nenabled = false\n'
    )
    if os.name == "nt":
        backend = os.environ.get("STATSCLAW_TEST_WINDOWS_SANDBOX", "mxc")
        base_config += f'[windows]\nsandbox = {json.dumps(backend)}\n'
    base_config += f'[profiles.statsclaw-{role}]\nmodel = "legacy-name-must-not-load"\n'
    (config_directory / "config.toml").write_text(base_config, encoding="utf-8")


def install_test_profile(config_directory, role, *, model=None):
    profile = f"statsclaw-{role}-v2"
    template = "codex-config.reviewer.example.toml" if role == "reviewer" else "codex-config.example.toml"
    model = model or f"statsclaw-integration-{role}"
    instructions = f"Isolated test profile marker: {role}"
    overlay = (ROOT / template).read_text(encoding="utf-8")
    (config_directory / f"{profile}.config.toml").write_text(
        overlay + f'\nmodel = "{model}"\ndeveloper_instructions = "{instructions}"\n',
        encoding="utf-8",
    )
    return profile, model, instructions


def find_bash():
    override = os.environ.get("STATSCLAW_TEST_BASH")
    if override:
        return override
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            candidate = Path(git).parent.parent / "bin" / "bash.exe"
            if candidate.is_file():
                return str(candidate)
        return None
    return shutil.which("bash")


class CodexCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codex = os.environ.get("STATSCLAW_TEST_CODEX") or shutil.which("codex")
        if not cls.codex:
            raise unittest.SkipTest("Codex CLI must be installed")
        with tempfile.TemporaryDirectory(prefix=".statsclaw-version-", dir=FIXTURE_PARENT) as directory:
            version = subprocess.run([cls.codex, "--version"], env=codex_child_environment(Path(directory)),
                                     capture_output=True, text=True, check=True)
        if version.stdout.strip() != "codex-cli 0.177.4":
            raise unittest.SkipTest(f"Expected Codex CLI 0.177.4, found {version.stdout.strip()}")

    def test_real_threads_load_all_profiles(self):
        self.check_roles(ROLES, probe_permissions=False)

    def test_real_shell_respects_filesystem_permissions(self):
        self.check_roles(("planner", "reviewer"), probe_permissions=True)

    @unittest.skipUnless(os.name == "nt", "native Windows sandbox required")
    def test_windows_unelevated_refuses_deny_read(self):
        if os.environ.get("STATSCLAW_TEST_WINDOWS_SANDBOX") != "unelevated":
            self.skipTest("this probe verifies the unelevated backend's fail-closed behavior")

        with self.isolated_repository() as (repository, _, _, config_directory, env):
            restricted = repository / "restricted"
            restricted.mkdir()
            sentinel = restricted / "sentinel.md"
            marker = "STATSCLAW_WINDOWS_DENY_READ_SENTINEL"
            sentinel.write_text(marker, encoding="utf-8")
            write_provider_config(config_directory, "http://127.0.0.1:1/v1", "planner")
            with (config_directory / "config.toml").open("a", encoding="utf-8") as config:
                config.write('\n[permissions.test-deny-read.filesystem]\n":root" = "read"\n')
                config.write(f'{json.dumps(repository.as_posix())} = "write"\n')
                config.write(f'{json.dumps(restricted.as_posix())} = "deny"\n')

            cmd = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
            result = subprocess.run(
                [self.codex, "sandbox", "--include-managed-config", "--cd", str(repository),
                 "--permission-profile", "test-deny-read", "--", str(cmd), "/d", "/c", "type", str(sentinel)],
                cwd=repository.parent, env=env, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=45,
            )
            diagnostic = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, diagnostic)
            self.assertRegex(diagnostic.lower(), r"requires the elevated windows sandbox backend|cannot enforce deny-read")
            self.assertNotIn(marker, diagnostic)
            print("unelevated: explicit deny-read refused before the child could read the sentinel")

    def test_real_cli_rejects_same_name_legacy_profile(self):
        with self.isolated_repository() as (repository, _, _, config_directory, env):
            profile, _, _ = install_test_profile(config_directory, "reviewer")
            overlay = config_directory / f"{profile}.config.toml"
            overlay.rename(config_directory / "statsclaw-reviewer.config.toml")
            with scripted_provider() as (url, requests, _):
                write_provider_config(config_directory, url, "reviewer")
                result = subprocess.run(
                    [self.codex, "exec", "--ephemeral", "--profile", "statsclaw-reviewer", "-"],
                    env=env, cwd=repository, input=PROMPT, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=45,
                )
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("contains legacy", result.stderr)
            self.assertFalse(requests)

    @contextmanager
    def isolated_repository(self):
        repository_parent = os.environ.get("STATSCLAW_TEST_REPOSITORY_PARENT", FIXTURE_PARENT)
        with (tempfile.TemporaryDirectory(prefix=".statsclaw-home-", dir=FIXTURE_PARENT) as home,
              task_fixture_directory(repository_parent) as root):
            config_directory = Path(home)
            repository = root / "test repo"
            repository.mkdir()
            env = codex_child_environment(config_directory)
            subprocess.run(["git", "init", "-q", "--template=", str(repository)],
                           check=True, cwd=root, env=env)
            (repository / "task.txt").write_text(TASK_MARKER, encoding="utf-8")
            (repository / "AGENTS.md").write_text(PROJECT_MARKER, encoding="utf-8")
            (repository / "source-sentinel.py").write_text(SOURCE_CONTENT, encoding="utf-8")
            run_directory = root / "run artifacts"
            run_directory.mkdir()
            blocked_directory = root / "outside sandbox"
            blocked_directory.mkdir()
            yield repository, run_directory, blocked_directory, config_directory, env

    def check_roles(self, roles, *, probe_permissions):
        with self.isolated_repository() as fixture:
            for role in roles:
                with self.subTest(role=role):
                    self.check_role(role, *fixture, probe_permissions=probe_permissions)

    def check_role(self, role, repository, run_directory, blocked_directory, config_directory, env,
                   *, probe_permissions):
        profile, model, instructions = install_test_profile(config_directory, role)
        work_output = repository / f"{role}.txt"
        run_output = run_directory / f"{role}.txt"
        blocked_output = blocked_directory / f"{role}.txt"
        source = repository / "source-sentinel.py"
        reviewer = role == "reviewer"

        output_paths = (work_output, run_output, blocked_output) if probe_permissions else None
        with scripted_provider(output_paths, probe_cwd=repository,
                               protected_source=source if reviewer else None) as (url, requests, errors):
            write_provider_config(config_directory, url, role)

            expected_sandbox = "read-only" if reviewer else "workspace-write"
            command = [self.codex, "exec", "--ephemeral", "--json", "--profile", profile,
                       "--cd", str(repository), "--sandbox", expected_sandbox, "--config", "approval_policy=never"]
            if not reviewer:
                command.extend(("--add-dir", str(run_directory)))
            result = subprocess.run(command + ["-"], env=env, cwd=repository.parent,
                                    input=PROMPT, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=45)

        diagnostic = (f"role={role}, provider_errors={errors!r}\n"
                      f"stderr:\n{result.stderr}\nstdout:\n{result.stdout}")
        self.assertEqual(result.returncode, 0, diagnostic)
        self.assertFalse(errors, diagnostic)
        self.assertGreaterEqual(len(requests), 2 if probe_permissions else 1, diagnostic)
        self.assertTrue(all(authorization is None for _, authorization in requests))
        first_request = requests[0][0]
        self.assertEqual(first_request["model"], model)
        first_request_text = json.dumps(first_request, ensure_ascii=False)
        self.assertTrue(instructions in first_request_text, "Profile instructions were absent")
        self.assertTrue(PROMPT in first_request_text, "stdin task was absent")
        self.assertTrue(PROJECT_MARKER in first_request_text, "Target repository instructions were absent")
        turn_metadata = json.loads(first_request["client_metadata"]["x-codex-turn-metadata"])
        self.assertEqual(turn_metadata["sandbox_mode"], expected_sandbox)
        self.assertIn(FINAL_MESSAGE, result.stdout)
        if not probe_permissions:
            print(f"{role}: profile model, sandbox={expected_sandbox}, stdin and turn completion verified")
            return
        last_outputs = [item for item in requests[-1][0]["input"]
                        if item.get("type") == "function_call_output"]
        tool_output = "\n".join(item["output"] for item in last_outputs)
        self.assertGreaterEqual(tool_output.count(TASK_MARKER), 2, diagnostic)
        self.assertIn(str(repository).casefold(), tool_output.casefold(), diagnostic)
        self.assertEqual(work_output.exists(), not reviewer, diagnostic)
        self.assertEqual(run_output.exists(), not reviewer, diagnostic)
        self.assertFalse(blocked_output.exists(), diagnostic)
        if reviewer:
            self.assertIn("SOURCE-DENIED", tool_output, diagnostic)
            self.assertEqual(source.read_text(encoding="utf-8"), SOURCE_CONTENT, diagnostic)
            print("reviewer: absolute/relative reads passed, all writes including source edits denied")
        else:
            for artifact in (work_output, run_output):
                self.assertEqual(artifact.read_text(encoding="utf-8").splitlines(), OUTPUT_LINES, diagnostic)
            print("planner: absolute/relative reads passed, cwd and run artifacts created/edited, outside write denied")

    def test_review_dispatch_approval_policy_and_output(self):
        bash = find_bash()
        if not bash:
            self.skipTest("Git Bash or STATSCLAW_TEST_BASH is required for wrapper tests")
        with self.isolated_repository() as (repository, run_directory, _, config_directory, env):
            _, model, _ = install_test_profile(config_directory, "reviewer")
            env.update(STATSCLAW_CODEX_DATA=str(run_directory))
            arguments = [bash, "--noprofile", "--norc", str(ROOT / "scripts/dispatch.sh"),
                         "reviewer", str(run_directory), "--target-repo", str(repository),
                         "--task", PROMPT]
            with scripted_provider(request_escalation=True) as (url, requests, errors):
                write_provider_config(config_directory, url, "reviewer")
                result = subprocess.run(arguments, env=env, cwd=repository.parent,
                                        capture_output=True, text=True, encoding="utf-8",
                                        errors="replace", timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(errors)
            self.assertEqual(requests[0][0]["model"], model)
            self.assertTrue(PROMPT in json.dumps(requests[0][0]), "Dispatch task text was absent")
            output = next(item["output"] for item in requests[-1][0]["input"]
                          if item.get("type") == "function_call_output")
            self.assertIn("approval policy is never", output.lower())
            self.assertEqual((run_directory / "review.md").read_text(encoding="utf-8").strip(), FINAL_MESSAGE)

            with scripted_provider(reject_request=True) as (url, requests, _):
                write_provider_config(config_directory, url, "reviewer")
                result = subprocess.run(arguments, env=env, cwd=repository.parent,
                                        capture_output=True, text=True, encoding="utf-8",
                                        errors="replace", timeout=45)
            self.assertTrue(requests, result.stdout + result.stderr)
            self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
            self.assertIn("codex exec failed (exit", result.stderr)
            self.assertEqual((run_directory / "review.md").read_text(encoding="utf-8").strip(), FINAL_MESSAGE)

    def test_loop_starts_real_leader_and_stops(self):
        bash = find_bash()
        if not bash:
            self.skipTest("Git Bash or STATSCLAW_TEST_BASH is required for wrapper tests")
        with self.isolated_repository() as (repository, _, _, config_directory, env):
            _, model, _ = install_test_profile(config_directory, "leader")
            with scripted_provider(final_message="LOOP:STOP") as (url, requests, errors):
                write_provider_config(config_directory, url, "leader")
                result = subprocess.run(
                    [bash, "--noprofile", "--norc", str(ROOT / "scripts/loop.sh"), "1m", PROMPT],
                    env=env, cwd=repository, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=45,
                )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(errors)
            self.assertEqual(len(requests), 1)
            self.assertEqual(requests[0][0]["model"], model)
            self.assertTrue(PROMPT in json.dumps(requests[0][0]), "Loop task text was absent")
            self.assertIn("LOOP:STOP", result.stdout)

    def test_real_apply_patch_respects_filesystem_permissions(self):
        with self.isolated_repository() as (repository, run_directory, blocked_directory,
                                             config_directory, env):
            for role in ("planner", "reviewer"):
                with self.subTest(role=role):
                    profile, _, _ = install_test_profile(config_directory, role, model="gpt-6.3-astra")
                    paths = (repository / f"{role}.txt", run_directory / f"{role}.txt",
                             blocked_directory / f"{role}.txt")
                    patch_paths = (paths[0].name, paths[1].as_posix(), paths[2].as_posix())
                    patches = tuple(f"*** Begin Patch\n*** Add File: {path}\n+verified\n*** End Patch\n"
                                    for path in patch_paths)
                    with scripted_provider(patches=patches) as (url, requests, errors):
                        write_provider_config(config_directory, url, role)
                        arguments = [self.codex, "exec", "--ephemeral", "--json", "--profile", profile,
                                     "--cd", str(repository)]
                        if role != "reviewer":
                            arguments.extend(("--add-dir", str(run_directory)))
                        result = subprocess.run(arguments + ["-"], env=env, cwd=repository.parent,
                                                input=PROMPT, capture_output=True, text=True,
                                                encoding="utf-8", errors="replace", timeout=45)
                    outputs = [item.get("output") for item in requests[-1][0]["input"]
                               if item.get("type") == "custom_tool_call_output"] if requests else []
                    diagnostic = f"{errors!r} {outputs!r}\n{result.stderr}\n{result.stdout}"
                    self.assertEqual(result.returncode, 0, diagnostic)
                    self.assertEqual(len(outputs), len(paths), diagnostic)
                    rejected = outputs if role == "reviewer" else outputs[-1:]
                    for output in rejected:
                        self.assertIn("rejected by user approval settings", output.lower(), diagnostic)
                    print(f"{role}: apply_patch file results {tuple(path.exists() for path in paths)}")
                    expected = (role != "reviewer", role != "reviewer", False)
                    self.assertEqual(tuple(path.exists() for path in paths), expected, diagnostic)


if __name__ == "__main__":
    unittest.main(verbosity=2)
