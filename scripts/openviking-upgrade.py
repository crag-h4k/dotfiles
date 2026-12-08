# scripts/openviking-upgrade.py
"""Back up a stopped local OpenViking store before activating a staged release."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlparse
import urllib.request
import uuid


LABEL = "io.github.crag-h4k.dotfiles.openviking"
UNIT = "dotfiles-openviking.service"
TIMEOUT = 90
LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class WorkspaceBusy(RuntimeError):
    pass


def command(args, *, timeout=30, check=True, env=None):
    result = subprocess.run(args, text=True, capture_output=True, timeout=timeout, env=env)
    if check and result.returncode:
        raise RuntimeError(f"{args[0]} failed while handling the OpenViking service")
    return result


def controller():
    path = Path(__file__).resolve().parent.parent / "home/dot_local/bin/executable_openvikingctl"
    loader = importlib.machinery.SourceFileLoader("openvikingctl_upgrade", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    module.load_environment()
    return module


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def pid_alive(pid):
    return command(["ps", "-p", str(pid), "-o", "pid="], check=False).returncode == 0


def wait_for(predicate, message):
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.5)
    raise TimeoutError(message)


class Service:
    def __init__(self, mode, pid, port, home):
        self.mode = mode
        self.pid = pid
        self.port = port
        self.home = home
        self.domain = f"gui/{os.getuid()}"
        self.target = f"{self.domain}/{LABEL}"

    @property
    def running(self):
        return self.pid is not None

    def stopped(self):
        if self.pid is not None and pid_alive(self.pid):
            return False
        if listening(self.port):
            return False
        if self.mode == "darwin":
            domain = command(["launchctl", "print-disabled", self.domain], check=False)
            return (domain.returncode == 0
                    and command(["launchctl", "print", self.target], check=False).returncode != 0)
        if self.mode == "linux":
            return service_linux_state()[0] in {"inactive", "not-found"}
        return True

    def stop(self):
        if self.mode == "darwin":
            command(["launchctl", "bootout", self.target], timeout=90)
        else:
            command(["systemctl", "--user", "stop", UNIT], timeout=90)
        wait_for(self.stopped, "OpenViking did not stop completely")

    def start(self):
        if self.mode == "darwin":
            plist = self.home / "Library/LaunchAgents" / f"{LABEL}.plist"
            command(["launchctl", "bootstrap", self.domain, str(plist)], timeout=90)
        else:
            command(["systemctl", "--user", "start", UNIT], timeout=90)


def service_linux_state():
    result = command(["systemctl", "--user", "show", UNIT, "--property=LoadState",
                      "--property=ActiveState", "--property=MainPID"], check=False)
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if not {"LoadState", "ActiveState", "MainPID"} <= values.keys():
        raise RuntimeError("cannot inspect the OpenViking systemd user service")
    if values["LoadState"] == "not-found":
        return "not-found", 0
    if not values["MainPID"].isdigit():
        raise RuntimeError("systemd returned an invalid OpenViking PID")
    return values["ActiveState"], int(values["MainPID"])


def inspect_service(port, home, config_path):
    system = platform.system()
    pid = None
    if system == "Darwin":
        domain = f"gui/{os.getuid()}"
        disabled = command(["launchctl", "print-disabled", domain]).stdout
        result = command(["launchctl", "print", f"{domain}/{LABEL}"], check=False)
        if result.returncode == 0:
            match = re.search(r"^\s*pid\s*=\s*(\d+)\s*$", result.stdout, re.MULTILINE)
            if not match:
                raise RuntimeError("OpenViking launch agent is loaded but not running; review it first")
            pid = int(match.group(1))
            if not re.search(rf'"{re.escape(LABEL)}"\s*=>\s*enabled\b', disabled):
                raise RuntimeError("cannot preserve the launch agent's enabled state automatically")
        mode = "darwin"
    elif system == "Linux":
        state, pid_value = service_linux_state()
        if state == "active" and pid_value > 0:
            pid = pid_value
        elif state not in {"inactive", "not-found"} or pid_value:
            raise RuntimeError("OpenViking user service is not in a stable state")
        mode = "linux"
    else:
        raise RuntimeError("automatic OpenViking upgrades support macOS and Linux")

    if pid is None:
        if listening(port):
            raise RuntimeError("an unmanaged process is listening on the OpenViking port")
        return Service(mode, None, port, home)

    process = command(["ps", "-p", str(pid), "-o", "command="]).stdout
    helper = home / ".local/share/dotfiles/openviking/runtime.py"
    if str(helper) not in process or str(config_path) not in process:
        raise RuntimeError("the running service does not use the expected runtime and configuration")
    if not listening(port):
        raise RuntimeError("the running OpenViking service is not listening")
    return Service(mode, pid, port, home)


def verify_other_servers(service):
    result = command(["ps", "-ax", "-o", "uid=", "-o", "pid=", "-o", "command="])
    for line in result.stdout.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        uid, pid, process = int(parts[0]), int(parts[1]), parts[2]
        if uid != os.getuid() or pid == service.pid:
            continue
        if ("openviking-server" in process or "/dotfiles/openviking/runtime.py" in process
                or re.search(r"\bopenviking(?:_cli)?\.(?:server|server_bootstrap)\b", process)):
            raise RuntimeError("another OpenViking server process requires manual review")


def require_local_state(config, storage):
    allowed_storage = {"workspace", "skip_process_lock", "agfs", "vectordb",
                       "task_store", "watch_store", "compile_store"}
    if any(value not in (None, {}, [], "", False) for key, value in storage.items() if key not in allowed_storage):
        raise RuntimeError("custom OpenViking storage settings require a manual upgrade")
    for name in ("task_store", "watch_store", "compile_store"):
        section = storage.get(name, {})
        if (not isinstance(section, dict) or section.get("provider", "file") != "file"
                or section.get("params") or set(section) - {"provider", "params"}):
            raise RuntimeError(f"custom OpenViking {name} requires a manual upgrade")
    for name, allowed in (("agfs", {"backend", "path"}),
                          ("vectordb", {"backend", "path", "dimension"})):
        section = storage.get(name, {})
        if not isinstance(section, dict):
            raise RuntimeError("OpenViking backend configuration is invalid")
        if any(value not in (None, {}, [], "", False) for key, value in section.items() if key not in allowed):
            raise RuntimeError(f"custom OpenViking {name} settings require a manual upgrade")
    server = config.get("server", {})
    account_store = server.get("account_store", {})
    if (not isinstance(account_store, dict) or account_store.get("provider", "file") != "file"
            or account_store.get("params") or set(account_store) - {"provider", "params"}):
        raise RuntimeError("custom OpenViking account storage requires a manual upgrade")
    for name in ("observability", "usage_reporter", "temp_upload"):
        if server.get(name):
            raise RuntimeError(f"custom OpenViking {name} requires a manual upgrade")
    for name in ("cache", "expiry", "git"):
        if config.get(name):
            raise RuntimeError(f"custom OpenViking {name} requires a manual upgrade")
    memory = config.get("memory", {})
    if not isinstance(memory, dict) or memory.get("session_auto_commit"):
        raise RuntimeError("custom OpenViking session scheduling requires a manual upgrade")
    if memory.get("custom_templates_dir"):
        raise RuntimeError("custom OpenViking memory templates require a manual upgrade")


def read_configuration(ctl):
    config_path = ctl.config_path()
    if not config_path.is_absolute() or config_path.is_symlink():
        raise RuntimeError("custom OpenViking configuration must be an absolute regular file")
    config = ctl.server_config()
    storage = config.get("storage", {})
    if not isinstance(storage, dict):
        raise RuntimeError("OpenViking storage configuration is invalid")
    require_local_state(config, storage)
    if storage.get("skip_process_lock", False):
        raise RuntimeError("automatic upgrade requires the workspace process lock")
    if storage.get("agfs", {}).get("backend", "local") != "local":
        raise RuntimeError("automatic upgrade requires local OpenViking storage")
    if storage.get("vectordb", {}).get("backend", "local") != "local":
        raise RuntimeError("automatic upgrade requires the local vector index")
    raw_workspace = storage.get("workspace", "./data")
    if not isinstance(raw_workspace, str) or not raw_workspace:
        raise RuntimeError("OpenViking workspace is not configured")
    workspace = Path(os.path.expandvars(raw_workspace)).expanduser()
    if re.search(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}", str(workspace)):
        raise RuntimeError("OpenViking workspace contains an unresolved environment variable")
    if not workspace.is_absolute():
        workspace = config_path.parent / workspace
    if workspace.is_symlink():
        raise RuntimeError("a symlinked workspace requires a manual OpenViking upgrade")
    workspace = workspace.resolve()
    if workspace.exists() and not workspace.is_dir():
        raise RuntimeError("OpenViking workspace is not a directory")
    if workspace.exists() and workspace.stat().st_uid != os.getuid():
        raise RuntimeError("OpenViking workspace is not owned by this user; back it up manually")
    for section in (storage.get("agfs", {}), storage.get("vectordb", {})):
        custom = section.get("path")
        if custom:
            path = Path(os.path.expandvars(custom)).expanduser()
            if not path.is_absolute():
                path = config_path.parent / path
            if not path.resolve().is_relative_to(workspace):
                raise RuntimeError("custom backend paths outside the workspace require a manual upgrade")
    return config_path, config, workspace


def pending_operations(ctl):
    pending = Path(os.environ.get("OPENVIKING_PENDING_DIR", ctl.PRIVATE / "pending"))
    if pending.exists() and any(pending.glob("*.json*")):
        raise RuntimeError("OpenViking has pending client operations; replay them before upgrading")


def read_settings(paths):
    values = {}
    for path in paths:
        if path.is_symlink():
            raise RuntimeError("symlinked OpenViking settings require a manual upgrade")
        if path.exists() and not path.is_file():
            raise RuntimeError("OpenViking settings are not regular files")
        values[path] = path.read_bytes() if path.exists() else None
    return values


def verify_settings(expected):
    if read_settings(expected) != expected:
        raise RuntimeError("OpenViking settings changed during the upgrade; retry after reviewing them")


def drain(current, ctl, port):
    pending_operations(ctl)
    client_path = Path(os.environ.get("OPENVIKING_CLI_CONFIG_FILE", ctl.PRIVATE / "ovcli.conf"))
    if not client_path.is_absolute() or client_path.is_symlink():
        raise RuntimeError("OpenViking client configuration must be an absolute regular file")
    client = ctl.private_json(client_path)
    if not isinstance(client, dict) or not isinstance(client.get("url"), str):
        raise RuntimeError("the OpenViking client configuration is invalid")
    url = urlparse(client["url"])
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"}
            or url.port != port or url.username or url.password or url.query or url.fragment
            or url.path not in {"", "/"} or not client.get("api_key")):
        raise RuntimeError("the OpenViking client must authenticate to the running local service")
    try:
        result = command([str(current / "bin/ov"), "wait", "-o", "json"], timeout=180)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("could not drain the OpenViking queue; retry after pending work finishes") from error
    try:
        ready = json.loads(result.stdout).get("ok")
    except (ValueError, AttributeError) as error:
        raise RuntimeError("could not verify that the OpenViking queue drained") from error
    if not ready:
        raise RuntimeError("OpenViking queue did not drain")
    return client_path


@contextmanager
def file_lock(lock, busy_message):
    if lock.is_symlink():
        raise RuntimeError("OpenViking lock cannot be a symlink")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(lock, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise RuntimeError("OpenViking lock is not a regular file")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in (errno.EACCES, errno.EAGAIN):
                raise WorkspaceBusy(busy_message) from error
            raise
        yield
    finally:
        os.close(descriptor)


@contextmanager
def workspace_lock(workspace):
    if not workspace.exists():
        yield
        return
    with file_lock(workspace / ".openviking.lock", "another process is using the OpenViking workspace"):
        yield


def verify_lock_protocol(current):
    script = (
        "import pathlib, re, sysconfig\n"
        "p = pathlib.Path(sysconfig.get_paths()['purelib']) / 'openviking/utils/process_lock.py'\n"
        "s = p.read_text()\n"
        "ok = '.openviking.lock' in s and re.search(r'fcntl\\.flock\\([^\\n]*LOCK_EX', s)\n"
        "raise SystemExit(0 if ok else 1)\n"
    )
    result = command([str(current / "bin/python"), "-c", script], check=False)
    if result.returncode:
        raise RuntimeError("the previous runtime's workspace lock protocol is not supported automatically")


def verify_active_lock(workspace):
    if not (workspace / ".openviking.lock").is_file():
        raise RuntimeError("the running OpenViking service has no workspace lock")
    try:
        with workspace_lock(workspace):
            pass
    except WorkspaceBusy:
        return
    raise RuntimeError("the running OpenViking service is not holding the expected workspace lock")


def reject_special_files(root):
    if root.is_symlink():
        raise RuntimeError("symlinked OpenViking state requires a manual backup")
    if root.is_file():
        return
    for parent, directories, files in os.walk(root, followlinks=False):
        for name in directories + files:
            path = Path(parent) / name
            mode = path.lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise RuntimeError("OpenViking state contains a link or special file; back it up manually")


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def verify_archive(archive, root):
    expected = {root}
    if root.is_dir():
        for parent, directories, files in os.walk(root, followlinks=False):
            expected.update(Path(parent) / name for name in directories + files)
    found = set()
    with tarfile.open(archive, "r") as saved:
        for member in saved:
            path = root.parent / member.name
            if not path.is_relative_to(root):
                if (platform.system() == "Darwin" and path == root.parent / ("._" + root.name)
                        and not path.exists()):
                    continue
                raise RuntimeError("OpenViking backup contains an unexpected path")
            if not path.exists() and platform.system() == "Darwin" and path.name.startswith("._"):
                if path.with_name(path.name[2:]).exists():
                    continue
            if path not in expected:
                raise RuntimeError("OpenViking backup contains unexpected state")
            if stat.S_IMODE(path.stat().st_mode) != stat.S_IMODE(member.mode):
                raise RuntimeError("OpenViking backup permissions do not match the stopped state")
            if member.isdir() and path.is_dir():
                found.add(path)
                continue
            if not (member.isfile() or member.islnk()) or not path.is_file():
                raise RuntimeError("OpenViking backup has an unexpected file type")
            archived = saved.extractfile(member)
            if archived is None:
                raise RuntimeError("OpenViking backup could not be read")
            with archived, path.open("rb") as source:
                while True:
                    expected_chunk = source.read(1024 * 1024)
                    if archived.read(1024 * 1024) != expected_chunk:
                        raise RuntimeError("OpenViking backup does not match the stopped state")
                    if not expected_chunk:
                        break
            found.add(path)
    if found != expected:
        raise RuntimeError("OpenViking backup is missing stopped state")


def backup(home, private, config_path, client_path, workspace, previous, version):
    roots = []
    for path in (private, workspace, config_path, client_path):
        if not path or not path.exists():
            continue
        if path.is_symlink():
            raise RuntimeError("symlinked OpenViking state requires a manual backup")
        path = path.resolve()
        if any(path.is_relative_to(root) for root in roots):
            continue
        if any(root.is_relative_to(path) for root in roots):
            raise RuntimeError("overlapping OpenViking backup paths require manual review")
        reject_special_files(path)
        roots.append(path)
    backups = home / "openviking-backups"
    if backups.is_symlink():
        raise RuntimeError("OpenViking backup directory cannot be a symlink")
    if any(backups.resolve().is_relative_to(root) for root in roots):
        raise RuntimeError("OpenViking backup destination is inside the state being backed up")
    backups.mkdir(mode=0o700, exist_ok=True)
    if backups.stat().st_uid != os.getuid():
        raise RuntimeError("OpenViking backup directory is not owned by this user")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backups / f"pre-upgrade-{stamp}-{secrets.token_hex(4)}"
    target.mkdir(mode=0o700)
    manifest = {"target_version": version, "previous_runtime": str(previous), "archives": []}
    for index, path in enumerate(roots):
        archive = target / f"state-{index + 1}.tar"
        command(["tar", "-cpf", str(archive), "-C", str(path.parent), "--", path.name], timeout=600)
        archive.chmod(0o600)
        subprocess.run(["tar", "-tf", str(archive)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, timeout=600, check=True)
        verify_archive(archive, path)
        checksum = digest(archive)
        if digest(archive) != checksum:
            raise RuntimeError("OpenViking backup checksum verification failed")
        manifest["archives"].append({"source": str(path), "archive": archive.name, "sha256": checksum})
    manifest_path = target / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    manifest_path.chmod(0o600)
    print(f"OpenViking backup verified: {target}", flush=True)
    return target


def set_current(current, target):
    if current.exists() and not current.is_symlink():
        raise RuntimeError("refusing to replace a non-symlink OpenViking runtime")
    temporary = current.with_name(".current-" + uuid.uuid4().hex)
    target_path = target.resolve()
    created = False
    try:
        temporary.symlink_to(target_path, target_is_directory=True)
        created = True
        os.replace(temporary, current)
    finally:
        if created and temporary.is_symlink() and os.readlink(temporary) == str(target_path):
            temporary.unlink()


def verify_started(current, port, version):
    def ready():
        try:
            with LOOPBACK_OPENER.open(f"http://127.0.0.1:{port}/ready", timeout=2) as response:
                return json.load(response).get("status") == "ready"
        except (OSError, ValueError):
            return False

    wait_for(ready, "OpenViking did not become ready after the upgrade")
    result = command([str(current / "bin/ov"), "version"], timeout=60)
    match = re.search(r"^Server:\s*(\S+)", result.stdout, re.MULTILINE)
    if not match or match.group(1) != version:
        raise RuntimeError("OpenViking server version did not match the installed release")


def service_version(port):
    with LOOPBACK_OPENER.open(f"http://127.0.0.1:{port}/health", timeout=3) as response:
        value = json.load(response).get("version")
    if not isinstance(value, str) or not value:
        raise RuntimeError("the running OpenViking server did not report its version")
    return value


def installed_version(current):
    result = command([str(current / "bin/python"), "-c",
                      "from importlib.metadata import version; print(version('openviking'))"])
    return result.stdout.strip()


def validate_candidate_config(stage, config_path):
    if "${OPENVIKING_CONFIG_FILE}" in config_path.read_text():
        raise RuntimeError("self-referential OpenViking configuration requires manual validation")
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from openviking.server.config import load_server_config\n"
        "from openviking_cli.utils.config.config_loader import load_json_config\n"
        "from openviking_cli.utils.config.open_viking_config import OpenVikingConfig\n"
        "load_server_config(sys.argv[1])\n"
        "data = load_json_config(Path(sys.argv[1]))\n"
        "data.setdefault('storage', {})['workspace'] = sys.argv[2]\n"
        "OpenVikingConfig.from_dict(data)\n"
    )
    with tempfile.TemporaryDirectory(prefix=".config-check-", dir=stage) as directory:
        workspace = Path(directory) / "data"
        safe_config = Path(directory) / "ov.conf"
        safe_config.write_text(json.dumps({"storage": {"workspace": str(workspace)}}))
        safe_config.chmod(0o600)
        env = dict(os.environ, OPENVIKING_CONFIG_FILE=str(safe_config))
        result = command([str(stage / "bin/python"), "-c", script, str(config_path), str(workspace)],
                         timeout=60, check=False, env=env)
        if result.returncode:
            raise RuntimeError("staged OpenViking release rejected the existing configuration; review it before upgrading")


def upgrade(stage, current, version):
    if (stage.is_symlink() or not stage.is_dir()
            or stage.resolve().parent != current.parent.resolve() / "releases"):
        raise RuntimeError("staged OpenViking release is not in the expected release directory")
    for binary in (stage / "bin/python", stage / "bin/openviking-server"):
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise RuntimeError("staged OpenViking release is missing a required executable")
    if current.exists() and not current.is_symlink():
        raise RuntimeError("refusing to replace a non-symlink OpenViking runtime")
    if current.is_symlink() and not current.exists():
        raise RuntimeError("existing OpenViking runtime pointer is broken")
    with file_lock(current.parent / ".upgrade.lock", "another OpenViking upgrade is already running"):
        upgrade_locked(stage, current, version)


def upgrade_locked(stage, current, version):
    previous = current.resolve() if current.exists() else None
    ctl = controller()
    private = ctl.PRIVATE
    if private.is_symlink():
        raise RuntimeError("symlinked OpenViking state requires a manual upgrade")
    config_path = ctl.config_path()
    if not config_path.exists():
        if "OPENVIKING_CONFIG_FILE" in os.environ:
            raise RuntimeError("the configured OpenViking configuration file is missing")
        existing = private.exists() and any(path.name != "runtime.json" for path in private.iterdir())
        if existing or (previous is not None and listening(1933)):
            raise RuntimeError("existing OpenViking state has no usable configuration")
        set_current(current, stage)
        return

    config_path, config, workspace = read_configuration(ctl)
    validate_candidate_config(stage, config_path)
    if private.resolve().is_relative_to(workspace) and private.resolve() != workspace:
        raise RuntimeError("workspace contains OpenViking configuration; back it up manually")
    if current.parent.resolve().is_relative_to(workspace):
        raise RuntimeError("OpenViking runtime is inside the workspace; upgrade it manually")
    port = config["server"].get("port", 1933)
    service = inspect_service(port, ctl.HOME, config_path)
    verify_other_servers(service)
    client_path = Path(os.environ.get("OPENVIKING_CLI_CONFIG_FILE", private / "ovcli.conf"))
    if not client_path.is_absolute() or client_path.is_symlink():
        raise RuntimeError("OpenViking client configuration must be an absolute regular file")
    settings = read_settings((config_path, client_path, private / "runtime.json", private / "service.env"))
    pending_operations(ctl)
    old_version = None
    if workspace.exists():
        if previous is None:
            raise RuntimeError("existing OpenViking state has no runtime to verify its lock protocol")
        verify_lock_protocol(current)
    if service.running:
        if previous is None:
            raise RuntimeError("running OpenViking service has no managed runtime")
        runtime_record = private / "runtime.json"
        if not runtime_record.is_file():
            raise RuntimeError("the running service has no runtime location record")
        recorded_root = ctl.private_json(runtime_record).get("install_root", "")
        if (not isinstance(recorded_root, str) or not Path(recorded_root).is_absolute()
                or Path(recorded_root).resolve() != current.parent.resolve()):
            raise RuntimeError("the running service and installer use different runtime roots")
        if ctl.runtime().resolve() != previous:
            raise RuntimeError("the running service and installer use different runtime roots")
        verify_active_lock(workspace)
        old_version = installed_version(current)
        if old_version != service_version(port):
            raise RuntimeError("the running OpenViking server and runtime versions differ")
        client_path = drain(current, ctl, port)

    stop_attempted = False
    stopped = False
    activation_committed = False
    backup_path = None
    try:
        if service.running:
            print("Stopping the running OpenViking user service", flush=True)
            verify_settings(settings)
            stop_attempted = True
            service.stop()
            stopped = True
        with workspace_lock(workspace):
            verify_settings(settings)
            print("Backing up OpenViking state before activation", flush=True)
            backup_path = backup(ctl.HOME, private, config_path, client_path, workspace, previous, version)
            pending_operations(ctl)
            verify_settings(settings)
            try:
                set_current(current, stage)
                activation_committed = True
            except BaseException:
                if previous is not None and current.resolve() == stage.resolve():
                    set_current(current, previous)
                elif previous is not None and current.resolve() != previous:
                    raise RuntimeError("runtime pointer changed unexpectedly; manual recovery required")
                raise
        if service.running:
            service.start()
            verify_started(current, port, version)
            print(f"OpenViking {version} is ready", flush=True)
    except BaseException:
        if service.running and stop_attempted and not stopped and not activation_committed:
            try:
                wait_for(service.stopped, "could not confirm the previous service stopped")
                stopped = True
            except Exception:
                print("Could not confirm OpenViking shutdown; inspect the user service before retrying",
                      file=sys.stderr, flush=True)
        if service.running and stopped and not activation_committed:
            try:
                service.start()
                verify_started(current, port, old_version)
            except Exception as error:
                raise RuntimeError("upgrade failed and the previous service could not be restarted") from error
        if activation_committed:
            print(f"OpenViking release was activated; preserve the store and backup at {backup_path} "
                  "for manual recovery", file=sys.stderr, flush=True)
        raise


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("version")
    args = parser.parse_args()
    os.umask(0o077)
    signal.signal(signal.SIGTERM, interrupt)
    upgrade(args.stage, args.current, args.version)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"OpenViking upgrade: {error}") from error
