# tests/test_merge_openchamber_settings.py
"""Tests for home/dot_config/openchamber/modify_private_settings.json.tmpl.

The OpenChamber desktop app and the openchamber-local web server both rewrite
~/.config/openchamber/settings.json, so chezmoi merges two keys into it:

  OWNED  opencodeBinary (the managed opencode2 wrapper) and
         useGlobalOpenCodeService (attach to the shared OC2 service).
  KEPT   everything else, in order, including hosts, tokens and unknown keys.

The template is rendered once through chezmoi for the merge rules. The last group
runs real chezmoi from this source in a disposable destination, config, and state
to cover the ignore gate, a first install, the private mode, and reapplies.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).parent.parent
SCRIPT = REPO / "home" / "dot_config" / "openchamber" / "modify_private_settings.json.tmpl"
TARGET = ".config/openchamber/settings.json"
HOME = "/Users/example"
OWNED = {
    "opencodeBinary": f"{HOME}/.local/bin/opencode2",
    "useGlobalOpenCodeService": True,
}

pytestmark = pytest.mark.skipif(shutil.which("chezmoi") is None, reason="chezmoi not installed")


def clean_env() -> dict:
    """The caller's environment without Git repository variables from a hook."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


@pytest.fixture(scope="module")
def script(tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("openchamber-merge")
    config = directory / "chezmoi.toml"
    config.write_text("[data]\n")
    out = subprocess.run(
        ["chezmoi", "execute-template", "--source", str(REPO), "--config", str(config),
         "--override-data", json.dumps({"chezmoi": {"homeDir": HOME}})],
        stdin=SCRIPT.open(), capture_output=True, text=True, check=True, env=clean_env(),
    ).stdout
    path = directory / "merge.py"
    path.write_text(out)
    return path


def run(script: Path, stdin: str) -> subprocess.CompletedProcess:
    result = subprocess.run([sys.executable, str(script)], input=stdin, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result


def app_text(data: dict) -> str:
    """OpenChamber's own layout: JSON.stringify(settings, null, 2), no newline."""
    return json.dumps(data, indent=2, ensure_ascii=False)


@pytest.mark.parametrize("raw", ["", "  \n"])
def test_blank_input_is_a_first_install(script, raw):
    assert json.loads(run(script, raw).stdout) == OWNED


def test_unrelated_keys_stay_in_order_and_new_owned_keys_are_appended(script):
    current = {"themeId": "dracula", "opencodeBinary": "/opt/old/opencode", "projects": [{"id": "p"}]}
    merged = json.loads(run(script, app_text(current)).stdout)
    assert list(merged) == ["themeId", "opencodeBinary", "projects", "useGlobalOpenCodeService"]
    assert merged["opencodeBinary"] == OWNED["opencodeBinary"]
    assert merged["projects"] == [{"id": "p"}]


def test_desktop_hosts_tokens_and_unknown_keys_are_kept_untouched(script):
    current = {
        "desktopHosts": [
            {"id": "remote", "label": "Remote", "url": "https://example.invalid/", "apiUrl": "https://example.invalid/",
             "clientToken": "token-fixture", "requestHeaders": {"x-fixture": "1"}},
            {"id": "relay", "url": "relay://abc", "relay": {"serverId": "abc"}},
        ],
        "desktopDefaultHostId": "remote",
        "desktopInitialHostChoiceCompleted": True,
        "desktopLocalClientToken": "local-fixture",
        "desktopUiPassword": "password-fixture",
        "someFutureSetting": {"nested": [1, 2]},
    }
    merged = json.loads(run(script, app_text(current)).stdout)
    assert {k: merged[k] for k in current} == current
    assert {k: merged[k] for k in OWNED} == OWNED


def test_turning_shared_mode_off_in_the_ui_is_reverted(script):
    merged = json.loads(run(script, app_text({**OWNED, "useGlobalOpenCodeService": False})).stdout)
    assert merged["useGlobalOpenCodeService"] is True


def test_merge_is_idempotent_and_matches_the_app_layout(script):
    current = {"themeId": "dracula", "lastDirectory": "/Users/example/src/caf\u00e9"}
    once = run(script, app_text(current)).stdout
    assert run(script, once).stdout == once
    # An app write of the same settings must not become a chezmoi diff.
    assert once == app_text(json.loads(once))
    assert not once.endswith("\n")
    assert "caf\u00e9" in once


@pytest.mark.parametrize("raw", ['{"themeId": "x",', "[]", '"text"', "null"])
def test_input_that_is_not_a_json_object_is_left_unchanged(script, raw):
    result = run(script, raw)
    assert result.stdout == raw
    assert "leaving settings.json unchanged" in result.stderr


class Home:
    """Real chezmoi from this source with a disposable destination and state."""

    def __init__(self, root: Path, openchamber: bool):
        self.root = root
        self.home = root / "home"
        self.home.mkdir()
        self.config = root / "chezmoi.toml"
        selection = "openchamber = true\n" if openchamber else ""
        self.config.write_text("[data.components.ai]\nopencode = true\n" + selection)
        self.target = self.home / TARGET

    def chezmoi(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["chezmoi", "--source", str(REPO), "--destination", str(self.home), "--config", str(self.config),
             "--persistent-state", str(self.root / "state.boltdb"), "--no-tty", "--refresh-externals=never",
             *args],
            capture_output=True, text=True, env={**clean_env(), "HOME": str(self.home)}, cwd=self.root,
        )

    def managed(self) -> list:
        result = self.chezmoi("managed", "--include", "files,dirs")
        assert result.returncode == 0, result.stderr
        return result.stdout.splitlines()

    def apply_settings(self, *extra: str) -> subprocess.CompletedProcess:
        targets = [self.home / ".config", self.target.parent, self.target]
        return self.chezmoi("apply", *extra, "--recursive=false", "--exclude", "scripts,externals",
                            *map(str, targets))


@pytest.mark.parametrize("selected", [True, False])
def test_component_gates_web_launcher_and_settings_but_not_tui(tmp_path, selected):
    managed = Home(tmp_path, selected).managed()
    assert ".local/bin/opencode2" in managed
    assert (".local/bin/openchamber-local" in managed) == selected
    settings = [p for p in managed if p.startswith(".config/openchamber")]
    assert settings == ([".config/openchamber", TARGET] if selected else [])


def test_chezmoi_first_install_reapply_and_app_state(tmp_path):
    box = Home(tmp_path, True)
    result = box.apply_settings()
    assert result.returncode == 0, result.stderr
    assert box.target.stat().st_mode & 0o777 == 0o600
    assert json.loads(box.target.read_text()) == {
        "opencodeBinary": str(box.home / ".local/bin/opencode2"),
        "useGlobalOpenCodeService": True,
    }

    # The app adds its own state and a sibling file; neither is touched.
    data = json.loads(box.target.read_text())
    data.update(desktopHosts=[{"id": "remote", "url": "https://example.invalid/"}], useGlobalOpenCodeService=False)
    box.target.write_text(app_text(data))
    sibling = box.target.parent / "devices.json"
    sibling.write_text("{}")
    result = box.apply_settings("--force")
    assert result.returncode == 0, result.stderr
    merged = json.loads(box.target.read_text())
    assert merged["desktopHosts"] == [{"id": "remote", "url": "https://example.invalid/"}]
    assert merged["useGlobalOpenCodeService"] is True
    assert sibling.read_text() == "{}"

    diff = box.chezmoi("diff", "--recursive=false", "--exclude", "scripts,externals", str(box.target))
    assert diff.returncode == 0, diff.stderr
    assert diff.stdout == ""
