# tests/test_openviking_upgrade.py
"""Guarded OpenViking upgrades against disposable stores and service stubs."""

import contextlib
import fcntl
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.request

from tests.test_openviking import ASSETS, REPO, load_module


UPGRADE = REPO / "scripts/openviking-upgrade.py"
try:
    HAS_CANDIDATE = importlib.metadata.version("openviking") == "0.5.8"
except importlib.metadata.PackageNotFoundError:
    HAS_CANDIDATE = False


class FakeService:
    def __init__(self, events, running=True):
        self.events = events
        self.running = running
        self.is_stopped = not running
        self.start_error = None
        self.stop_error = None

    def stop(self):
        self.events.append("stop")
        self.is_stopped = True
        if self.stop_error:
            raise self.stop_error

    def stopped(self):
        return self.is_stopped

    def start(self):
        self.events.append("start")
        if self.start_error:
            raise self.start_error
        self.is_stopped = False


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "home"
        self.private = self.home / ".openviking"
        self.workspace = self.private / "data"
        self.workspace.mkdir(parents=True)
        self.config = self.private / "ov.conf"
        self.client = self.private / "ovcli.conf"
        self.config.write_text(json.dumps({
            "server": {"host": "127.0.0.1", "port": 1933, "auth_mode": "api_key", "root_api_key": "fixture"},
            "storage": {"workspace": "./data", "agfs": {"backend": "local"}, "vectordb": {"backend": "local"}},
        }))
        self.client.write_text('{"url":"http://127.0.0.1:1933","api_key":"fixture-user"}')
        self.config.chmod(0o600)
        self.client.chmod(0o600)
        (self.workspace / "fact.txt").write_text("original memory")
        self.runtime = self.home / "runtime"
        self.old = self.runtime / "releases/0.5.1.1.old"
        self.stage = self.runtime / "releases/0.5.8.new"
        self.old.mkdir(parents=True)
        self.stage.mkdir(parents=True)
        (self.stage / "bin").mkdir()
        for name in ("python", "openviking-server"):
            binary = self.stage / "bin" / name
            binary.write_text("#!/bin/sh\nexit 0\n")
            binary.chmod(0o755)
        self.current = self.runtime / "current"
        self.current.symlink_to(self.old)
        (self.private / "runtime.json").write_text(json.dumps({"install_root": str(self.runtime)}))
        (self.private / "runtime.json").chmod(0o600)
        self.events = []
        self.service = FakeService(self.events)
        self.ctl = SimpleNamespace(
            HOME=self.home,
            PRIVATE=self.private,
            config_path=lambda: self.config,
            server_config=lambda: json.loads(self.config.read_text()),
            private_json=lambda path: json.loads(path.read_text()),
            runtime=lambda: self.current,
        )
        self.upgrade = load_module("openviking_upgrade", UPGRADE)
        self.environment = patch.dict(os.environ, {"HOME": str(self.home), "PATH": os.environ["PATH"]}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.umask = os.umask(0o077)
        self.addCleanup(os.umask, self.umask)

    def run_upgrade(self):
        module = self.upgrade
        real_backup = module.backup
        real_set_current = module.set_current

        def do_backup(*args):
            self.events.append("backup")
            return real_backup(*args)

        def do_activate(*args):
            self.events.append("activate")
            return real_set_current(*args)

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(module, "controller", return_value=self.ctl))
            stack.enter_context(patch.object(module, "validate_candidate_config"))
            stack.enter_context(patch.object(module, "inspect_service", return_value=self.service))
            stack.enter_context(patch.object(module, "verify_other_servers"))
            stack.enter_context(patch.object(module, "verify_lock_protocol"))
            stack.enter_context(patch.object(module, "verify_active_lock"))
            stack.enter_context(patch.object(module, "installed_version", return_value="0.5.1.1"))
            stack.enter_context(patch.object(module, "service_version", return_value="0.5.1.1"))
            stack.enter_context(patch.object(module, "drain", side_effect=lambda *args: self.events.append("drain") or self.client))
            stack.enter_context(patch.object(module, "backup", side_effect=do_backup))
            stack.enter_context(patch.object(module, "set_current", side_effect=do_activate))
            stack.enter_context(patch.object(module, "verify_started", side_effect=lambda *args: self.events.append("verify")))
            module.upgrade(self.stage, self.current, "0.5.8")

    def backup(self):
        directories = list((self.home / "openviking-backups").iterdir())
        self.assertEqual(len(directories), 1)
        return directories[0]

    def test_running_service_is_drained_backed_up_switched_and_restarted(self):
        self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "activate", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.stage)
        backup = self.backup()
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        manifest = json.loads((backup / "manifest.json").read_text())
        self.assertEqual(manifest["previous_runtime"], str(self.old))
        self.assertEqual(manifest["target_version"], "0.5.8")
        archive = backup / manifest["archives"][0]["archive"]
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), manifest["archives"][0]["sha256"])
        with tarfile.open(archive) as saved:
            self.assertEqual(saved.extractfile(".openviking/data/fact.txt").read(), b"original memory")

    def test_upgrade_with_symlinked_home_parent_preserves_and_records_state(self):
        alias = self.root / "linked-home"
        alias.symlink_to(self.home, target_is_directory=True)
        self.home = alias
        self.private = self.home / ".openviking"
        self.workspace = self.private / "data"
        self.config = self.private / "ov.conf"
        self.client = self.private / "ovcli.conf"
        self.runtime = self.home / "runtime"
        self.old = self.runtime / "releases/0.5.1.1.old"
        self.stage = self.runtime / "releases/0.5.8.new"
        self.current = self.runtime / "current"
        self.ctl.HOME = self.home
        self.ctl.PRIVATE = self.private
        os.environ["HOME"] = str(self.home)

        self.run_upgrade()

        self.assertEqual(self.current.resolve(), self.stage.resolve())
        self.assertEqual((self.workspace / "fact.txt").read_text(), "original memory")
        manifest = json.loads((self.backup() / "manifest.json").read_text())
        self.assertEqual(manifest["previous_runtime"], str(self.old.resolve()))
        self.assertEqual({row["source"] for row in manifest["archives"]}, {str(self.private.resolve())})

    def test_running_process_releases_lock_before_backup_and_restarts_new_release(self):
        server = self.root / "server.py"
        # HTTPServer resolves 127.0.0.1 between bind() and listen(). That reverse
        # lookup can stall for 30 seconds on macOS 15 runners, so skip it.
        server.write_text(
            "import fcntl, json, socketserver, sys\n"
            "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
            "lock = open(sys.argv[1], 'a+')\n"
            "fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
            "class Handler(BaseHTTPRequestHandler):\n"
            " def log_message(self, *args): pass\n"
            " def do_GET(self):\n"
            "  body = json.dumps({'status':'ready', 'version':sys.argv[3]}).encode()\n"
            "  self.send_response(200); self.end_headers(); self.wfile.write(body)\n"
            "class Server(HTTPServer):\n"
            " def server_bind(self): socketserver.TCPServer.server_bind(self)\n"
            "Server(('127.0.0.1', int(sys.argv[2])), Handler).serve_forever()\n"
        )
        for release in (self.old, self.stage):
            binary = release / "bin/ov"
            binary.parent.mkdir(exist_ok=True)
            binary.write_text(
                "#!/bin/sh\n"
                "if [ \"$1\" = wait ]; then printf '{\"ok\":true}\\n'; "
                "else printf 'CLI: 0.5.8\\nServer: 0.5.8\\n'; fi\n"
            )
            binary.chmod(0o755)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        config = json.loads(self.config.read_text())
        config["server"]["port"] = port
        self.config.write_text(json.dumps(config))
        self.client.write_text(json.dumps({"url": f"http://127.0.0.1:{port}", "api_key": "fixture-user"}))

        class ProcessService:
            running = True

            def __init__(inner):
                inner.process = None

            def start_version(inner, version):
                inner.process = subprocess.Popen(
                    [sys.executable, str(server), str(self.workspace / ".openviking.lock"), str(port), version],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                )
                deadline = time.monotonic() + 10
                last_error = None
                while time.monotonic() < deadline:
                    if inner.process.poll() is not None:
                        raise RuntimeError("fixture service exited: " + inner.process.stderr.read().decode())
                    try:
                        with self.upgrade.LOOPBACK_OPENER.open(f"http://127.0.0.1:{port}/ready", timeout=0.2):
                            return
                    except OSError as error:
                        last_error = error
                        time.sleep(0.02)
                raise TimeoutError(f"fixture service did not start: {last_error}") from last_error

            def stop(inner):
                inner.process.terminate()
                inner.process.wait(timeout=10)
                if inner.process.stderr:
                    inner.process.stderr.close()

            def stopped(inner):
                return inner.process.poll() is not None

            def start(inner):
                inner.start_version("0.5.8")

            def close(inner):
                if inner.process and inner.process.poll() is None:
                    inner.process.terminate()
                    inner.process.wait(timeout=10)
                if inner.process and inner.process.stderr:
                    inner.process.stderr.close()

        service = ProcessService()
        self.addCleanup(service.close)
        proxy = socket.socket()
        self.addCleanup(proxy.close)
        proxy.bind(("127.0.0.1", 0))
        proxy_url = f"http://127.0.0.1:{proxy.getsockname()[1]}"
        proxy_opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy_url}))
        module = self.upgrade
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(urllib.request, "_opener", proxy_opener))
            stack.enter_context(patch.object(urllib.request, "proxy_bypass", return_value=False))
            service.start_version("0.5.1.1")
            stack.enter_context(patch.object(module, "controller", return_value=self.ctl))
            stack.enter_context(patch.object(module, "validate_candidate_config"))
            stack.enter_context(patch.object(module, "inspect_service", return_value=service))
            stack.enter_context(patch.object(module, "verify_other_servers"))
            stack.enter_context(patch.object(module, "verify_lock_protocol"))
            stack.enter_context(patch.object(module, "installed_version", return_value="0.5.1.1"))
            module.upgrade(self.stage, self.current, "0.5.8")
        self.assertEqual(self.current.resolve(), self.stage)
        self.assertFalse(service.stopped())
        self.assertEqual((self.workspace / "fact.txt").read_text(), "original memory")
        self.backup()

    def test_inactive_service_is_not_started(self):
        self.service = FakeService(self.events, running=False)
        self.run_upgrade()
        self.assertEqual(self.events, ["backup", "activate"])
        self.assertEqual(self.current.resolve(), self.stage)
        self.backup()

    def test_workspace_lock_contention_keeps_old_runtime_and_restarts_old_service(self):
        lock = self.workspace / ".openviking.lock"
        with lock.open("w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(RuntimeError, "another process"):
                self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)
        self.assertFalse((self.home / "openviking-backups").exists())

    def test_concurrent_upgrade_fails_before_stopping(self):
        with self.upgrade.file_lock(self.runtime / ".upgrade.lock", "already running"):
            with self.assertRaisesRegex(RuntimeError, "another OpenViking upgrade"):
                self.run_upgrade()
        self.assertEqual(self.events, [])
        self.assertEqual(self.current.resolve(), self.old)

    def test_incomplete_staged_release_never_stops_the_service(self):
        (self.stage / "bin/openviking-server").unlink()
        with self.assertRaisesRegex(RuntimeError, "missing a required executable"):
            self.run_upgrade()
        self.assertEqual(self.events, [])
        self.assertEqual(self.current.resolve(), self.old)

    def test_workspace_lock_blocks_another_process(self):
        with self.upgrade.workspace_lock(self.workspace):
            script = (
                "import fcntl, sys\n"
                "with open(sys.argv[1], 'r+') as f:\n"
                " try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
                " except BlockingIOError: sys.exit(42)\n"
            )
            result = subprocess.run([sys.executable, "-c", script, str(self.workspace / ".openviking.lock")])
            self.assertEqual(result.returncode, 42)

    def test_running_service_must_hold_its_workspace_lock(self):
        (self.workspace / ".openviking.lock").touch()
        with self.assertRaisesRegex(RuntimeError, "not holding"):
            self.upgrade.verify_active_lock(self.workspace)
        with self.upgrade.workspace_lock(self.workspace):
            self.upgrade.verify_active_lock(self.workspace)

    def test_unrecognized_lock_protocol_fails_before_stopping(self):
        with patch.object(self.upgrade, "controller", return_value=self.ctl):
            with patch.object(self.upgrade, "validate_candidate_config"):
                with patch.object(self.upgrade, "inspect_service", return_value=self.service):
                    with patch.object(self.upgrade, "verify_other_servers"):
                        with patch.object(self.upgrade, "verify_lock_protocol", side_effect=RuntimeError("unsupported lock")):
                            with self.assertRaisesRegex(RuntimeError, "unsupported lock"):
                                self.upgrade.upgrade(self.stage, self.current, "0.5.8")
        self.assertEqual(self.events, [])
        self.assertEqual(self.current.resolve(), self.old)

    def test_running_server_version_mismatch_fails_before_stopping(self):
        module = self.upgrade
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(module, "controller", return_value=self.ctl))
            stack.enter_context(patch.object(module, "validate_candidate_config"))
            stack.enter_context(patch.object(module, "inspect_service", return_value=self.service))
            stack.enter_context(patch.object(module, "verify_other_servers"))
            stack.enter_context(patch.object(module, "verify_lock_protocol"))
            stack.enter_context(patch.object(module, "verify_active_lock"))
            stack.enter_context(patch.object(module, "installed_version", return_value="0.5.1.1"))
            stack.enter_context(patch.object(module, "service_version", return_value="0.4.23"))
            with self.assertRaisesRegex(RuntimeError, "versions differ"):
                module.upgrade(self.stage, self.current, "0.5.8")
        self.assertEqual(self.events, [])
        self.assertEqual(self.current.resolve(), self.old)

    def test_running_service_with_different_runtime_record_fails_before_stopping(self):
        (self.private / "runtime.json").write_text(json.dumps({"install_root": str(self.root / "other")}))
        with self.assertRaisesRegex(RuntimeError, "different runtime roots"):
            self.run_upgrade()
        self.assertEqual(self.events, [])
        self.assertEqual(self.current.resolve(), self.old)

    def test_backup_failure_keeps_old_runtime_and_restarts_old_service(self):
        with patch.object(self.upgrade, "backup", side_effect=OSError("fixture backup failure")):
            with self.assertRaisesRegex(OSError, "fixture backup failure"):
                self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)
        self.assertEqual((self.workspace / "fact.txt").read_text(), "original memory")

    def test_interruption_during_backup_restarts_the_previous_service(self):
        with patch.object(self.upgrade, "backup", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)

    def test_interruption_immediately_after_pointer_swap_restores_old_runtime(self):
        original = self.upgrade.set_current

        def swap_then_interrupt(current, target):
            original(current, target)
            if target == self.stage:
                raise KeyboardInterrupt

        with patch.object(self.upgrade, "set_current", side_effect=swap_then_interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "activate", "activate", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)
        self.backup()

    def test_interruption_after_committed_activation_does_not_restore_over_new_state(self):
        original_lock = self.upgrade.workspace_lock

        @contextlib.contextmanager
        def interrupt_after_activation(workspace):
            with original_lock(workspace):
                yield
                raise KeyboardInterrupt

        with patch.object(self.upgrade, "workspace_lock", side_effect=interrupt_after_activation):
            with self.assertRaises(KeyboardInterrupt):
                self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "activate"])
        self.assertEqual(self.current.resolve(), self.stage)
        self.backup()

    def test_stop_error_after_shutdown_restarts_the_previous_service(self):
        self.service.stop_error = RuntimeError("fixture stop error")
        with self.assertRaisesRegex(RuntimeError, "fixture stop error"):
            self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)

    def test_failed_new_start_keeps_backup_and_never_restores_over_data(self):
        self.service.start_error = RuntimeError("fixture start error")
        with self.assertRaisesRegex(RuntimeError, "fixture start error"):
            self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "activate", "start"])
        self.assertEqual(self.current.resolve(), self.stage)
        self.assertEqual((self.workspace / "fact.txt").read_text(), "original memory")
        self.backup()

    def test_failed_readiness_keeps_the_new_runtime_and_backup_for_review(self):
        module = self.upgrade
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(module, "controller", return_value=self.ctl))
            stack.enter_context(patch.object(module, "validate_candidate_config"))
            stack.enter_context(patch.object(module, "inspect_service", return_value=self.service))
            stack.enter_context(patch.object(module, "verify_other_servers"))
            stack.enter_context(patch.object(module, "verify_lock_protocol"))
            stack.enter_context(patch.object(module, "verify_active_lock"))
            stack.enter_context(patch.object(module, "installed_version", return_value="0.5.1.1"))
            stack.enter_context(patch.object(module, "service_version", return_value="0.5.1.1"))
            stack.enter_context(patch.object(module, "drain", return_value=self.client))
            stack.enter_context(patch.object(module, "verify_started", side_effect=RuntimeError("not ready")))
            with self.assertRaisesRegex(RuntimeError, "not ready"):
                module.upgrade(self.stage, self.current, "0.5.8")
        self.assertEqual(self.events, ["stop", "start"])
        self.assertEqual(self.current.resolve(), self.stage)
        self.backup()

    def test_external_workspace_is_backed_up_separately(self):
        external = self.home / "-external-store"
        external.mkdir()
        (external / "external.txt").write_text("external memory")
        config = json.loads(self.config.read_text())
        config["storage"]["workspace"] = str(external)
        self.config.write_text(json.dumps(config))
        self.service = FakeService(self.events, running=False)
        self.run_upgrade()
        backup = self.backup()
        records = json.loads((backup / "manifest.json").read_text())["archives"]
        self.assertEqual({row["source"] for row in records}, {str(self.private), str(external)})
        row = next(row for row in records if row["source"] == str(external))
        with tarfile.open(backup / row["archive"]) as saved:
            self.assertEqual(saved.extractfile("-external-store/external.txt").read(), b"external memory")

    def test_remote_or_unlocked_storage_fails_before_stopping(self):
        original = json.loads(self.config.read_text())
        for change in ("remote", "unlocked"):
            with self.subTest(change=change):
                config = json.loads(json.dumps(original))
                if change == "remote":
                    config["storage"]["agfs"]["backend"] = "s3"
                else:
                    config["storage"]["skip_process_lock"] = True
                self.config.write_text(json.dumps(config))
                with self.assertRaises(RuntimeError):
                    self.run_upgrade()
                self.assertEqual(self.current.resolve(), self.old)
                self.assertEqual(self.events, [])

    def test_all_managed_starter_profiles_use_supported_local_state(self):
        for name in ("copilot", "copilot-ollama", "ollama", "openai", "codex-ollama"):
            with self.subTest(profile=name):
                config = json.loads((ASSETS / f"readonly_{name}.json").read_text())
                self.upgrade.require_local_state(config, config["storage"])

    def test_external_task_account_and_scheduler_state_is_not_silently_omitted(self):
        original = json.loads(self.config.read_text())
        cases = (
            ("task store", lambda cfg: cfg["storage"].update({"task_store": {"provider": "postgres"}})),
            ("watch store", lambda cfg: cfg["storage"].update({"watch_store": {"provider": "sqlite", "params": {"path": "/outside/watch.db"}}})),
            ("queue", lambda cfg: cfg["storage"]["agfs"].update({"queuefs": {"backend": "postgres"}})),
            ("account store", lambda cfg: cfg["server"].update({"account_store": {"provider": "mysql"}})),
            ("snapshot", lambda cfg: cfg.update({"git": {"backend": "s3"}})),
            ("expiry", lambda cfg: cfg.update({"expiry": {"sqlite": {"path": "/outside/expiry.db"}}})),
            ("session scheduling", lambda cfg: cfg.update({"memory": {"session_auto_commit": {"enabled": True}}})),
            ("memory templates", lambda cfg: cfg.update({"memory": {"custom_templates_dir": "/outside/templates"}})),
        )
        for name, change in cases:
            with self.subTest(name=name):
                config = json.loads(json.dumps(original))
                change(config)
                self.config.write_text(json.dumps(config))
                with self.assertRaisesRegex(RuntimeError, "manual upgrade"):
                    self.run_upgrade()
                self.assertEqual(self.events, [])
                self.assertEqual(self.current.resolve(), self.old)

    def test_workspace_tilde_is_resolved_without_creating_data(self):
        config = json.loads(self.config.read_text())
        config["storage"]["workspace"] = "~/custom-store"
        self.config.write_text(json.dumps(config))
        _, _, workspace = self.upgrade.read_configuration(self.ctl)
        self.assertEqual(workspace, self.home / "custom-store")
        self.assertFalse(workspace.exists())

    def test_candidate_config_failure_does_not_stop_or_switch(self):
        with patch.object(self.upgrade, "controller", return_value=self.ctl):
            with patch.object(self.upgrade, "validate_candidate_config", side_effect=RuntimeError("invalid config")):
                with self.assertRaisesRegex(RuntimeError, "invalid config"):
                    self.upgrade.upgrade(self.stage, self.current, "0.5.8")
        self.assertEqual(self.events, [])
        self.assertEqual(self.current.resolve(), self.old)

    def test_candidate_config_validation_uses_staged_interpreter_without_echoing_details(self):
        result = SimpleNamespace(returncode=1, stderr="fixture-secret")
        with patch.object(self.upgrade, "command", return_value=result) as command:
            with self.assertRaisesRegex(RuntimeError, "rejected the existing configuration") as error:
                self.upgrade.validate_candidate_config(self.stage, self.config)
        self.assertNotIn("fixture-secret", str(error.exception))
        self.assertEqual(command.call_args.args[0][0], str(self.stage / "bin/python"))
        self.assertEqual(command.call_args.args[0][-2], str(self.config))
        self.assertTrue(Path(command.call_args.args[0][-1]).is_relative_to(self.stage))
        self.assertTrue(Path(command.call_args.kwargs["env"]["OPENVIKING_CONFIG_FILE"]).is_relative_to(self.stage))

    def test_self_referential_config_is_not_validated_with_a_substituted_environment(self):
        self.config.write_text('{"storage":{"workspace":"${OPENVIKING_CONFIG_FILE}"}}')
        with self.assertRaisesRegex(RuntimeError, "self-referential"):
            self.upgrade.validate_candidate_config(self.stage, self.config)

    @unittest.skipUnless(HAS_CANDIDATE, "OpenViking 0.5.8 runtime is not installed")
    def test_candidate_validation_does_not_create_the_live_workspace(self):
        binary = self.stage / "bin/python"
        binary.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} \"$@\"\n")
        binary.chmod(0o755)
        config = json.loads((ASSETS / "readonly_copilot-ollama.json").read_text())
        config["server"]["root_api_key"] = "fixture"
        config["storage"]["workspace"] = str(self.home / "missing-workspace")
        self.config.write_text(json.dumps(config))
        self.upgrade.validate_candidate_config(self.stage, self.config)
        self.assertFalse((self.home / "missing-workspace").exists())
        self.assertEqual(list(self.stage.glob(".config-check-*")), [])

    @unittest.skipUnless(HAS_CANDIDATE, "OpenViking 0.5.8 runtime is not installed")
    def test_candidate_validation_rejects_unset_environment_references(self):
        binary = self.stage / "bin/python"
        binary.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} \"$@\"\n")
        binary.chmod(0o755)
        config = json.loads((ASSETS / "readonly_copilot-ollama.json").read_text())
        config["server"]["root_api_key"] = "fixture"
        config["vlm"]["model"] = "${OV_UPGRADE_UNSET_FIXTURE}"
        self.config.write_text(json.dumps(config))
        with self.assertRaisesRegex(RuntimeError, "rejected the existing configuration"):
            self.upgrade.validate_candidate_config(self.stage, self.config)
        self.assertEqual(list(self.stage.glob(".config-check-*")), [])

    def test_symlinked_state_fails_before_switch_and_restarts_old_service(self):
        (self.workspace / "link").symlink_to(self.root / "outside")
        with self.assertRaisesRegex(RuntimeError, "link or special file"):
            self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)

    def test_changed_source_fails_backup_verification(self):
        archive = self.root / "state.tar"
        subprocess.run(["tar", "-cf", str(archive), "-C", str(self.home), ".openviking"], check=True)
        (self.workspace / "fact.txt").write_text("changed during backup")
        with self.assertRaisesRegex(RuntimeError, "does not match"):
            self.upgrade.verify_archive(archive, self.private)

    def test_changed_permissions_fail_backup_verification(self):
        archive = self.root / "state.tar"
        subprocess.run(["tar", "-cf", str(archive), "-C", str(self.home), ".openviking"], check=True)
        fact = self.workspace / "fact.txt"
        fact.chmod(0o600 if fact.stat().st_mode & 0o777 != 0o600 else 0o644)
        with self.assertRaisesRegex(RuntimeError, "permissions do not match"):
            self.upgrade.verify_archive(archive, self.private)

    def test_macos_appledouble_entries_are_not_mistaken_for_missing_state(self):
        source = self.root / "source"
        source.mkdir()
        (source / "fact.txt").write_text("fixture")
        archive = self.root / "appledouble.tar"
        with tarfile.open(archive, "w") as saved:
            saved.add(source, arcname="source")
            for name in ("._source", "source/._fact.txt"):
                info = tarfile.TarInfo(name)
                info.size = 4
                saved.addfile(info, io.BytesIO(b"meta"))
        with patch.object(self.upgrade.platform, "system", return_value="Darwin"):
            self.upgrade.verify_archive(archive, source)

    def test_backup_destination_cannot_be_inside_the_workspace(self):
        external = self.home / "openviking-backups"
        external.mkdir()
        config = json.loads(self.config.read_text())
        config["storage"]["workspace"] = str(external)
        self.config.write_text(json.dumps(config))
        self.service = FakeService(self.events, running=False)
        with self.assertRaisesRegex(RuntimeError, "backup destination is inside"):
            self.run_upgrade()
        self.assertEqual(self.current.resolve(), self.old)

    def test_pending_client_operations_fail_before_stopping(self):
        pending = self.private / "pending"
        pending.mkdir()
        (pending / "queued.json").write_text("{}")
        with self.assertRaisesRegex(RuntimeError, "pending client operations"):
            self.run_upgrade()
        self.assertEqual(self.events, [])
        self.assertEqual(self.current.resolve(), self.old)

    def test_queue_drain_refuses_client_urls_with_credentials_or_extra_paths(self):
        urls = (
            "http://user:password@127.0.0.1:1933",
            "http://127.0.0.1:1933/other",
            "http://127.0.0.1:1933?token=fixture",
            "https://127.0.0.1:1933",
        )
        for url in urls:
            with self.subTest(url=url):
                self.client.write_text(json.dumps({"url": url, "api_key": "fixture-user"}))
                with patch.object(self.upgrade, "command") as command:
                    with self.assertRaisesRegex(RuntimeError, "authenticate to the running local service"):
                        self.upgrade.drain(self.current, self.ctl, 1933)
                command.assert_not_called()

    def test_new_pending_client_operations_abort_activation_and_restart_old_service(self):
        module = self.upgrade
        real_backup = module.backup

        def backup_and_enqueue(*args):
            result = real_backup(*args)
            pending = self.private / "pending"
            pending.mkdir()
            (pending / "queued.json").write_text("{}")
            return result

        with patch.object(module, "backup", side_effect=backup_and_enqueue):
            with self.assertRaisesRegex(RuntimeError, "pending client operations"):
                self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)
        self.backup()

    def test_changed_configuration_aborts_activation_without_overwriting_user_edit(self):
        module = self.upgrade
        real_backup = module.backup

        def backup_and_edit(*args):
            result = real_backup(*args)
            self.config.write_text('{"edited":"by user"}')
            return result

        with patch.object(module, "backup", side_effect=backup_and_edit):
            with self.assertRaisesRegex(RuntimeError, "settings changed"):
                self.run_upgrade()
        self.assertEqual(self.events, ["drain", "stop", "backup", "start", "verify"])
        self.assertEqual(self.current.resolve(), self.old)
        self.assertEqual(self.config.read_text(), '{"edited":"by user"}')
        self.backup()

    def test_fresh_install_does_not_create_state_or_start_a_service(self):
        self.config.unlink()
        self.client.unlink()
        (self.workspace / "fact.txt").unlink()
        self.workspace.rmdir()
        self.current.unlink()
        with patch.object(self.upgrade, "controller", return_value=self.ctl):
            with patch.object(self.upgrade, "listening", return_value=True):
                self.upgrade.upgrade(self.stage, self.current, "0.5.8")
        self.assertEqual(self.current.resolve(), self.stage)
        self.assertFalse((self.home / "openviking-backups").exists())
        self.assertEqual(self.events, [])

    def test_existing_data_without_config_is_not_activated(self):
        self.config.unlink()
        with patch.object(self.upgrade, "controller", return_value=self.ctl):
            with self.assertRaisesRegex(RuntimeError, "no usable configuration"):
                self.upgrade.upgrade(self.stage, self.current, "0.5.8")
        self.assertEqual(self.current.resolve(), self.old)

    def test_explicit_missing_config_is_not_treated_as_fresh_install(self):
        self.config.unlink()
        self.client.unlink()
        (self.workspace / "fact.txt").unlink()
        self.workspace.rmdir()
        self.current.unlink()
        with patch.dict(os.environ, {"OPENVIKING_CONFIG_FILE": str(self.config)}):
            with patch.object(self.upgrade, "controller", return_value=self.ctl):
                with self.assertRaisesRegex(RuntimeError, "configuration file is missing"):
                    self.upgrade.upgrade(self.stage, self.current, "0.5.8")
        self.assertFalse(self.current.exists())


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.upgrade = load_module("openviking_upgrade_service", UPGRADE)
        self.home = Path("/fixture")
        self.config = self.home / ".openviking/ov.conf"

    def mac_command(self, enabled=True, pid="123"):
        def result(args, **_kwargs):
            if args[1] == "print-disabled":
                state = "enabled" if enabled else "disabled"
                return SimpleNamespace(returncode=0, stdout=f'"{self.upgrade.LABEL}" => {state}\n')
            if args[1] == "print":
                return SimpleNamespace(returncode=0, stdout=f"state = running\npid = {pid}\n")
            if args[0] == "ps":
                helper = self.home / ".local/share/dotfiles/openviking/runtime.py"
                return SimpleNamespace(returncode=0, stdout=f"python {helper} run {self.config}\n")
            raise AssertionError(args)
        return result

    def test_macos_finds_only_the_matching_enabled_running_service(self):
        with patch.object(self.upgrade.platform, "system", return_value="Darwin"):
            with patch.object(self.upgrade, "command", side_effect=self.mac_command()):
                with patch.object(self.upgrade, "listening", return_value=True):
                    service = self.upgrade.inspect_service(1933, self.home, self.config)
        self.assertTrue(service.running)
        self.assertEqual(service.pid, 123)

    def test_macos_does_not_restart_a_disabled_or_dormant_agent(self):
        for enabled, pid in ((False, "123"), (True, "-")):
            with self.subTest(enabled=enabled, pid=pid):
                with patch.object(self.upgrade.platform, "system", return_value="Darwin"):
                    with patch.object(self.upgrade, "command", side_effect=self.mac_command(enabled, pid)):
                        with self.assertRaises(RuntimeError):
                            self.upgrade.inspect_service(1933, self.home, self.config)

    def test_unmanaged_listener_is_not_stopped(self):
        def reply(args, **_kwargs):
            if args[1] == "print-disabled":
                return SimpleNamespace(returncode=0, stdout="")
            return SimpleNamespace(returncode=1, stdout="")

        with patch.object(self.upgrade.platform, "system", return_value="Darwin"):
            with patch.object(self.upgrade, "command", side_effect=reply):
                with patch.object(self.upgrade, "listening", return_value=True):
                    with self.assertRaisesRegex(RuntimeError, "unmanaged process"):
                        self.upgrade.inspect_service(1933, self.home, self.config)

    def test_inactive_linux_service_stays_inactive(self):
        with patch.object(self.upgrade.platform, "system", return_value="Linux"):
            with patch.object(self.upgrade, "service_linux_state", return_value=("inactive", 0)):
                with patch.object(self.upgrade, "listening", return_value=False):
                    service = self.upgrade.inspect_service(1933, self.home, self.config)
        self.assertFalse(service.running)

    def test_another_openviking_server_is_not_ignored(self):
        uid = os.getuid()
        service = self.upgrade.Service("darwin", 123, 1933, self.home)
        for other in ("python /other/bin/openviking-server", "python -m openviking.server"):
            with self.subTest(other=other):
                processes = (f"{uid} 123 python /fixture/.local/share/dotfiles/openviking/runtime.py run\n"
                             f"{uid} 456 {other}\n")
                with patch.object(self.upgrade, "command", return_value=SimpleNamespace(stdout=processes)):
                    with self.assertRaisesRegex(RuntimeError, "another OpenViking server"):
                        self.upgrade.verify_other_servers(service)

    def test_macos_stop_waits_for_shutdown_and_does_not_disable_agent(self):
        service = self.upgrade.Service("darwin", 123, 1933, Path("/fixture"))
        with patch.object(self.upgrade, "command") as command:
            with patch.object(service, "stopped", side_effect=[False, True]):
                with patch.object(self.upgrade.time, "sleep"):
                    service.stop()
            service.start()
        calls = [call.args[0] for call in command.call_args_list]
        self.assertEqual(calls[0][:2], ["launchctl", "bootout"])
        self.assertEqual(calls[1][:2], ["launchctl", "bootstrap"])
        self.assertNotIn("disable", [part for call in calls for part in call])

    def test_linux_stop_and_start_preserve_enablement(self):
        service = self.upgrade.Service("linux", 123, 1933, Path("/fixture"))
        with patch.object(self.upgrade, "command") as command:
            with patch.object(service, "stopped", return_value=True):
                service.stop()
            service.start()
        calls = [call.args[0] for call in command.call_args_list]
        self.assertEqual(calls, [["systemctl", "--user", "stop", self.upgrade.UNIT],
                                 ["systemctl", "--user", "start", self.upgrade.UNIT]])


class InstallerIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.runtime = self.root / "runtime"
        tools = self.root / "tools"
        tools.mkdir()
        uv = tools / "uv"
        uv.write_text(
            "#!/bin/sh\n"
            "if [ -n \"${UV_LOG:-}\" ]; then printf '%s\\n' \"$*\" >>\"$UV_LOG\"; fi\n"
            "if [ \"$1\" = venv ]; then\n"
            "  shift\n"
            "  while [ \"$#\" -gt 1 ]; do shift; done\n"
            "  mkdir -p \"$1/bin\"\n"
            "  printf '#!/bin/sh\\nexit 0\\n' >\"$1/bin/python\"\n"
            "  printf '#!/bin/sh\\nexit 0\\n' >\"$1/bin/openviking-server\"\n"
            "  chmod 755 \"$1/bin/python\" \"$1/bin/openviking-server\"\n"
            "fi\n"
            "exit 0\n"
        )
        uv.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("OPENVIKING_") and k not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"}}
        self.env.update({"HOME": str(self.home), "PATH": str(tools) + os.pathsep + os.environ["PATH"],
                         "INSTALL_AI_OPENVIKING": "true", "OPENVIKING_INSTALL_ROOT": str(self.runtime),
                         "OPENVIKING_PYTHON": sys.executable, "PYTHONDONTWRITEBYTECODE": "1",
                         "UV_LOG": str(self.root / "uv.log")})

    def install(self):
        return subprocess.run(["/bin/bash", str(REPO / "scripts/install-openviking.sh")],
                              env=self.env, capture_output=True, text=True, timeout=30)

    def test_fresh_installer_invokes_guard_and_activates_stage(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        current = self.runtime / "current"
        self.assertTrue(current.is_symlink())
        self.assertTrue(current.resolve().name.startswith("0.5.8."))
        self.assertEqual(json.loads((self.home / ".openviking/runtime.json").read_text())["install_root"],
                         str(self.runtime))
        self.assertFalse((self.home / "openviking-backups").exists())

    def test_current_healthy_runtime_skips_install_and_upgrade(self):
        existing = self.runtime / "releases/current"
        binary = existing / "bin/python"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o755)
        (self.runtime / "current").symlink_to(existing)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.runtime / "current").resolve(), existing)
        self.assertFalse((self.root / "uv.log").exists())
        self.assertFalse((self.home / "openviking-backups").exists())

    def test_installer_does_not_replace_runtime_when_existing_state_is_unconfigured(self):
        old = self.runtime / "releases/old"
        old.mkdir(parents=True)
        (self.runtime / "current").symlink_to(old)
        data = self.home / ".openviking/data"
        data.mkdir(parents=True)
        (data / "fact.txt").write_text("preserve")
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no usable configuration", result.stderr)
        self.assertEqual((self.runtime / "current").resolve(), old)
        self.assertEqual((data / "fact.txt").read_text(), "preserve")
        self.assertFalse((self.home / ".openviking/runtime.json").exists())


class FixturePathTest(unittest.TestCase):
    def test_upgrade_fixtures_under_symlinked_temp_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target"
            target.mkdir()
            alias = root / "alias"
            alias.symlink_to(target, target_is_directory=True)
            env = dict(os.environ, TMPDIR=str(alias), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run(
                [sys.executable, "-m", "unittest",
                 "tests.test_openviking_upgrade.UpgradeTest.test_running_service_is_drained_backed_up_switched_and_restarted",
                 "tests.test_openviking_upgrade.UpgradeTest.test_workspace_tilde_is_resolved_without_creating_data",
                 "tests.test_openviking_upgrade.UpgradeTest.test_external_workspace_is_backed_up_separately",
                 "tests.test_openviking_upgrade.InstallerIntegrationTest.test_fresh_installer_invokes_guard_and_activates_stage"],
                cwd=REPO, env=env, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
