#!/usr/bin/env python3
# tests/test_package_run.py
"""Exercise package checks and explicit update requests through real chezmoi."""

import fcntl
import os
import pty
import shutil
import subprocess
import sys
import tempfile
import termios
import threading
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
# Keep real applies offline: skip the archive external chezmoi downloads to
# list, and send any other download to a closed port so it fails fast.
OFFLINE_ENVIRONMENT = {
    "DOTFILES_TEST_SKIP_ARCHIVES": "1",
    "HTTPS_PROXY": "http://127.0.0.1:9",
    "HTTP_PROXY": "http://127.0.0.1:9",
    "NO_PROXY": "127.0.0.1,localhost",
}


class PackageRunTest(unittest.TestCase):
    def setUp(self):
        # Git hooks export repository paths that override the fixture's cwd.
        self.enterContext(patch.dict(
            os.environ,
            {
                **{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
                **OFFLINE_ENVIRONMENT,
            },
            clear=True,
        ))
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        shutil.copytree(
            REPO,
            self.repo,
            ignore=shutil.ignore_patterns(".git", "vendor", "__pycache__"),
        )
        self.confirm_log = self.root / "confirm.log"
        (self.repo / "scripts" / "confirm-install.sh").write_text(
            "#!/usr/bin/env bash\n"
            "printf 'called\\n' >>\"$TEST_CONFIRM_LOG\"\n"
            "printf '%s\\n' \"$TEST_INSTALL_CHOICE\"\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def seed_config(
        self, *, package_run=None, install_mode="configs", component_selection="1 2 3 4",
        ai_selection="",
    ):
        config = self.root / "seed.toml"
        lines = [
            "[data]",
            f'componentSelection = "{component_selection}"',
            'gitSelection = "ignore_global"',
            f'aiSelection = "{ai_selection}"',
            'terminalSelection = ""',
            'palette = "dracula"',
            'zshTheme = "gud"',
        ]
        if install_mode is not None:
            lines.append(f'installMode = "{install_mode}"')
        if package_run is not None:
            lines.append(f"packageRun = {package_run}")
        config.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return config

    def run_init(self, config, *, choice="packages", extra_env=None):
        generated = self.root / "generated.toml"
        destination = self.root / "home"
        destination.mkdir(exist_ok=True)
        env = os.environ.copy()
        env.update(
            {
                "TEST_CONFIRM_LOG": str(self.confirm_log),
                "TEST_INSTALL_CHOICE": choice,
            }
        )
        env.pop("DOTFILES_INSTALL_MODE", None)
        env.pop("DOTFILES_NO_TUI", None)
        env.pop("DOTFILES_PACKAGE_UPDATE", None)
        env.pop("DOTFILES_ASSUME_YES", None)
        if extra_env:
            env.update(extra_env)

        master, slave = pty.openpty()

        def child_setup():
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

        command = [
            "chezmoi",
            "--source",
            str(self.repo),
            "--config",
            str(config),
            "--destination",
            str(destination),
            "--refresh-externals=never",
            "init",
            "--config-path",
            str(generated),
        ]
        process = subprocess.Popen(
            command,
            stdin=slave,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=env,
            preexec_fn=child_setup,
            close_fds=True,
        )

        def drain():
            try:
                while os.read(master, 4096):
                    pass
            except OSError:
                pass

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        os.close(slave)
        _, stderr = process.communicate(timeout=30)
        os.close(master)
        reader.join(timeout=2)
        self.assertEqual(process.returncode, 0, stderr.decode())
        with generated.open("rb") as handle:
            return tomllib.load(handle)["data"]

    def headless_init(self, config, generated, *, extra_env, apply=False):
        destination = self.root / "headless-home"
        destination.mkdir(exist_ok=True)
        env = os.environ.copy()
        env.update(
            {
                "HOME": str(destination),
                "XDG_CONFIG_HOME": str(self.root / "xdg-config"),
                "XDG_STATE_HOME": str(self.root / "xdg-state"),
                "DOTFILES_NO_TUI": "1",
            }
        )
        for name in (
            "DOTFILES_INSTALL_MODE",
            "DOTFILES_PACKAGE_UPDATE",
            "DOTFILES_ASSUME_YES",
        ):
            env.pop(name, None)
        env.update(extra_env)
        command = [
            shutil.which("chezmoi"),
            "--source",
            str(self.repo),
            "--config",
            str(config),
            "--destination",
            str(destination),
            "--refresh-externals=never",
            "init",
        ]
        if apply:
            command.extend(["--apply", "--exclude=externals"])
        command.extend(["--config-path", str(generated), "--no-tty"])
        return subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            timeout=30,
            check=False,
        )

    def test_package_resolver_change_updates_installer_content(self):
        config = self.seed_config(install_mode="configs")
        template = (
            self.repo / "home" / ".chezmoiscripts" / "run_after_00-install.sh.tmpl"
        ).read_text(encoding="utf-8")

        def render():
            result = subprocess.run(
                ["chezmoi", "--source", str(self.repo), "--config", str(config), "execute-template"],
                input=template, text=True, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, timeout=30, check=True,
            )
            return result.stdout

        before = render()
        self.assertEqual(render(), before)
        resolver = self.repo / "scripts" / "package-resolve.sh"
        resolver.write_text(resolver.read_text(encoding="utf-8") + "\n# changed input\n", encoding="utf-8")
        self.assertNotEqual(render(), before)

    def plan_signature(self, flags):
        env = {key: value for key, value in os.environ.items() if not key.startswith("INSTALL_")}
        env.update(flags)
        result = subprocess.run(
            ["bash", "-c", 'source "$1/scripts/common.sh"; package_plan_signature', "_", str(self.repo)],
            env=env, capture_output=True, text=True, timeout=30, check=True,
        )
        return result.stdout

    def test_approval_at_init_matches_the_plan_signature_at_apply(self):
        # The approval saved by init is honored at apply only when both sides hash
        # the same selection. A mismatch silently falls back to a second prompt.
        env_log = self.root / "confirm.env"
        (self.repo / "scripts" / "confirm-install.sh").write_text(
            "#!/usr/bin/env bash\n"
            'env >"$TEST_CONFIRM_ENV"\n'
            "printf 'packages\\n'\n",
            encoding="utf-8",
        )
        self.run_init(
            self.seed_config(package_run=1, install_mode="packages",
                             component_selection="1 2 3 4 5", ai_selection="4 8"),
            extra_env={"DOTFILES_PACKAGE_UPDATE": "1", "TEST_CONFIRM_ENV": str(env_log)},
        )
        init_flags = dict(
            line.split("=", 1) for line in env_log.read_text(encoding="utf-8").splitlines()
            if line.startswith("INSTALL_")
        )
        self.assertEqual(init_flags["INSTALL_AI_OPENCODE"], "true")
        template = (
            self.repo / "home" / ".chezmoiscripts" / "run_after_00-install.sh.tmpl"
        ).read_text(encoding="utf-8")
        rendered = subprocess.run(
            ["chezmoi", "--source", str(self.repo), "--config", str(self.root / "generated.toml"),
             "execute-template"],
            input=template, text=True, capture_output=True, timeout=30, check=True,
        ).stdout
        apply_flags = dict(
            line[len("export "):].split("=", 1) for line in rendered.splitlines()
            if line.startswith("export INSTALL_")
        )
        self.assertEqual(apply_flags["INSTALL_AI_OPENVIKING"], "true")
        self.assertEqual(self.plan_signature(init_flags), self.plan_signature(apply_flags))

    def test_scoped_packages_increments(self):
        data = self.run_init(
            self.seed_config(package_run=7),
            extra_env={"DOTFILES_PACKAGE_UPDATE": "1"},
        )
        self.assertEqual(data["packageRun"], 8)
        self.assertEqual(data["installMode"], "packages")
        self.assertEqual(self.confirm_log.read_text(encoding="utf-8"), "called\n")

    def test_interactive_configs_keeps_counter(self):
        data = self.run_init(
            self.seed_config(package_run=7, install_mode="packages"),
            choice="configs",
            extra_env={"DOTFILES_PACKAGE_UPDATE": "1"},
        )
        self.assertEqual(data["packageRun"], 7)
        self.assertEqual(data["installMode"], "configs")

    def test_automation_keeps_counter(self):
        data = self.run_init(
            self.seed_config(package_run=7),
            extra_env={
                "DOTFILES_INSTALL_MODE": "packages",
                "DOTFILES_NO_TUI": "1",
            },
        )
        self.assertEqual(data["packageRun"], 7)
        self.assertFalse(self.confirm_log.exists())

    def test_reinit_keeps_counter(self):
        data = self.run_init(
            self.seed_config(package_run=7),
            extra_env={"DOTFILES_NO_TUI": "1"},
        )
        self.assertEqual(data["packageRun"], 7)
        self.assertFalse(self.confirm_log.exists())

    def test_first_packages_is_one(self):
        data = self.run_init(
            self.seed_config(package_run=None, install_mode=None),
            extra_env={"DOTFILES_NO_TUI": "1"},
        )
        self.assertEqual(data["packageRun"], 1)

    def test_headless_update_requires_complete_opt_in(self):
        cases = (
            {"DOTFILES_PACKAGE_UPDATE": "1"},
            {
                "DOTFILES_PACKAGE_UPDATE": "1",
                "DOTFILES_INSTALL_MODE": "packages",
            },
            {
                "DOTFILES_PACKAGE_UPDATE": "1",
                "DOTFILES_ASSUME_YES": "1",
            },
        )
        for index, env in enumerate(cases):
            with self.subTest(env=env):
                result = self.headless_init(
                    self.seed_config(package_run=4),
                    self.root / f"rejected-{index}.toml",
                    extra_env=env,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(
                    "Headless package update requires DOTFILES_PACKAGE_UPDATE=1",
                    result.stderr,
                )

    def test_every_apply_runs_installer_without_incrementing_package_run(self):
        counter = self.root / "install-count"
        (self.repo / "scripts" / "install.sh").write_text(
            "#!/usr/bin/env bash\n"
            f"printf 'run\\n' >>{str(counter)!r}\n",
            encoding="utf-8",
        )
        env = {
            "DOTFILES_PACKAGE_UPDATE": "1",
            "DOTFILES_INSTALL_MODE": "packages",
            "DOTFILES_ASSUME_YES": "1",
        }
        seed = self.seed_config(
            package_run=4,
            install_mode="configs",
            component_selection="8",
        )
        first = self.root / "headless-first.toml"
        result = self.headless_init(seed, first, extra_env=env, apply=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(counter.read_text(encoding="utf-8"), "run\n")
        with first.open("rb") as handle:
            self.assertEqual(tomllib.load(handle)["data"]["packageRun"], 5)

        destination = self.root / "headless-home"
        plain_env = os.environ.copy()
        plain_env.update(
            {
                "HOME": str(destination),
                "XDG_CONFIG_HOME": str(self.root / "xdg-config"),
                "XDG_STATE_HOME": str(self.root / "xdg-state"),
                "DOTFILES_NO_TUI": "1",
            }
        )
        for name in (
            "DOTFILES_INSTALL_MODE",
            "DOTFILES_PACKAGE_UPDATE",
            "DOTFILES_ASSUME_YES",
        ):
            plain_env.pop(name, None)
        plain = subprocess.run(
            [
                shutil.which("chezmoi"),
                "--source",
                str(self.repo),
                "--config",
                str(first),
                "--destination",
                str(destination),
                "apply",
                "--exclude=externals",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=plain_env,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertEqual(counter.read_text(encoding="utf-8"), "run\nrun\n")

        refreshed = subprocess.run(
            [*plain.args, "--refresh-externals"],
            stdin=subprocess.DEVNULL, capture_output=True, env=plain_env,
            text=True, timeout=30, check=False,
        )
        self.assertEqual(refreshed.returncode, 0, refreshed.stderr)
        self.assertEqual(counter.read_text(encoding="utf-8"), "run\n" * 3)

        stubs = self.root / "update-bin"
        stubs.mkdir()
        git_log = self.root / "update-git.log"
        (stubs / "git").write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >>{str(git_log)!r}\n",
            encoding="utf-8",
        )
        (stubs / "git").chmod(0o755)
        (self.repo / ".git").mkdir(exist_ok=True)
        update_env = {**plain_env, "PATH": f"{stubs}:{plain_env['PATH']}"}
        updated = subprocess.run(
            [*plain.args[:-2], "update", "--exclude=externals"],
            stdin=subprocess.DEVNULL, capture_output=True, env=update_env,
            text=True, timeout=30, check=False,
        )
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertIn("pull", git_log.read_text(encoding="utf-8"))
        self.assertEqual(counter.read_text(encoding="utf-8"), "run\n" * 4)

        second = self.root / "headless-second.toml"
        result = self.headless_init(first, second, extra_env=env, apply=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(counter.read_text(encoding="utf-8"), "run\n" * 5)
        with second.open("rb") as handle:
            self.assertEqual(tomllib.load(handle)["data"]["packageRun"], 6)

    def test_declined_packages_only_materialize_missing_external(self):
        real_git = shutil.which("git")
        remote = self.root / "external.git"
        subprocess.run([real_git, "init", "--bare", str(remote)], check=True)
        (self.repo / "home" / ".chezmoiexternal.toml").write_text(
            '[".zsh/test-plugin"]\n'
            'type = "git-repo"\n'
            f'url = "file://{remote}"\n'
            'refreshPeriod = "0"\n'
            '[".zsh/test-plugin".pull]\n'
            'args = ["--ff-only"]\n',
            encoding="utf-8",
        )

        stubs = self.root / "stubs"
        stubs.mkdir()
        git_log = self.root / "git.log"
        manager_log = self.root / "manager.log"
        (stubs / "git").write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >>{str(git_log)!r}\n"
            f"exec {real_git!r} \"$@\"\n",
            encoding="utf-8",
        )
        for manager in ("brew", "apt", "apt-get", "npm", "pip", "luarocks"):
            (stubs / manager).write_text(
                "#!/bin/sh\n"
                f"printf '%s %s\\n' {manager!r} \"$*\" >>{str(manager_log)!r}\n"
                "exit 97\n",
                encoding="utf-8",
            )
        for stub in stubs.iterdir():
            stub.chmod(0o755)

        generated = self.root / "declined.toml"
        destination = self.root / "declined-home"
        destination.mkdir()
        env = os.environ.copy()
        env.update(
            {
                "HOME": str(destination),
                "PATH": f"{stubs}:{env['PATH']}",
                "DOTFILES_INSTALL_MODE": "packages",
                "DOTFILES_NO_TUI": "1",
                "DOTFILES_PLAN_OS": "macos",
                "DOTFILES_TTY": str(self.root / "no-tty"),
                "DOTFILES_PKG_CONFIRM_SENTINEL": str(self.root / "no-sentinel"),
            }
        )
        env.pop("DOTFILES_ASSUME_YES", None)
        result = subprocess.run(
            [
                shutil.which("chezmoi"),
                "--source",
                str(self.repo),
                "--config",
                str(
                    self.seed_config(
                        package_run=0,
                        install_mode="packages",
                        component_selection="1",
                    )
                ),
                "--destination",
                str(destination),
                "init",
                "--apply",
                "--config-path",
                str(generated),
                "--no-tty",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((destination / ".zsh" / "test-plugin" / ".git").exists())
        git_calls = git_log.read_text(encoding="utf-8")
        self.assertIn("clone", git_calls)
        self.assertNotIn("submodule", git_calls)
        self.assertNotIn("fetch", git_calls)
        self.assertNotIn("pull", git_calls)
        self.assertFalse(manager_log.exists())


@unittest.skipUnless(shutil.which("git") and shutil.which("chezmoi"), "requires git and chezmoi")
class GitHookIsolationTest(unittest.TestCase):
    def test_chezmoi_init_preserves_calling_worktree(self):
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            caller = root / "caller"
            worktree = root / "worktree"

            def git(*args):
                return subprocess.run(
                    ["git", "-c", "core.hooksPath=/dev/null", *map(str, args)],
                    env=env, capture_output=True, text=True, check=True,
                ).stdout.strip()

            git("init", caller)
            git("-C", caller, "-c", "user.name=Fixture", "-c",
                "user.email=fixture@example.invalid", "commit", "--allow-empty", "-m", "fixture")
            git("-C", caller, "worktree", "add", "-b", "test-hook", worktree)
            git_dir = Path(git("-C", worktree, "rev-parse", "--absolute-git-dir"))
            config = caller / ".git" / "config"
            index = git_dir / "index"
            before = (config.read_bytes(), index.read_bytes())
            result = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "PackageRunTest.test_declined_packages_only_materialize_missing_external"],
                cwd=worktree,
                env={**env, "GIT_DIR": str(git_dir), "GIT_INDEX_FILE": str(index)},
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((config.read_bytes(), index.read_bytes()), before)
            self.assertEqual(git("-C", caller, "rev-parse", "--is-bare-repository"), "false")
            self.assertEqual(git("-C", worktree, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
