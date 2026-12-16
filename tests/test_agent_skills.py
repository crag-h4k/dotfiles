# tests/test_agent_skills.py
"""Regression tests for the public cross-harness agent-skill contract."""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
# Keep real applies offline: skip the archive external chezmoi downloads to
# list, and send any other download to a closed port so it fails fast.
OFFLINE_ENVIRONMENT = {
    "DOTFILES_TEST_SKIP_ARCHIVES": "1",
    "HTTPS_PROXY": "http://127.0.0.1:9",
    "HTTP_PROXY": "http://127.0.0.1:9",
    "NO_PROXY": "127.0.0.1,localhost",
}
MODULE_PATH = REPO_ROOT / "scripts/validate-agent-skills.py"
SPEC = importlib.util.spec_from_file_location("validate_agent_skills", MODULE_PATH)
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class PublicTextTests(unittest.TestCase):
    def assert_rejected(self, text: str, category: str) -> None:
        findings = VALIDATOR.scan_public_text("fixture", text)
        self.assertTrue(
            any(category in finding for finding in findings),
            msg=f"expected {category!r} finding, got {findings!r}",
        )

    def test_rejects_identity_and_internal_markers(self) -> None:
        self.assert_rejected("/Users/" + "sample-person/work/file", "real home path")
        self.assert_rejected("~/" + "work/project/file", "work-tree shorthand")
        self.assert_rejected("person@" + "company.example", "corporate email")
        self.assert_rejected("Example" + "Corp", "corporate name")
        self.assert_rejected("project-" + "codename: sample", "internal codename")
        self.assert_rejected("PROJ" + "-123", "Jira-style identifier")

    def test_rejects_credentials_and_private_integrations(self) -> None:
        self.assert_rejected("AK" + "IA" + "A" * 16, "cloud access-key")
        self.assert_rejected("gh" + "p_" + "a" * 20, "service token")
        self.assert_rejected("api_" + "key = realvalue123", "credential assignment")
        self.assert_rejected(
            "https" + "://service." + "corp.example/api", "private endpoint"
        )
        self.assert_rejected("mcp" + ': {"servers": {}}', "private MCP")

    def test_rejects_mutable_and_unexpected_urls(self) -> None:
        self.assert_rejected(
            "https" + "://raw.githubusercontent.com/example/project/"
            + "main/SKILL.md",
            "mutable ref",
        )
        self.assert_rejected(
            "https" + "://downloads." + "example.net/skill.md", "unexpected host"
        )

    def test_allows_generic_public_examples(self) -> None:
        text = (
            "$HOME/.agents/skills/example\n"
            "https" + "://github.com/example/project/tree/"
            + "a" * 40
            + "/skills/example\n"
            "maintainer@" + "example.invalid\n"
            "SHA-256\n"
        )
        self.assertEqual(VALIDATOR.scan_public_text("fixture", text), [])


