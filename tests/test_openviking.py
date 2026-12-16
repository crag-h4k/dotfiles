# tests/test_openviking.py
"""Offline tests for OpenViking selection, private config, and service commands."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
import types
import unittest
import urllib.error
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / "home/dot_local/share/dotfiles/openviking"
CONTROLLER = REPO / "home/dot_local/bin/executable_openvikingctl"


def load_module(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class OpenVikingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name) / "home"
        self.home.mkdir()
        self.ctl = load_module("openvikingctl", CONTROLLER)
        self.ctl.HOME = self.home
        self.ctl.PRIVATE = self.home / ".openviking"
        self.ctl.EXAMPLES = self.home / ".local/share/dotfiles/openviking"
        self.ctl.EXAMPLES.mkdir(parents=True)
        for source in ASSETS.glob("readonly_*"):
            if not source.is_file():
                continue
            shutil.copyfile(source, self.ctl.EXAMPLES / source.name.removeprefix("readonly_"))
        self.environment = patch.dict(os.environ, {"HOME": str(self.home)}, clear=True)
        self.environment.start()
        self.umask = os.umask(0o077)

    def tearDown(self):
        self.environment.stop()
        os.umask(self.umask)
        self.temp.cleanup()

    def init(self, profile="copilot-ollama"):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.ctl.init(profile)
        return out.getvalue()

    def test_private_config_is_seeded_once_and_never_reasserted(self):
        out = self.init()
        server = self.ctl.PRIVATE / "ov.conf"
        client = self.ctl.PRIVATE / "ovcli.conf"
        config = json.loads(server.read_text())
        key = config["server"]["root_api_key"]
        self.assertGreater(len(key), 32)
        self.assertNotIn(key, out)
        self.assertEqual(server.stat().st_mode & 0o777, 0o600)
        self.assertEqual(client.stat().st_mode & 0o777, 0o600)
        config["vlm"]["model"] = "local/custom-model"
        self.ctl.write_private(server, config, replace=True)
        before = (server.read_bytes(), client.read_bytes())
        self.init("openai")
        self.assertEqual(before, (server.read_bytes(), client.read_bytes()))

    def test_init_backfills_agent_evolution_without_changing_other_private_settings(self):
        self.init()
        server = self.ctl.PRIVATE / "ov.conf"
        config = self.ctl.private_json(server)
        config["server"].pop("agent_evolution")
        config["vlm"]["model"] = "local/keep-this-model"
        self.ctl.write_private(server, config, replace=True)

        out = self.init("openai")
        updated = self.ctl.private_json(server)

        self.assertIn("Enabled Agent Evolution", out)
        self.assertTrue(updated["server"]["agent_evolution"]["enabled"])
        self.assertEqual(updated["vlm"]["model"], "local/keep-this-model")

    def test_starter_profiles_have_local_storage_and_explicit_auth(self):
        for name in ("copilot", "copilot-ollama", "ollama", "openai", "codex-ollama"):
            with self.subTest(name=name):
                config = json.loads((self.ctl.EXAMPLES / (name + ".json")).read_text())
                self.assertEqual(config["server"]["host"], "127.0.0.1")
                self.assertEqual(config["server"]["auth_mode"], "api_key")
                self.assertEqual(config["server"]["agent_evolution"], {"enabled": True})
                self.assertEqual(config["storage"]["workspace"], "./data")
                if name.startswith("copilot"):
                    self.assertEqual(config["vlm"]["model"], "github_copilot/gemini-3.8-flash")
                    self.assertEqual(config["vlm"]["max_tokens"], 16384)
                if name not in ("openai", "copilot"):
                    self.assertEqual(config["embedding"]["dense"]["dimension"], 768)
                    self.assertEqual(config["embedding"]["max_concurrent"], 1)
        client = json.loads((self.ctl.EXAMPLES / "ovcli.json").read_text())
        self.assertFalse(client["api_key"])
        self.assertFalse(client["plugin"]["autoCapture"])
        self.assertEqual(client["plugin"]["recallCompress"], "off")
        self.assertEqual(client["plugin"]["recallQueryExpansion"], "off")
        self.assertFalse(client["plugin"]["opencode"]["mcpEnabled"])
        self.assertEqual(client["plugin"]["opencode"]["commitKeepRecentCount"], 0)

    def test_copilot_profile_does_not_require_local_ollama_or_migrate_existing_vectors(self):
        self.init("copilot")
        config = self.ctl.private_json(self.ctl.PRIVATE / "ov.conf")
        self.assertEqual(config["vlm"]["model"], "github_copilot/gemini-3.8-flash")
        self.assertEqual(config["embedding"]["dense"]["model"], "github_copilot/text-embedding-3-small")
        self.assertEqual(config["embedding"]["dense"]["dimension"], 1536)
        self.init("copilot-ollama")
        self.assertEqual(config, self.ctl.private_json(self.ctl.PRIVATE / "ov.conf"))

    def test_public_config_is_refused_by_the_service(self):
        self.init()
        config = self.ctl.PRIVATE / "ov.conf"
        config.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "mode 600"):
            self.ctl.server_config()

    def test_nonloopback_and_unprotected_server_configs_are_refused(self):
        self.init()
        path = self.ctl.PRIVATE / "ov.conf"
        original = self.ctl.private_json(path)
        for field, value in (("host", "0.0.0.0"), ("auth_mode", "dev"), ("root_api_key", ""), ("port", "1933")):
            with self.subTest(field=field):
                config = json.loads(json.dumps(original))
                config["server"][field] = value
                self.ctl.write_private(path, config, replace=True)
                with self.assertRaises(ValueError):
                    self.ctl.server_config()

    def test_private_environment_accepts_values_not_commands(self):
        self.ctl.PRIVATE.mkdir(mode=0o700)
        path = self.ctl.PRIVATE / "service.env"
        path.write_text('export OPENAI_API_KEY="fixture value"\n# local comment\n')
        path.chmod(0o600)
        self.ctl.load_environment()
        self.assertEqual(os.environ["OPENAI_API_KEY"], "fixture value")
        path.write_text('echo unsafe\n')
        with self.assertRaisesRegex(ValueError, "not shell commands"):
            self.ctl.load_environment()

    def test_installer_location_record_is_used_without_managing_config(self):
        self.ctl.write_private(self.ctl.PRIVATE / "runtime.json", {"install_root": str(self.home / "custom-runtime")})
        self.assertEqual(self.ctl.runtime(), self.home / "custom-runtime/current")
        with patch.dict(os.environ, {"OPENVIKING_INSTALL_ROOT": str(self.home / "override-runtime")}):
            self.assertEqual(self.ctl.runtime(), self.home / "override-runtime/current")

    def test_existing_client_key_is_not_rotated_or_printed(self):
        self.init()
        path = self.ctl.PRIVATE / "ovcli.conf"
        client = self.ctl.private_json(path)
        client["api_key"] = "fixture-user-key"
        self.ctl.write_private(path, client, replace=True)
        before = path.read_bytes()
        with patch.object(self.ctl.urllib.request, "build_opener") as opener:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.ctl.bootstrap_client()
        opener.assert_not_called()
        self.assertEqual(path.read_bytes(), before)
        self.assertNotIn("fixture-user-key", out.getvalue())

    def test_bootstrap_uses_root_for_admin_and_persists_a_user_key(self):
        self.init()
        responses = [io.BytesIO(b'{"result": {"account_id": "local"}}'),
                     io.BytesIO(b'{"result": {"user_key": "fixture-agent-key"}}')]
        with patch.object(self.ctl.urllib.request, "build_opener") as builder:
            builder.return_value.open.side_effect = responses
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.ctl.bootstrap_client()
        self.assertNotIn("fixture-agent-key", out.getvalue())
        self.assertEqual(self.ctl.private_json(self.ctl.PRIVATE / "ovcli.conf")["api_key"], "fixture-agent-key")
        request = builder.return_value.open.call_args_list[-1].args[0]
        self.assertEqual(json.loads(request.data), {"user_id": "agent", "role": "user"})

    def test_service_commands_are_user_scoped_on_both_platforms(self):
        self.init()
        binary = self.ctl.runtime() / "bin/openviking-server"
        binary.parent.mkdir(parents=True)
        binary.touch()
        with patch.object(self.ctl.platform, "system", return_value="Linux"):
            with patch.object(self.ctl, "command") as command:
                self.ctl.service("enable")
                self.assertEqual(command.call_args.args[0], ["systemctl", "--user", "enable", "--now", self.ctl.UNIT])
        with patch.object(self.ctl.platform, "system", return_value="Darwin"):
            with patch.object(self.ctl, "command") as command:
                self.ctl.service("enable")
                self.assertEqual(command.call_args.args[0][:3], ["launchctl", "bootstrap", "gui/" + str(os.getuid())])

    def test_rotate_root_key_changes_only_the_root_key_and_prints_nothing(self):
        self.init()
        server = self.ctl.PRIVATE / "ov.conf"
        client = self.ctl.PRIVATE / "ovcli.conf"
        config = self.ctl.private_json(server)
        old = config["server"]["root_api_key"]
        config["vlm"]["model"] = "local/keep-this-model"
        self.ctl.write_private(server, config, replace=True)
        before = client.read_bytes()
        with patch.object(self.ctl, "service_running", return_value=False), \
                patch.object(self.ctl, "service") as service, \
                patch.object(self.ctl, "wait_ready") as ready, \
                patch.object(self.ctl, "reconnect_opencode_mcp") as reconnect:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.ctl.rotate_root_key()
        rotated = self.ctl.private_json(server)
        new = rotated["server"]["root_api_key"]
        self.assertNotEqual(new, old)
        self.assertGreater(len(new), 32)
        self.assertNotIn(new, out.getvalue())
        self.assertNotIn(old, out.getvalue())
        self.assertEqual(server.stat().st_mode & 0o777, 0o600)
        self.assertEqual(rotated["vlm"]["model"], "local/keep-this-model")
        self.assertEqual(client.read_bytes(), before)
        for untouched in (service, ready, reconnect):
            untouched.assert_not_called()

    def test_rotate_root_key_restarts_then_reconnects_and_keeps_the_key_if_the_restart_fails(self):
        self.init()
        server = self.ctl.PRIVATE / "ov.conf"
        old = self.ctl.private_json(server)["server"]["root_api_key"]
        events = []
        with patch.object(self.ctl, "service_running", return_value=True), \
                patch.object(self.ctl, "service", side_effect=lambda action: events.append(action)) as service, \
                patch.object(self.ctl, "wait_ready", side_effect=lambda port: events.append(("ready", port)) or True) as ready, \
                patch.object(self.ctl, "reconnect_opencode_mcp",
                             side_effect=lambda: events.append("reconnect") or (3, [])):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.ctl.rotate_root_key()
            self.assertEqual(events, ["restart", ("ready", 1933), "reconnect"])
            first = self.ctl.private_json(server)["server"]["root_api_key"]
            self.assertNotEqual(first, old)
            self.assertNotIn(first, out.getvalue())
            service.side_effect = subprocess.CalledProcessError(1, ["launchctl"])
            events.clear()
            with contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaisesRegex(ValueError, "restart failed"):
                self.ctl.rotate_root_key()
            self.assertEqual(events, [])
        self.assertNotIn(self.ctl.private_json(server)["server"]["root_api_key"], (old, first))

    def test_rotate_root_key_explains_a_reconnect_it_could_not_finish(self):
        self.init()
        with patch.object(self.ctl, "service_running", return_value=True), patch.object(self.ctl, "service"):
            cases = (("not ready", False, None, "connect"),
                     ("opencode down", True, None, "connect"),
                     ("one stuck", True, (2, ["/work/stuck"]), "/work/stuck"))
            for label, ready, outcome, expected in cases:
                with self.subTest(label), patch.object(self.ctl, "wait_ready", return_value=ready), \
                        patch.object(self.ctl, "reconnect_opencode_mcp", return_value=outcome) as reconnect:
                    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                        self.ctl.rotate_root_key()
                    self.assertIn(expected, out.getvalue() + err.getvalue())
                    self.assertEqual(reconnect.called, ready)

    def opencode(self, statuses, service=True, stuck=()):
        quote = self.ctl.urllib.parse.unquote
        state = {"calls": [], "statuses": dict(statuses)}

        def run(argv, **kwargs):
            state["calls"].append(argv[1:])
            if argv[1:3] == ["service", "status"]:
                return types.SimpleNamespace(returncode=0 if service else 1, stdout="http://127.0.0.1:1\n" if service else "")
            method, path = argv[2], argv[3]
            body = None
            if path == "/api/debug/location":
                body = [{"directory": directory} for directory in state["statuses"]]
            elif path.startswith("/api/mcp?location[directory]="):
                current = state["statuses"][quote(path.split("=", 1)[1])]
                servers = [{"name": "caveman", "status": {"status": "connected"}}]
                if current:
                    servers.append({"name": "openviking", "status": {"status": current}})
                body = {"data": servers}
            elif method == "post" and "/mcp/openviking/connect?location[directory]=" in path:
                directory = quote(path.split("=", 1)[1])
                if directory not in stuck:
                    state["statuses"][directory] = "connected"
            else:
                raise AssertionError(argv)
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(body) if body is not None else "")
        return state, run

    def test_reconnect_touches_only_locations_that_lost_the_server(self):
        state, run = self.opencode({"/work/a": "failed", "/work/with space": "failed", "/work/ok": "connected",
                                    "/work/off": "disabled", "/work/none": None})
        with patch.object(self.ctl, "opencode_binary", return_value="/fixture/opencode2"), \
                patch.object(self.ctl.subprocess, "run", side_effect=run), patch.object(self.ctl.time, "sleep"):
            outcome = self.ctl.reconnect_opencode_mcp()
        connects = [call[2] for call in state["calls"] if call[1] == "post"]
        self.assertEqual(outcome, (2, []))
        self.assertEqual(connects, ["/api/experimental/mcp/openviking/connect?location[directory]=/work/a",
                                    "/api/experimental/mcp/openviking/connect?location[directory]=/work/with%20space"])
        self.assertEqual(set(state["statuses"].values()), {"connected", "disabled", None})

    def test_reconnect_reports_locations_that_stay_down(self):
        state, run = self.opencode({"/work/a": "failed", "/work/b": "failed"}, stuck=("/work/b",))
        with patch.object(self.ctl, "opencode_binary", return_value="/fixture/opencode2"), \
                patch.object(self.ctl.subprocess, "run", side_effect=run), patch.object(self.ctl.time, "sleep") as sleep:
            self.assertEqual(self.ctl.reconnect_opencode_mcp(attempts=3), (2, ["/work/b"]))
        self.assertEqual(sleep.call_count, 2)

    def test_reconnect_does_not_start_or_query_opencode_when_it_is_not_running(self):
        for binary, service in (("/fixture/opencode2", False), (None, True)):
            with self.subTest(binary=binary, service=service):
                state, run = self.opencode({"/work/a": "failed"}, service=service)
                with patch.object(self.ctl, "opencode_binary", return_value=binary), \
                        patch.object(self.ctl.subprocess, "run", side_effect=run):
                    self.assertIsNone(self.ctl.reconnect_opencode_mcp())
                self.assertFalse([call for call in state["calls"] if call[0] == "api"])

    def test_wait_ready_polls_until_the_service_answers_or_time_runs_out(self):
        answer = types.SimpleNamespace(status=200, __enter__=lambda self: self, __exit__=lambda self, *args: None)
        with patch.object(self.ctl.urllib.request, "build_opener") as builder, patch.object(self.ctl.time, "sleep") as sleep:
            builder.return_value.open.side_effect = [urllib.error.URLError("refused"), contextlib.nullcontext(answer)]
            self.assertTrue(self.ctl.wait_ready(1933, timeout=30))
            self.assertEqual(sleep.call_count, 1)
            self.assertEqual(builder.return_value.open.call_args.args[0], "http://127.0.0.1:1933/ready")
            builder.return_value.open.side_effect = urllib.error.URLError("refused")
            with patch.object(self.ctl.time, "monotonic", side_effect=[0, 1, 99]):
                self.assertFalse(self.ctl.wait_ready(1933, timeout=30))

    def test_rotate_root_key_refuses_a_public_config_without_writing(self):
        self.init()
        server = self.ctl.PRIVATE / "ov.conf"
        server.chmod(0o644)
        before = server.read_bytes()
        with patch.object(self.ctl, "service") as service:
            with self.assertRaisesRegex(ValueError, "mode 600"):
                self.ctl.rotate_root_key()
        self.assertEqual(server.read_bytes(), before)
        service.assert_not_called()

    def test_service_running_reads_launchd_and_systemd_state(self):
        loaded = types.SimpleNamespace
        with patch.object(self.ctl.platform, "system", return_value="Darwin"):
            for result, expected in ((loaded(returncode=0, stdout="\tstate = running\n"), True),
                                     (loaded(returncode=0, stdout="\tstate = waiting\n"), False),
                                     (loaded(returncode=113, stdout=""), False)):
                with self.subTest(result=result), patch.object(self.ctl, "command", return_value=result) as command:
                    self.assertIs(self.ctl.service_running(), expected)
                    self.assertEqual(command.call_args.args[0],
                                     ["launchctl", "print", "gui/" + str(os.getuid()) + "/" + self.ctl.LABEL])
        with patch.object(self.ctl.platform, "system", return_value="Linux"):
            for code, expected in ((0, True), (3, False)):
                with self.subTest(code=code), patch.object(self.ctl, "command", return_value=loaded(returncode=code)) as command:
                    self.assertIs(self.ctl.service_running(), expected)
                    self.assertEqual(command.call_args.args[0],
                                     ["systemctl", "--user", "is-active", "--quiet", self.ctl.UNIT])

    def test_rotate_root_key_is_a_controller_action(self):
        with patch.object(self.ctl, "rotate_root_key") as rotate, \
                patch.object(self.ctl.sys, "argv", ["openvikingctl", "rotate-root-key"]):
            self.ctl.main()
        rotate.assert_called_once_with()

    def test_native_mcp_fragment_uses_a_private_file_reference_not_a_key(self):
        self.init()
        path = self.ctl.PRIVATE / "ovcli.conf"
        client = self.ctl.private_json(path)
        client["api_key"] = "fixture-user-key"
        self.ctl.write_private(path, client, replace=True)
        fragment = self.ctl.mcp_config()
        text = json.dumps(fragment)
        key_file = self.ctl.PRIVATE / "mcp-user-key"
        self.assertEqual(key_file.read_text(), "fixture-user-key\n")
        self.assertEqual(key_file.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("fixture-user-key", text)
        server = fragment["mcp"]["servers"]["openviking"]
        self.assertFalse(server["oauth"])
        self.assertFalse(server["codemode"])
        self.assertEqual(server["url"], "http://127.0.0.1:1933/mcp")

    def test_native_mcp_refuses_the_incompatible_default_registration_mode(self):
        self.init()
        path = self.ctl.PRIVATE / "ovcli.conf"
        client = self.ctl.private_json(path)
        client["plugin"]["opencode"]["mcpEnabled"] = True
        self.ctl.write_private(path, client, replace=True)
        with self.assertRaisesRegex(ValueError, "mcpEnabled=false"):
            self.ctl.mcp_config()

    def test_registration_check_rejects_missing_skills_without_printing_private_payloads(self):
        self.init()
        responses = [
            {"data": [{"source": {"type": "package", "target": "@openviking/opencode-plugin@2026.10.7"}, "state": {"status": "active"}}]},
            {"data": [{"name": "openviking", "status": {"status": "connected"}}]},
            {"data": [{"id": "openviking-memory", "content": "fixture private body"}]},
        ]
        with patch.object(self.ctl.subprocess, "run") as run:
            pending = iter(responses)

            def reply(*args, **kwargs):
                json.dump(next(pending), kwargs["stdout"])
                kwargs["stdout"].flush()
                return subprocess.CompletedProcess([], 0)

            run.side_effect = reply
            with contextlib.redirect_stdout(io.StringIO()) as out:
                with self.assertRaisesRegex(ValueError, "registration check failed"):
                    self.ctl.check_opencode()
        self.assertNotIn("fixture private body", out.getvalue())

    def test_registration_check_accepts_active_hooks_native_mcp_and_four_skills(self):
        self.init()
        responses = [
            {"data": [{"source": {"type": "package", "target": "@openviking/opencode-plugin@2026.10.7"}, "state": {"status": "active"}}]},
            {"data": [{"name": "openviking", "status": {"status": "connected"}}]},
            {"data": [{"id": name, "content": "fixture private body " * 20000} for name in ("openviking-memory", "openviking-skills", "ov-experience-memory", "openviking-cleanup", "openviking-import")]},
        ]
        with patch.object(self.ctl.subprocess, "run") as run:
            pending = iter(responses)

            def reply(*args, **kwargs):
                json.dump(next(pending), kwargs["stdout"])
                kwargs["stdout"].flush()
                return subprocess.CompletedProcess([], 0)

            run.side_effect = reply
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.ctl.check_opencode()
        self.assertEqual(json.loads(out.getvalue())["missing_skills"], [])

    def test_registration_check_does_not_treat_connected_mcp_as_active_capture(self):
        self.init()
        responses = iter([
            {"data": [{"source": {"type": "package", "target": "@openviking/opencode-plugin@2026.10.7"}, "state": {"status": "failed"}}]},
            {"data": [{"name": "openviking", "status": {"status": "connected"}}]},
            {"data": [{"id": name} for name in ("openviking-memory", "openviking-skills", "ov-experience-memory", "openviking-cleanup", "openviking-import")]},
        ])

        def reply(*args, **kwargs):
            json.dump(next(responses), kwargs["stdout"])
            kwargs["stdout"].flush()
            return subprocess.CompletedProcess([], 0)

        with patch.object(self.ctl.subprocess, "run", side_effect=reply):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                with self.assertRaisesRegex(ValueError, "registration check failed"):
                    self.ctl.check_opencode()
        result = json.loads(out.getvalue())
        self.assertFalse(result["plugin_active"])
        self.assertTrue(result["mcp_connected"])

    def test_registration_check_does_not_load_server_environment(self):
        with patch.object(self.ctl.sys, "argv", ["openvikingctl", "check-opencode"]):
            with patch.object(self.ctl, "load_environment") as environment:
                with patch.object(self.ctl, "check_opencode") as check:
                    self.ctl.main()
        environment.assert_not_called()
        check.assert_called_once_with()

    def test_history_import_dispatches_the_requested_harness_without_echoing_arguments(self):
        secret = "synthetic-placeholder"
        argv = [str(CONTROLLER), "import-claude", "--source", "snapshot", "--name", "fixture", "--url", "https://fixture:" + secret + "@example.invalid"]
        with patch.object(self.ctl, "load_environment") as environment, \
                patch.object(self.ctl, "runtime", return_value=self.home / "runtime"), \
                patch.object(self.ctl, "command", return_value=subprocess.CompletedProcess(argv, 17)) as command:
            with patch.object(self.ctl.sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()) as output:
                with self.assertRaises(SystemExit) as error:
                    self.ctl.main()
        self.assertEqual(error.exception.code, 17)
        environment.assert_called_once_with()
        self.assertEqual(command.call_args.args[0][3:5], ["--harness", "claude"])
        self.assertFalse(command.call_args.kwargs["check"])
        self.assertNotIn(secret, output.getvalue())

    def test_memory_commands_dispatch_to_the_matching_subcommand_of_one_helper(self):
        for action, subcommand in (("import-memory", "files"), ("export-oc2", "oc2")):
            with self.subTest(action=action):
                argv = [str(CONTROLLER), action, "--name", "fixture"]
                with patch.object(self.ctl, "load_environment"), \
                        patch.object(self.ctl, "runtime", return_value=self.home / "runtime"), \
                        patch.object(self.ctl, "command", return_value=subprocess.CompletedProcess(argv, 0)) as command:
                    with patch.object(self.ctl.sys, "argv", argv):
                        with self.assertRaises(SystemExit) as error:
                            self.ctl.main()
                self.assertEqual(error.exception.code, 0)
                invoked = command.call_args.args[0]
                self.assertEqual(Path(invoked[2]).name, "memory_sources.py")
                self.assertEqual(invoked[3:], [subcommand, "--name", "fixture"])
                self.assertFalse(command.call_args.kwargs["check"])

    def test_run_enforces_loopback_and_private_working_directory(self):
        self.init()
        with patch.object(self.ctl.os, "execv") as execute:
            with patch.object(self.ctl.os, "chdir") as chdir:
                with patch.object(self.ctl.sys, "argv", ["openvikingctl", "run"]):
                    self.ctl.main()
        chdir.assert_called_once_with(self.ctl.PRIVATE)
        args = execute.call_args.args[1]
        self.assertEqual(args[-2:], ["run", str(self.ctl.PRIVATE / "ov.conf")])
        self.assertEqual(args[1], str(self.ctl.EXAMPLES / "runtime.py"))

    def test_guided_setup_decline_has_no_private_or_service_changes(self):
        with patch.object(self.ctl.sys.stdin, "isatty", return_value=True):
            with patch("builtins.input", return_value="n"):
                with patch.object(self.ctl, "command") as command:
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.ctl.setup("copilot")
        self.assertFalse(self.ctl.PRIVATE.exists())
        command.assert_not_called()

    def test_guided_setup_requires_foreground_consent(self):
        with patch.object(self.ctl.sys.stdin, "isatty", return_value=False):
            with self.assertRaisesRegex(ValueError, "needs a terminal"):
                self.ctl.setup("copilot")
        self.assertFalse(self.ctl.PRIVATE.exists())

    def test_setup_finds_installed_wrapper_without_the_optional_zsh_path(self):
        wrapper = self.home / ".local/bin/opencode2"
        wrapper.parent.mkdir(parents=True)
        wrapper.write_text("#!/bin/sh\nexit 0\n")
        wrapper.chmod(0o755)
        with patch.object(self.ctl.shutil, "which", return_value=None):
            self.assertEqual(self.ctl.opencode_binary(), str(wrapper))

    def test_failed_probe_leaves_fresh_capture_disabled_and_service_untouched(self):
        binary = self.ctl.runtime() / "bin/python"
        binary.parent.mkdir(parents=True)
        binary.touch()

        def command(argv, **kwargs):
            if "probe" in argv:
                raise subprocess.CalledProcessError(1, argv)
            return subprocess.CompletedProcess(argv, 0)

        with patch.object(self.ctl, "command", side_effect=command):
            with patch.object(self.ctl, "service") as service:
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(subprocess.CalledProcessError):
                        self.ctl.setup("copilot", assume_yes=True)
        self.assertFalse(self.ctl.private_json(self.ctl.PRIVATE / "ovcli.conf")["plugin"]["autoCapture"])
        service.assert_not_called()

    def test_guided_setup_verifies_registration_before_enabling_capture(self):
        binary = self.ctl.runtime() / "bin/python"
        binary.parent.mkdir(parents=True)
        binary.touch()
        events = []

        def command(argv, **kwargs):
            events.append("reload" if "/api/location/reload" in argv else "probe" if "probe" in argv else "auth")
            return subprocess.CompletedProcess(argv, 0)

        def check():
            self.assertFalse(self.ctl.private_json(self.ctl.PRIVATE / "ovcli.conf")["plugin"]["autoCapture"])
            events.append("check")

        response = io.BytesIO(b"")
        response.status = 200
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stack.enter_context(patch.object(self.ctl, "command", side_effect=command))
            stack.enter_context(patch.object(self.ctl, "service", side_effect=lambda action: events.append(action)))
            stack.enter_context(patch.object(self.ctl, "bootstrap_client", side_effect=lambda: events.append("bootstrap")))
            stack.enter_context(patch.object(self.ctl, "verify_client", side_effect=lambda: events.append("verify")))
            stack.enter_context(patch.object(self.ctl, "configure_opencode", side_effect=lambda: events.append("configure")))
            stack.enter_context(patch.object(self.ctl, "check_opencode", side_effect=check))
            stack.enter_context(patch.object(self.ctl.shutil, "which", return_value="opencode2"))
            opener = stack.enter_context(patch.object(self.ctl.urllib.request, "build_opener"))
            opener.return_value.open.return_value = response
            self.ctl.setup("copilot", assume_yes=True)
        self.assertEqual(events, ["auth", "probe", "enable", "bootstrap", "verify", "configure", "reload", "check", "reload"])
        self.assertTrue(self.ctl.private_json(self.ctl.PRIVATE / "ovcli.conf")["plugin"]["autoCapture"])

    def test_setup_provider_keys_are_available_to_native_services_not_only_the_shell(self):
        self.init("openai")
        config = self.ctl.server_config()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-provider-key"}):
            self.ctl.prepare_provider_keys(config, True)
        stored = self.ctl.private_json(self.ctl.PRIVATE / "ov.conf")
        self.assertEqual(stored["vlm"]["api_key"], "synthetic-provider-key")
        self.assertEqual(stored["embedding"]["dense"]["api_key"], "synthetic-provider-key")

    def test_authenticated_client_verification_rejects_root_and_redirects(self):
        self.init()
        path = self.ctl.PRIVATE / "ovcli.conf"
        client = self.ctl.private_json(path)
        client["api_key"] = self.ctl.server_config()["server"]["root_api_key"]
        self.ctl.write_private(path, client, replace=True)
        with patch.object(self.ctl.urllib.request, "build_opener") as builder:
            with self.assertRaisesRegex(ValueError, "not the ROOT key"):
                self.ctl.verify_client()
        builder.assert_not_called()
        client["api_key"] = "synthetic-user-key"
        self.ctl.write_private(path, client, replace=True)
        with patch.object(self.ctl.urllib.request, "build_opener") as builder:
            builder.return_value.open.return_value = io.BytesIO(b'{"status":"ok","result":["private fixture"]}')
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.ctl.verify_client()
        self.assertIsInstance(builder.call_args.args[0], self.ctl.NoRedirect)
        self.assertNotIn("private fixture", out.getvalue())

    def test_guided_ollama_skips_models_already_installed(self):
        self.init()
        config = self.ctl.server_config()
        models = [config["vlm"]["model"], config["embedding"]["dense"]["model"]]
        with patch.object(self.ctl.shutil, "which", return_value="ollama"):
            with patch.object(self.ctl.urllib.request, "build_opener") as builder:
                builder.return_value.open.return_value = io.BytesIO(b'{"models":[{"name":"nomic-embed-text:v1.5"}]}')
                with patch.object(self.ctl, "command") as command:
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.ctl.prepare_ollama(config, models, True)
        command.assert_not_called()

    def test_failed_setup_rerun_preserves_existing_models_and_active_capture(self):
        self.init("copilot-ollama")
        path = self.ctl.PRIVATE / "ovcli.conf"
        client = self.ctl.private_json(path)
        client["plugin"]["autoCapture"] = True
        client["api_key"] = "synthetic-existing-key"
        self.ctl.write_private(path, client, replace=True)
        before = (path.read_bytes(), (self.ctl.PRIVATE / "ov.conf").read_bytes())
        binary = self.ctl.runtime() / "bin/python"
        binary.parent.mkdir(parents=True)
        binary.touch()
        with patch.object(self.ctl, "prepare_ollama"):
            with patch.object(self.ctl, "command", side_effect=subprocess.CalledProcessError(1, "synthetic-failure")):
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(subprocess.CalledProcessError):
                        self.ctl.setup("copilot", assume_yes=True)
        self.assertEqual(before, (path.read_bytes(), (self.ctl.PRIVATE / "ov.conf").read_bytes()))

    def test_mcp_merge_preserves_comments_settings_and_private_backup(self):
        self.init()
        client = self.ctl.private_json(self.ctl.PRIVATE / "ovcli.conf")
        client["api_key"] = "synthetic-user-key"
        self.ctl.write_private(self.ctl.PRIVATE / "ovcli.conf", client, replace=True)
        path = self.home / ".config/opencode/opencode.jsonc"
        path.parent.mkdir(parents=True)
        original = '// keep header\n{"model":"fixture/model", "mcp": {"servers": {"other": {"url":"https://example.invalid"},},}, "permissions": [/* keep */ {"effect":"deny"},],}\n'
        path.write_text(original)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.ctl.configure_opencode()
            first = path.read_bytes()
            self.ctl.configure_opencode()
        self.assertEqual(first, path.read_bytes())
        self.assertIn('"model":"fixture/model"', path.read_text())
        self.assertIn('/* keep */', path.read_text())
        self.assertIn('"other": {"url":"https://example.invalid"}', path.read_text())
        self.assertNotIn("synthetic-user-key", path.read_text() + out.getvalue())
        backups = list((self.ctl.PRIVATE / "backups").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), original)
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)


class OpenVikingConfigMergeTest(unittest.TestCase):
    def setUp(self):
        self.helper = load_module("openviking_opencode_config", ASSETS / "readonly_opencode_config.py")
        self.server = {"type": "remote", "url": "http://127.0.0.1:1933/mcp", "oauth": False, "codemode": False}

    def test_jsonc_shapes_round_trip_without_rewriting_other_fields(self):
        cases = ['{}', '{ /* root */ }', '{"mcp":{}}', '{"mcp":{"servers":{}}}',
                 '{"mcp":{"timeout":{"startup":45000},"servers":{"example":{"url":"https://example.invalid"},},},}',
                 '{"settings":{"quoted":"brace } and comma , and \\\" quote", "array":[1,true,null,]},// keep\n}',
                 '{"model":"model" /* before trailing comma */, /* after */}']
        for text in cases:
            with self.subTest(text=text):
                previous = self.helper.decode(text)
                updated = self.helper.merge(text, self.server)
                parsed = self.helper.decode(updated)
                parsed["mcp"]["servers"].pop("openviking")
                if "servers" not in previous.get("mcp", {}):
                    parsed["mcp"].pop("servers")
                if "mcp" not in previous:
                    parsed.pop("mcp")
                self.assertEqual(parsed, previous)
                self.assertEqual(updated, self.helper.merge(updated, self.server))

    def test_existing_different_mcp_and_ambiguous_or_invalid_jsonc_fail_closed(self):
        for text in ['{"mcp":{"servers":{"openviking":{"url":"http://127.0.0.1:9/mcp"}}}}',
                     '{"mcp":{}, "mcp":{}}', '{"mcp":null}', '{"mcp":{"servers":[]}}',
                     '{"key":,}', '[]', '{"key":1,,}']:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    self.helper.merge(text, self.server)


class OpenVikingRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.helper = load_module("openviking_runtime", ASSETS / "readonly_runtime.py")

    def test_other_providers_need_no_copilot_authentication(self):
        with patch.dict(os.sys.modules, {"litellm": None}):
            self.helper.prepare_models({"vlm": {"model": "ollama_chat/fixture"}})

    def test_authenticated_inventory_selects_responses_chat_and_embeddings(self):
        with tempfile.TemporaryDirectory() as directory:
            token = Path(directory) / "access-token"
            token.write_text("synthetic-token")
            auth = types.SimpleNamespace(access_token_file=token, get_api_key=lambda: "synthetic-provider-key",
                                         get_api_base=lambda: "https://api.githubcopilot.com")
            calls = []
            fake_litellm = types.ModuleType("litellm")
            fake_litellm.register_model = calls.append
            modules = {"litellm": fake_litellm,
                       "litellm.llms.github_copilot.authenticator": types.SimpleNamespace(Authenticator=lambda: auth),
                       "litellm.llms.github_copilot.common_utils": types.SimpleNamespace(
                           DEFAULT_GITHUB_COPILOT_API_BASE="https://api.githubcopilot.com",
                           get_copilot_default_headers=lambda key: {"Authorization": "Bearer " + key})}
            inventory = {"data": [{"id": "responses-model", "supported_endpoints": ["/responses"], "capabilities": {"type": "chat"}},
                                  {"id": "chat-model", "supported_endpoints": ["/chat/completions"]},
                                  {"id": "embed-model", "policy": None, "supported_endpoints": None, "capabilities": {"type": "embeddings"}}]}
            with patch.dict(os.sys.modules, modules):
                with patch.object(self.helper.urllib.request, "build_opener") as builder:
                    for model, mode in (("responses-model", "responses"), ("chat-model", "chat"), ("embed-model", "embedding")):
                        builder.return_value.open.return_value = io.BytesIO(json.dumps(inventory).encode())
                        self.helper.prepare_models({"vlm": {"model": "github_copilot/" + model}})
                        self.assertEqual(calls[-1]["github_copilot/" + model]["mode"], mode)
                    self.assertIsInstance(builder.call_args.args[0], self.helper.NoRedirect)
                    builder.return_value.open.return_value = io.BytesIO(json.dumps(inventory).encode())
                    with self.assertRaisesRegex(ValueError, "unavailable"):
                        self.helper.prepare_models({"vlm": {"model": "github_copilot/missing"}})
                    token.write_text("")
                    with self.assertRaisesRegex(ValueError, "login missing"):
                        self.helper.prepare_models({"vlm": {"model": "github_copilot/responses-model"}})

    @contextlib.contextmanager
    def copilot(self, token_text="synthetic-token", get_api_key=lambda: "synthetic-provider-key",
                api_base="https://api.githubcopilot.com"):
        with tempfile.TemporaryDirectory() as directory:
            token = Path(directory) / "access-token"
            token.write_text(token_text)
            auth = types.SimpleNamespace(access_token_file=token, get_api_key=get_api_key,
                                         get_api_base=lambda: api_base)
            calls = []
            fake_litellm = types.ModuleType("litellm")
            fake_litellm.register_model = calls.append
            modules = {"litellm": fake_litellm,
                       "litellm.llms.github_copilot.authenticator": types.SimpleNamespace(Authenticator=lambda: auth),
                       "litellm.llms.github_copilot.common_utils": types.SimpleNamespace(
                           DEFAULT_GITHUB_COPILOT_API_BASE="https://api.githubcopilot.com",
                           get_copilot_default_headers=lambda key: {"Authorization": "Bearer " + key})}
            with patch.dict(os.sys.modules, modules), \
                    patch.object(self.helper.urllib.request, "build_opener") as builder:
                yield builder, calls

    def test_run_starts_without_an_unavailable_model_and_says_so(self):
        inventory = {"data": [{"id": "chat-model", "supported_endpoints": ["/chat/completions"]},
                              {"id": "off-model", "policy": {"state": "disabled"}}]}
        config = {"vlm": {"model": "github_copilot/off-model"},
                  "embedding": {"dense": {"model": "github_copilot/chat-model"}}}
        with self.copilot() as (builder, calls):
            builder.return_value.open.side_effect = lambda *_, **__: io.BytesIO(json.dumps(inventory).encode())
            with self.assertRaisesRegex(ValueError, "unavailable.*off-model"):
                self.helper.prepare_models(config)
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.helper.prepare_models(config, strict=False)
            self.assertIn("off-model", errors.getvalue())
            self.assertEqual([next(iter(call)) for call in calls], ["github_copilot/chat-model"])

    def test_run_starts_when_the_inventory_or_token_exchange_fails(self):
        config = {"vlm": {"model": "github_copilot/chat-model"}}
        with self.copilot() as (builder, calls):
            builder.return_value.open.side_effect = urllib.error.URLError("offline")
            with self.assertRaises(urllib.error.URLError):
                self.helper.prepare_models(config)
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.helper.prepare_models(config, strict=False)
            self.assertIn("URLError", errors.getvalue())
            self.assertEqual(calls, [])
        def exchange():
            raise TimeoutError("synthetic-secret-detail")
        with self.copilot(get_api_key=exchange) as (builder, calls):
            with self.assertRaises(TimeoutError):
                self.helper.prepare_models(config)
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.helper.prepare_models(config, strict=False)
            self.assertIn("TimeoutError", errors.getvalue())
            self.assertNotIn("synthetic-secret-detail", errors.getvalue())
            builder.return_value.open.assert_not_called()

    def test_run_still_requires_login_and_an_https_inventory_endpoint(self):
        config = {"vlm": {"model": "github_copilot/chat-model"}}
        with self.copilot(token_text="") as (builder, calls):
            with self.assertRaisesRegex(ValueError, "login missing"):
                self.helper.prepare_models(config, strict=False)
        with self.copilot(api_base="http://api.githubcopilot.com") as (builder, calls):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                self.helper.prepare_models(config, strict=False)
            builder.return_value.open.assert_not_called()

    def test_only_the_service_run_action_is_lenient(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ov.conf"
            path.write_text(json.dumps({"server": {"port": 1933}}))
            bootstrap = types.SimpleNamespace(main=lambda: None)
            modules = {"openviking_cli": types.ModuleType("openviking_cli"),
                       "openviking_cli.server_bootstrap": bootstrap}
            for action, strict in (("run", False), ("probe", True), ("bogus", True)):
                with self.subTest(action=action), patch.dict(os.environ), \
                        patch.dict(os.sys.modules, modules), \
                        patch.object(os.sys, "argv", ["runtime.py", action, str(path)]), \
                        patch.object(self.helper, "prepare_models") as prepare:
                    if action == "bogus":
                        with self.assertRaisesRegex(ValueError, "unknown runtime action"):
                            self.helper.main()
                    elif action == "probe":
                        with patch.dict(os.sys.modules, {"openviking_cli.utils.config.open_viking_config": None}), \
                                self.assertRaises(ImportError):
                            self.helper.main()
                    else:
                        self.helper.main()
                    prepare.assert_called_once()
                    self.assertEqual(prepare.call_args.kwargs, {"strict": strict})


class OpenVikingRenderTest(unittest.TestCase):
    def render(self, relative, features, os_name="darwin"):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.toml"
            config.write_text('[data]\ncomponentSelection="5"\naiSelection="' + features + '"\npalette="dracula"\n[data.components.ai]\n' + '\n'.join(name + '=true' for name in features.split()) + '\n')
            result = subprocess.run(["chezmoi", "execute-template", "--source", str(REPO), "--config", str(config), "--override-data", json.dumps({"chezmoi": {"os": os_name, "homeDir": "/home/example"}})], input=(REPO / relative).read_text(), text=True, capture_output=True, check=True)
            return result.stdout

    def test_init_picker_has_an_independent_opt_in_without_reusing_legacy_seven(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.toml"
            for selection, wanted in (("openviking", True), ("8", True), ("opencode", False), ("7", False)):
                config.write_text('[data]\ncomponentSelection="5"\naiSelection="' + selection + '"\npalette="dracula"\n')
                result = subprocess.run(["chezmoi", "execute-template", "--init", "--source", str(REPO), "--config", str(config)], input=(REPO / "home/.chezmoi.toml.tmpl").read_text(), text=True, capture_output=True, check=True, env=dict(os.environ, DOTFILES_NO_TUI="1", DOTFILES_INSTALL_MODE="configs"))
                import tomllib
                features = tomllib.loads(result.stdout)["data"]["components"]["ai"]
                self.assertEqual(features["openviking"], wanted)
                if wanted:
                    self.assertFalse(features["opencode"])

    def test_macos_service_is_valid_plist_and_contains_no_credentials(self):
        rendered = self.render("home/Library/LaunchAgents/io.github.crag-h4k.dotfiles.openviking.plist.tmpl", "openviking")
        service = plistlib.loads(rendered.encode())
        self.assertEqual(service["ProgramArguments"][-1], "run")
        self.assertEqual(service["Umask"], 63)
        self.assertTrue(service["Disabled"])
        self.assertNotIn("api_key", rendered)

    def test_file_gates_keep_private_state_ignored_on_both_platforms(self):
        for os_name in ("darwin", "linux"):
            for selected in ("", "openviking"):
                with self.subTest(os_name=os_name, selected=selected):
                    rendered = self.render("home/.chezmoiignore", selected, os_name)
                    lines = rendered.splitlines()
                    self.assertIn(".openviking", lines)
                    self.assertEqual(".local/bin/openvikingctl" in lines, not bool(selected))
                    self.assertEqual("Library/LaunchAgents/io.github.crag-h4k.dotfiles.openviking.plist" in lines,
                                     os_name != "darwin" or not selected)
                    self.assertEqual(".config/systemd/user/dotfiles-openviking.service" in lines,
                                     os_name != "linux" or not selected)

    def test_plugin_registration_is_selected_and_retired_without_dropping_local_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "merge.py"
            script.write_text(self.render("home/dot_config/opencode/modify_opencode.jsonc.tmpl", "openviking opencode"))
            first = subprocess.run([os.sys.executable, str(script)], input='{\n  "plugins": ["local-plugin"]\n}\n', text=True, capture_output=True, check=True).stdout
            self.assertIn('"@openviking/opencode-plugin@2026.10.7"', first)
            script.write_text(self.render("home/dot_config/opencode/modify_opencode.jsonc.tmpl", "opencode"))
            second = subprocess.run([os.sys.executable, str(script)], input=first, text=True, capture_output=True, check=True).stdout
            self.assertNotIn('"@openviking/opencode-plugin@2026.10.7"', second)
            self.assertIn('"local-plugin"', second)


class OpenVikingBenchmarkTest(unittest.TestCase):
    def setUp(self):
        self.bench = load_module("openviking_benchmark", REPO / "scripts/benchmark-openviking.py")

    def test_first_failure_is_not_relabelled_as_a_successful_cold_request(self):
        error = urllib.error.HTTPError("http://127.0.0.1:1933", 503, "fixture", {}, None)
        response = io.BytesIO(b'{"result": {"abstract": "fixture marker"}}')
        with patch.object(self.bench.urllib.request, "build_opener") as builder:
            builder.return_value.open.side_effect = [error, response]
            result = self.bench.measure({"url": "http://127.0.0.1:1933", "api_key": "fixture"},
                                        [{"query": "fixture query", "expected": "fixture marker"}], 2, 1)
        error.close()
        self.assertIsNone(result["first_request_ms"])
        self.assertIsNotNone(result["warm_p50_ms"])
        self.assertEqual(result["expected_marker_hit_rate"], 0.5)
        self.assertIsNone(result["samples"][0]["server_ms"])
        self.assertNotIn("fixture query", json.dumps(result))
        self.assertNotIn("fixture marker", json.dumps(result))

    def test_remote_plaintext_and_url_credentials_are_rejected(self):
        for url in ("http://example.invalid", "https://user:password@example.invalid", "http://127.0.0.1:1933?key=fixture"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    self.bench.measure({"url": url, "api_key": "fixture"}, [], 1, 1)


class OpenVikingInstallerTest(unittest.TestCase):
    def run_installer(self, version):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            home.mkdir()
            (root / "tools").mkdir()
            (root / "tools/uv").write_text('#!/bin/sh\nexit 1\n')
            (root / "tools/uv").chmod(0o755)
            return subprocess.run(["/bin/bash", str(REPO / "scripts/install-openviking.sh")],
                                  env=dict(os.environ, HOME=str(home), PATH=str(root / "tools") + ':' + os.environ['PATH'],
                                           INSTALL_AI_OPENVIKING="true", OPENVIKING_INSTALL_ROOT=str(root / "runtime"),
                                           OPENVIKING_VERSION=version),
                                  capture_output=True, text=True)

    def test_exact_release_versions_with_three_or_four_components_pass_validation(self):
        for version in ("0.4.23", "0.5.1.1", "0.5.8"):
            self.assertNotIn("exact release version", self.run_installer(version).stderr)

    def test_floating_and_malformed_versions_are_refused_before_any_install(self):
        for version in ("latest", "0.5", "0.5.1.1.1", "0.5.1.1-rc1"):
            result = self.run_installer(version)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("exact release version", result.stderr)

    def test_disabled_component_has_no_package_or_filesystem_side_effects(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            home.mkdir()
            subprocess.run(["/bin/bash", str(REPO / "scripts/install-openviking.sh")],
                           env=dict(os.environ, HOME=str(home), INSTALL_AI_OPENVIKING="false"),
                           capture_output=True, check=True)
            self.assertEqual(list(home.iterdir()), [])

    def test_unavailable_installer_preserves_an_existing_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            home.mkdir()
            runtime = root / "runtime"
            previous = runtime / "previous"
            previous.mkdir(parents=True)
            (runtime / "current").symlink_to(previous)
            tools = root / "tools"
            tools.mkdir()
            (tools / "uv").write_text('#!/bin/sh\nexit 1\n')
            (tools / "uv").chmod(0o755)
            result = subprocess.run(["/bin/bash", str(REPO / "scripts/install-openviking.sh")],
                                    env=dict(os.environ, HOME=str(home), PATH=str(tools) + ':' + os.environ['PATH'],
                                             INSTALL_AI_OPENVIKING="true", OPENVIKING_INSTALL_ROOT=str(runtime)),
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((runtime / "current").resolve(), previous.resolve())
            self.assertFalse((home / ".openviking/runtime.json").exists())


if __name__ == "__main__":
    unittest.main()
