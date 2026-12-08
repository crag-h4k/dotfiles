# tests/openviking-deployment-smoke.py
"""Exercise the installed native runtime with disposable private state."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request


def main():
    home = Path.home()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controller", type=Path, default=home / ".local/bin/openvikingctl")
    parser.add_argument("--assets", type=Path, default=home / ".local/share/dotfiles/openviking")
    parser.add_argument("--runtime", type=Path)
    args = parser.parse_args()
    root = args.runtime
    if root is None:
        root = Path(json.loads((home / ".openviking/runtime.json").read_text())["install_root"])
    if not (root / "current/bin/python").is_file():
        raise ValueError("installed OpenViking runtime is missing")

    with tempfile.TemporaryDirectory(prefix="openviking-smoke-") as directory:
        temporary = Path(directory)
        examples = temporary / ".local/share/dotfiles/openviking"
        examples.mkdir(parents=True)
        for source in args.assets.iterdir():
            if source.is_file():
                shutil.copyfile(source, examples / source.name.removeprefix("readonly_"))
        private = temporary / ".openviking"
        private.mkdir(mode=0o700)
        config = json.loads((examples / "ollama.json").read_text())
        config["server"]["root_api_key"] = secrets.token_urlsafe(32)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        config["server"]["port"] = port
        path = private / "ov.conf"
        path.write_text(json.dumps(config))
        path.chmod(0o600)
        env = dict(os.environ, HOME=str(temporary), XDG_CONFIG_HOME=str(temporary / ".config"),
                   OPENVIKING_INSTALL_ROOT=str(root.resolve()), PYTHONPATH="")
        env.pop("OPENVIKING_CONFIG_FILE", None)
        controller = [str(args.controller.resolve())]
        subprocess.run([*controller, "init", "--profile", "ollama"], env=env, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        url = "http://127.0.0.1:" + str(port)
        with (temporary / "server.log").open("w") as log:
            process = subprocess.Popen([*controller, "run"], env=env, cwd=temporary, stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise ValueError("native server exited before readiness")
                    try:
                        with urllib.request.urlopen(url + "/ready", timeout=2) as response:
                            if response.status == 200:
                                break
                    except OSError:
                        pass
                    time.sleep(0.2)
                else:
                    raise ValueError("native server did not become ready")
                route = url + "/api/v1/fs/ls?uri=viking%3A%2F%2F"
                try:
                    urllib.request.urlopen(route, timeout=10)
                except urllib.error.HTTPError as error:
                    if error.code != 401:
                        raise ValueError("unauthenticated data access was not rejected with HTTP 401") from error
                else:
                    raise ValueError("unauthenticated data access unexpectedly succeeded")
                subprocess.run([*controller, "bootstrap-client"], env=env, check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
                client = json.loads((private / "ovcli.conf").read_text())
                if client["api_key"] == config["server"]["root_api_key"]:
                    raise ValueError("agent was given the ROOT credential")
                request = urllib.request.Request(route, headers={"Authorization": "Bearer " + client["api_key"]})
                with urllib.request.urlopen(request, timeout=10) as response:
                    if json.load(response)["status"] != "ok":
                        raise ValueError("authenticated USER data access failed")
                # The importer only accepts private snapshots, regardless of umask.
                snapshot = temporary / "claude-snapshot/project"
                snapshot.mkdir(parents=True)
                for directory in (snapshot.parent, snapshot):
                    directory.chmod(0o700)
                records = [
                    {"type": "user", "timestamp": "2026-01-01T00:00:00Z",
                     "message": {"role": "user", "content": "synthetic user"}},
                    {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                     "message": {"role": "assistant", "content": "synthetic assistant"}},
                ]
                fixture = snapshot / "fixture.jsonl"
                fixture.write_text("".join(json.dumps(record) + "\n" for record in records))
                fixture.chmod(0o600)
                preview = subprocess.run(
                    [*controller, "import-claude", "--source", str(snapshot.parent), "--name", "smoke"],
                    env=env, check=False, capture_output=True, text=True, timeout=30,
                )
                if preview.returncode:
                    raise ValueError("Claude history preview failed: " + preview.stderr.strip())
                result = json.loads(preview.stdout)
                if result != {"mode": "preview", "selected": 1, "already_complete": 0, "imported_elsewhere": 0,
                              "messages": 2, "characters": len("synthetic user") + len("synthetic assistant")}:
                    raise ValueError("Claude history preview did not preserve the expected conversation")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        print("OpenViking native runtime smoke passed: loopback readiness, API-key enforcement, USER access, and Claude preview")

    # prek skips most of the import tests because it lacks the runtime. Run them
    # here, with the installed runtime's interpreter, so a breaking change in the
    # OpenViking internals the importer subclasses fails the deployment gate.
    repo = Path(__file__).resolve().parents[1]
    imports = subprocess.run(
        [str(root / "current/bin/python"), "-m", "unittest",
         "tests/test_openviking_import.py", "tests/test_openviking_memory_sources.py",
         "tests/test_openviking_upgrade.py"],
        cwd=repo, env=dict(os.environ, PYTHONPATH=""), check=False,
        capture_output=True, text=True, timeout=600,
    )
    if imports.returncode:
        raise ValueError("import tests failed against the installed runtime:\n" + imports.stderr[-2000:])
    print("OpenViking history, memory, import, and upgrade tests passed against the installed runtime")


if __name__ == "__main__":
    main()