class LayoutRejectionTests(unittest.TestCase):
    def make_root(self) -> Path:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name)
        skill_root = root / "home/dot_agents/skills"
        skill_root.mkdir(parents=True)
        for skill_id in VALIDATOR.SKILL_IDS:
            (skill_root / f"symlink_{skill_id}").write_text(
                f"../../.local/share/agent-skills/{skill_id}\n",
                encoding="utf-8",
            )
        claude_root = root / "home/dot_claude"
        claude_root.mkdir(parents=True)
        (claude_root / "symlink_skills").write_text("../.agents/skills\n", encoding="utf-8")
        canonical = root / "home/dot_local/share/agent-skills"
        (canonical / "handoff/scripts").mkdir(parents=True)
        (canonical / "readonly_PROVENANCE.md").touch()
        (canonical / "handoff/readonly_SKILL.md").touch()
        (canonical / "handoff/scripts/readonly_executable_snapshot.sh").touch()
        (canonical / "ov-experience-memory/readonly_SKILL.md").parent.mkdir()
        (canonical / "ov-experience-memory/readonly_SKILL.md").touch()
        (canonical / "openviking-cleanup").mkdir()
        (canonical / "openviking-cleanup/readonly_SKILL.md").touch()
        (canonical / "openviking-import").mkdir()
        (canonical / "openviking-import/readonly_SKILL.md").touch()
        for skill_id in VALIDATOR.CAVEMAN_SKILL_IDS:
            private_dir = canonical / f"private_{skill_id}"
            private_dir.mkdir()
            (private_dir / ".keep").touch()
        for skill_id in VALIDATOR.GIT_SKILL_IDS:
            package = canonical / skill_id
            package.mkdir()
            (package / "readonly_SKILL.md").touch()
            (package / "readonly_LICENSE").touch()
        for relative in VALIDATOR.DOTFILES_SKILL_FILES:
            path = canonical / "chezmoi-dotfiles" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for relative in VALIDATOR.COMPAT_SKILL_FILES:
            path = canonical / "dotfiles-compat" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        return root

    def test_accepts_canonical_first_party_layout(self) -> None:
        self.assertEqual(VALIDATOR.validate_layout(self.make_root()), [])

    def test_experience_adapter_requires_its_discovery_id(self) -> None:
        root = self.make_root()
        adapter = root / "home/dot_local/share/agent-skills/ov-experience-memory/readonly_SKILL.md"
        adapter.write_text("---\nname: unrelated\ndescription: Test\n---\n")
        self.assertTrue(any(
            "discovery ID" in error
            for error in VALIDATOR.validate_experience_adapter(root)
        ))

    def test_allows_the_claude_compatibility_root_link(self) -> None:
        root = self.make_root()
        self.assertEqual(VALIDATOR.validate_layout(root), [])

    def test_rejects_other_whole_directory_symlink_sources(self) -> None:
        root = self.make_root()
        (root / "home/dot_agents/symlink_skills").touch()
        findings = VALIDATOR.validate_layout(root)
        self.assertTrue(any("whole-directory" in finding for finding in findings))

    def test_rejects_unexpected_harness_skill_file(self) -> None:
        root = self.make_root()
        (root / "home/dot_agents/skills/extra-skill.md").touch()
        findings = VALIDATOR.validate_layout(root)
        self.assertTrue(any("unexpected harness" in finding for finding in findings))


class RepositoryContractTests(unittest.TestCase):
    def test_repository_contract(self) -> None:
        self.assertEqual(VALIDATOR.validate_repository(REPO_ROOT), [])

    def test_git_skill_manifest_rejects_wrong_ids_tool_grants_and_changed_license(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            relative = "home/dot_local/share/agent-skills"
            for skill_id in VALIDATOR.GIT_SKILL_IDS:
                shutil.copytree(REPO_ROOT / relative / skill_id, root / relative / skill_id)
            self.assertEqual(VALIDATOR.validate_git_skill_manifests(root), [])
            package = root / relative / "git-publish"
            manifest = package / "readonly_SKILL.md"
            manifest.write_text(manifest.read_text().replace("name: git-publish", "name: wrong-id\nallowed-tools: Bash"))
            (package / "readonly_LICENSE").write_text("Missing MIT notice\n")
            findings = VALIDATOR.validate_git_skill_manifests(root)
            self.assertTrue(any("discovery ID" in finding for finding in findings))
            self.assertTrue(any("pre-approve" in finding for finding in findings))
            self.assertTrue(any("MIT notice" in finding for finding in findings))

    def test_skills_read_the_directory_variables_that_zshenv_exports(self) -> None:
        self.assertEqual(VALIDATOR.validate_directory_contract(REPO_ROOT), [])
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name)
        for relative in ("home/dot_zshenv.tmpl", *VALIDATOR.DIRECTORY_VARIABLES.values()):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("unrelated\n")
        findings = VALIDATOR.validate_directory_contract(root)
        for name, skill in VALIDATOR.DIRECTORY_VARIABLES.items():
            self.assertIn(f"home/dot_zshenv.tmpl does not export {name}", findings)
            self.assertIn(f"{skill}: does not read {name}", findings)

    def test_public_scan_covers_the_ricer_definition(self) -> None:
        relative = "home/dot_config/opencode/agents/ricer.md"
        self.assertIn(relative, VALIDATOR.PUBLIC_TEXT_FILES)
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        root = Path(temp_dir.name)
        target = root / relative
        target.parent.mkdir(parents=True)
        target.write_text("/Users/" + "sample-person/private-agent\n")
        findings = VALIDATOR.validate_public_text(root)
        self.assertIn(f"{relative}: contains real home path", findings)


class SkillDeploymentTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name)
        self.destination = self.root / "home"
        self.destination.mkdir()
        self.config = self.root / "chezmoi.toml"
        self.env = os.environ.copy()
        self.env.update({
            "HOME": str(self.destination),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
            **OFFLINE_ENVIRONMENT,
        })

    def run_chezmoi(self, command: str, *args: str) -> bytes:
        result = subprocess.run(
            [
                "chezmoi", command,
                "--source", str(REPO_ROOT),
                "--config", str(self.config),
                "--destination", str(self.destination),
                "--exclude=scripts,externals",
                "--refresh-externals=never",
                "--no-tty",
                *args,
            ],
            env=self.env,
            capture_output=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout

    def test_every_ai_feature_gates_the_skill_and_excludes_guidance(self) -> None:
        for features in (set(), *({name} for name in VALIDATOR.AI_FEATURES)):
            with self.subTest(features=features):
                self.config.write_text(VALIDATOR.component_config(features))
                managed = self.run_chezmoi("managed", "--path-style=relative").decode().splitlines()
                instructions = [path for path in managed if Path(path).name == "AGENTS.md"]
                self.assertEqual(instructions, [".config/opencode/AGENTS.md"] if features == {"opencode"} else [])
                for target in (
                    ".local/share/agent-skills/chezmoi-dotfiles/SKILL.md",
                    ".local/share/agent-skills/chezmoi-dotfiles/references/workflows.md",
                    ".local/share/agent-skills/chezmoi-dotfiles/references/decisions.md",
                    ".agents/skills/chezmoi-dotfiles",
                    ".local/share/agent-skills/dotfiles-compat/SKILL.md",
                    ".local/share/agent-skills/dotfiles-compat/references/opencode.md",
                    ".local/share/agent-skills/dotfiles-compat/references/upstreams.md",
                    ".agents/skills/dotfiles-compat",
                    ".claude/skills",
                    ".config/opencode/commands/dotfiles.md",
                ):
                    self.assertEqual(target in managed, bool(features), target)
                for skill_id in VALIDATOR.GIT_SKILL_IDS:
                    for target in (
                        f".local/share/agent-skills/{skill_id}/SKILL.md",
                        f".local/share/agent-skills/{skill_id}/LICENSE",
                        f".agents/skills/{skill_id}",
                    ):
                        self.assertEqual(target in managed, bool(features), target)
                for command in ("publish", "pr-watch", "worktree"):
                    target = f".config/opencode/commands/{command}.md"
                    self.assertEqual(target in managed, bool(features), target)
                for target in (
                    ".config/opencode/agents/auto.md",
                    ".config/opencode/agents/yolo.md",
                    ".config/opencode/agents/ricer.md",
                    ".config/opencode/plugins/session-workflow/index.ts",
                    ".config/opencode/plugins/session-workflow/tui.tsx",
                    ".config/opencode/plugins/session-workflow/workflow.mjs",
                ):
                    self.assertEqual(target in managed, features == {"opencode"}, target)

    def test_git_skills_apply_as_readonly_packages_without_replacing_local_skills(self) -> None:
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        independent = self.destination / ".agents/skills/local-example/SKILL.md"
        independent.parent.mkdir(parents=True)
        independent.write_text("Keep local skill\n")
        for skill_id in VALIDATOR.GIT_SKILL_IDS:
            canonical = self.destination / ".local/share/agent-skills" / skill_id
            targets = [canonical, self.destination / ".agents/skills" / skill_id]
            for target in targets:
                target.parent.mkdir(parents=True, exist_ok=True)
            self.run_chezmoi("apply", "--", *(str(target) for target in targets))
            for filename in ("SKILL.md", "LICENSE"):
                deployed = canonical / filename
                source = REPO_ROOT / "home/dot_local/share/agent-skills" / skill_id / f"readonly_{filename}"
                self.assertEqual(deployed.read_bytes(), source.read_bytes())
                self.assertEqual(deployed.stat().st_mode & 0o222, 0)
        for linked in targets[1:]:
            self.assertTrue(linked.is_symlink())
            self.assertEqual(linked.resolve(), canonical.resolve())
        self.assertEqual(independent.read_text(), "Keep local skill\n")

    def test_archive_omits_repository_guidance(self) -> None:
        self.config.write_text(VALIDATOR.component_config(set(VALIDATOR.AI_FEATURES)))
        archive = self.run_chezmoi("archive", "--format=tar")
        with tarfile.open(fileobj=io.BytesIO(archive)) as rendered:
            instructions = [entry.name for entry in rendered if Path(entry.name).name == "AGENTS.md"]
            self.assertEqual(instructions, [".config/opencode/AGENTS.md"])

    def test_ricer_apply_preserves_independent_local_agents(self) -> None:
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        agents = self.destination / ".config/opencode/agents"
        agents.mkdir(parents=True)
        independent = agents / "local-example.md"
        independent.write_text("Independent local agent\n")
        self.run_chezmoi("apply", "--", str(agents))
        source = REPO_ROOT / "home/dot_config/opencode/agents/ricer.md"
        deployed = agents / "ricer.md"
        self.assertEqual(deployed.read_bytes(), source.read_bytes())
        header = deployed.read_text().split("---\n", maxsplit=2)[1]
        self.assertIn("\nmode: subagent\n", header)
        self.assertNotIn("\nmodel:", header)
        self.assertEqual(independent.read_text(), "Independent local agent\n")

    def test_global_opencode_instructions_preserve_local_content(self) -> None:
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        target = self.destination / ".config/opencode/AGENTS.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Local rules\n\nKeep my custom rule.\n")
        target.chmod(0o600)
        self.run_chezmoi("apply", "--", str(target))
        first = target.read_text()
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertIn("Keep my custom rule.", first)
        self.assertIn("`question` tool", first)
        self.assertIn("Before any mutating Git operation", first)
        self.assertIn("Only when the active primary agent is YOLO", first)
        self.assertIn("chore: merge <base> into <branch>", first)
        self.assertIn("at least two candidate commit messages", first)
        self.assertIn("Release Please Conventional Commit", first)
        self.assertIn("Before `terraform apply` or `terraform destroy`", first)
        search_start = "<!-- dotfiles:shell-search:start -->"
        search_end = "<!-- dotfiles:shell-search:end -->"
        self.assertEqual(first.count(search_start), 1)
        search_body = first.split(search_start)[1].split(search_end)[0]
        self.assertIn("`rg`", search_body)
        workspace_start = "<!-- dotfiles:agent-workspace:start -->"
        workspace_end = "<!-- dotfiles:agent-workspace:end -->"
        self.assertEqual(first.count(workspace_start), 1)
        workspace_body = first.split(workspace_start)[1].split(workspace_end)[0]
        # The rule names the rendered agent workspace (default ~/agents), not a
        # placeholder, so agents can write there without resolving anything.
        for subdir in ("scripts", "tools", "scratch", "tmp"):
            self.assertIn(f"`{self.destination}/agents/{subdir}", workspace_body)
        self.assertNotIn("{agents}", workspace_body)
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), first)
        old = first.replace(
            "Before any mutating Git operation (including add, commit, push, rm, reset,\n"
            "clean, checkout, restore, and worktree changes), use `question` to get my\n"
            "explicit authorization for that operation. Read-only Git operations are fine.\n"
            "Fetching a base branch and merging it into the current feature branch (no\n"
            "rebase, no force, message `chore: merge <base> into <branch>`) is pre-approved;\n"
            "a push still needs approval.\n"
            "Before a commit, present at least two candidate commit messages that follow\n"
            "this repo's Release Please Conventional Commit conventions, then ask me to\n"
            "choose one with `question`. Permission prompts do not replace this decision.\n"
            "Before `terraform apply` or `terraform destroy` (or a `tf`, `tofu`, or\n"
            "`terragrunt` equivalent), use `question` to get my explicit authorization,\n"
            "showing the directory, backend or workspace, and command. Approval covers that\n"
            "run only. Permission prompts and Auto approvals do not replace this decision.\n",
            "",
        )
        target.write_text(old.replace(search_body, "\nOutdated search rule.\n"))
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), first)

    def test_openviking_memory_rule_follows_selection_and_removes_cleanly(self) -> None:
        target = self.destination / ".config/opencode/AGENTS.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Local rules\n\nKeep my custom rule.\n")
        target.chmod(0o600)
        marker = "<!-- dotfiles:openviking-memory:start -->"
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        self.run_chezmoi("apply", "--", str(target))
        without = target.read_text()
        self.assertNotIn(marker, without)
        self.assertNotIn("openviking_find", without)
        self.config.write_text(VALIDATOR.component_config({"opencode", "openviking"}))
        self.run_chezmoi("apply", "--", str(target))
        selected = target.read_text()
        self.assertIn("Keep my custom rule.", selected)
        self.assertEqual(selected.count(marker), 1)
        memory_end = "<!-- dotfiles:openviking-memory:end -->"
        memory_body = selected.split(marker)[1].split(memory_end)[0]
        self.assertIn("openviking_find", memory_body)
        self.assertIn('context_type=["skill"]', memory_body)
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), selected)
        target.write_text(selected.replace(memory_body, "\nOld memory rule.\n"))
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), selected)
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), without)

    def test_soul_block_is_managed_and_continuity_follows_openviking(self) -> None:
        target = self.destination / ".config/opencode/AGENTS.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Local rules\n\nKeep my custom rule.\n")
        target.chmod(0o600)
        start = "<!-- dotfiles:soul:start -->"
        end = "<!-- dotfiles:soul:end -->"
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        self.run_chezmoi("apply", "--", str(target))
        without = target.read_text()
        self.assertIn("Keep my custom rule.", without)
        self.assertEqual(without.count(start), 1)
        body = without.split(start)[1].split(end)[0]
        for heading in ("## Soul", "### Vibe", "### Core truths", "### Boundaries",
                        "### Praise and pushback"):
            self.assertIn(heading, body)
        self.assertNotIn("### Continuity", body)
        self.assertNotIn("OpenViking", body)
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), without)
        self.config.write_text(VALIDATOR.component_config({"opencode", "openviking"}))
        self.run_chezmoi("apply", "--", str(target))
        selected = target.read_text()
        self.assertEqual(selected.count(start), 1)
        selected_body = selected.split(start)[1].split(end)[0]
        self.assertIn("### Continuity", selected_body)
        self.assertIn("OpenViking", selected_body)
        target.write_text(selected.replace(selected_body, "\nOld soul.\n"))
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), selected)
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.read_text(), without)

    def test_handoff_snapshot_is_readonly_and_directly_executable(self) -> None:
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        target = self.destination / ".local/share/agent-skills/handoff/scripts/snapshot.sh"
        target.parent.mkdir(parents=True)
        self.run_chezmoi("apply", "--", str(target))
        self.assertEqual(target.stat().st_mode & 0o777, 0o555)
        env = self.env.copy()
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            env.pop(key, None)
        result = subprocess.run(
            [str(target)], cwd=self.destination, env=env,
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("git: no", result.stdout)

    def test_apply_preserves_local_skills_and_resolves_one_canonical_copy(self) -> None:
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        independent = self.destination / ".agents/skills/local-example/SKILL.md"
        independent.parent.mkdir(parents=True)
        independent.write_text("Independent local skill\n")
        canonical = self.destination / ".local/share/agent-skills/chezmoi-dotfiles"
        targets = [
            canonical,
            self.destination / ".agents/skills/chezmoi-dotfiles",
            self.destination / ".claude/skills",
            self.destination / ".config/opencode/commands/dotfiles.md",
        ]
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
        self.run_chezmoi("apply", "--", *(str(path) for path in targets))
        for relative in VALIDATOR.DOTFILES_SKILL_FILES:
            deployed = canonical / relative.replace("readonly_", "")
            source = REPO_ROOT / "home/dot_local/share/agent-skills/chezmoi-dotfiles" / relative
            self.assertEqual(deployed.read_bytes(), source.read_bytes())
            self.assertEqual(deployed.stat().st_mode & 0o222, 0)
        linked = self.destination / ".agents/skills/chezmoi-dotfiles"
        self.assertTrue(linked.is_symlink())
        self.assertEqual(linked.resolve(), canonical.resolve())
        self.assertEqual((linked / "SKILL.md").read_bytes(), (canonical / "SKILL.md").read_bytes())
        claude_root = self.destination / ".claude/skills"
        self.assertTrue(claude_root.is_symlink())
        self.assertEqual(claude_root.resolve(), (self.destination / ".agents/skills").resolve())
        self.assertEqual((claude_root / "chezmoi-dotfiles/SKILL.md").read_bytes(), (canonical / "SKILL.md").read_bytes())
        self.assertEqual(independent.read_text(), "Independent local skill\n")

    def test_compat_skill_applies_read_only_with_one_canonical_copy(self) -> None:
        self.config.write_text(VALIDATOR.component_config({"opencode"}))
        canonical = self.destination / ".local/share/agent-skills/dotfiles-compat"
        linked = self.destination / ".agents/skills/dotfiles-compat"
        for target in (canonical, linked):
            target.parent.mkdir(parents=True, exist_ok=True)
        self.run_chezmoi("apply", "--", str(canonical), str(linked))
        for relative in VALIDATOR.COMPAT_SKILL_FILES:
            deployed = canonical / relative.replace("readonly_", "")
            source = REPO_ROOT / "home/dot_local/share/agent-skills/dotfiles-compat" / relative
            self.assertEqual(deployed.read_bytes(), source.read_bytes())
            self.assertEqual(deployed.stat().st_mode & 0o222, 0)
        self.assertTrue(linked.is_symlink())
        self.assertEqual(linked.resolve(), canonical.resolve())
        self.assertEqual(
            (linked / "references/opencode.md").read_bytes(),
            (canonical / "references/opencode.md").read_bytes(),
        )

    def test_first_party_manifest_check_covers_the_compat_skill(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            relative = "home/dot_local/share/agent-skills"
            for skill_id in VALIDATOR.FIRST_PARTY_SKILL_IDS:
                shutil.copytree(REPO_ROOT / relative / skill_id, root / relative / skill_id)
            self.assertEqual(VALIDATOR.validate_maintainer_skill(root), [])
            manifest = root / relative / "dotfiles-compat/readonly_SKILL.md"
            manifest.write_text(manifest.read_text().replace(
                "name: dotfiles-compat", "name: wrong-id\nallowed-tools: Bash", 1))
            findings = VALIDATOR.validate_maintainer_skill(root)
            self.assertTrue(any("discovery ID" in finding for finding in findings))
            self.assertTrue(any("pre-approve" in finding for finding in findings))


if __name__ == "__main__":
    unittest.main()
