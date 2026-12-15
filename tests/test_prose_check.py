# tests/test_prose_check.py
"""Offline tests for the report-only prose-check CLI."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import textwrap
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "home/dot_local/bin/executable_prose-check"

STUB_SCANNER = textwrap.dedent('''\
    import json, sys
    path = sys.argv[1]
    findings, fence = [], False
    for number, line in enumerate(open(path, encoding="utf-8"), 1):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if not fence and "\\u2014" in line:
            findings.append({"rule": "em-dash", "label": "Em dash", "sev": "high",
                             "line": number, "match": "\\u2014"})
    print(json.dumps({"findings": findings}))
    sys.exit(len(findings))
''')

FIXING_LINTER = textwrap.dedent('''\
    #!/bin/sh
    for file; do
      case "$file" in --*) ;; *.md) printf 'rewritten\\n' > "$file" ;; esac
    done
    exit 0
''')

REPORTING_LINTER = textwrap.dedent('''\
    #!/bin/sh
    for file; do
      case "$file" in *.md)
        printf '%s:3:19 error MD009/no-trailing-spaces Trailing spaces\\n' "$file"
        printf '%s:4 error MD013/line-length Line length\\n' "$file" ;;
      esac
    done
    exit 1
''')


def load_cli():
    loader = importlib.machinery.SourceFileLoader("prose_check", str(CLI))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class ProseCheckTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.cli = load_cli()
        self.cli.HOME = self.home
        self.cli.UNSLOP = self.root / "missing-scanner.py"
        self.cli.CONFIG = self.root / "missing-config.toml"
        self.env = patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}/usr/bin:/bin"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def write(self, name, text):
        path = self.root / name
        path.write_text(textwrap.dedent(text), encoding="utf-8")
        return path

    def run_cli(self, *argv):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            code = self.cli.main([*argv, "--json"])
        return code, json.loads(output.getvalue())

    def rules(self, report):
        return {(item["line"], item["rule"]) for item in report["findings"]}

    def install(self, name, text):
        path = self.bin / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def use_stub_scanner(self):
        self.cli.UNSLOP = self.write("scanner.py", STUB_SCANNER)

    def test_clean_file_exits_zero(self):
        path = self.write("clean.md", "# Notes\n\nShort plain note.\n")
        code, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual(code, 0)
        self.assertEqual(report["findings"], [])

    def test_missing_path_fails(self):
        code, report = self.run_cli(str(self.root / "absent.md"), "--no-lint")
        self.assertEqual(code, 1)
        self.assertTrue(report["errors"])

    def test_built_in_dash_rules_run_without_the_scanner(self):
        path = self.write("dash.md", "Shipped \u2014 done.\n\nPages 3\u20135 apply.\n")
        code, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(report), {(1, "em-dash"), (3, "en-dash")})
        self.assertTrue(any("scanner not found" in note for note in report["notes"]))

    def test_scanner_owns_em_dashes_and_its_findings_merge(self):
        self.use_stub_scanner()
        path = self.write("dash.md", "Shipped \u2014 done.\n\nPages 3\u20135 apply.\n")
        _, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual(self.rules(report), {(1, "unslop/em-dash"), (3, "en-dash")})

    def test_draft_scans_text_fences_through_the_scanner(self):
        self.use_stub_scanner()
        path = self.write("fence.md", """\
            # Draft

            ```text
            We're live \u2014 thanks.
            ```

            ```sh
            echo "a \u2014 b"
            ```
            """)
        _, doc = self.run_cli(str(path), "--no-lint")
        _, draft = self.run_cli(str(path), "--no-lint", "--profile", "draft")
        self.assertEqual(self.rules(doc), set())
        self.assertEqual(self.rules(draft), {(4, "unslop/em-dash")})

    def test_pipes_only_fail_drafts_and_chat_and_code_is_skipped(self):
        path = self.write("pipes.md", "Pick A | B.\n\nRun `a | b` here.\n")
        _, doc = self.run_cli(str(path), "--no-lint")
        code, chat = self.run_cli(str(path), "--profile", "chat")
        self.assertEqual(self.rules(doc), set())
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(chat), {(1, "pipe")})

    def test_house_rules(self):
        path = self.write("house.md", """\
            The plan works -- mostly.

            Decided: ship it.

            Generated with Claude
            """)
        _, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual(self.rules(report), {(1, "double-hyphen"), (3, "decided-callout"), (5, "attribution")})

    def test_humanizer_rules(self):
        path = self.write("humanizer.md", """\
            # Installation

            Installation is simple.

            The gate serves as a check, highlighting the risk.

            Experts say it could potentially help. It was associated with the outage.

            He said \u201cyes\u201d. It replaces the previous approach.

            Run it. Run it again. Run it once more.
            """)
        _, report = self.run_cli(str(path), "--no-lint", "--severity", "low")
        found = {rule for _, rule in self.rules(report)}
        self.assertTrue({"heading-echo", "copula-swap", "ing-rider", "borrowed-authority",
                         "stacked-qualifiers", "vague-link", "curly-quotes", "previous-version",
                         "repeated-openers"} <= found)
        _, draft = self.run_cli(str(path), "--no-lint", "--severity", "low", "--profile", "draft")
        self.assertNotIn("previous-version", {rule for _, rule in self.rules(draft)})

    def test_low_findings_are_hidden_by_default_and_do_not_fail(self):
        path = self.write("low.md", "The tool serves as a gate.\n")
        code, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual((code, report["findings"]), (0, []))

    def test_hard_wrap_reports_once_per_paragraph_outside_fences(self):
        path = self.write("wrap.md", """\
            This paragraph was wrapped by an editor at a fixed width and so it keeps
            going on the next line and then on another line after that one too
            before it finally ends here.

            Thanks for the quick review and the approval on the pull request today.
            Dane

            ```text
            * TLSv1.3 (OUT), TLS handshake, Client hello (1) on a long line of output
            curl exit=35
            ```
            """)
        _, draft = self.run_cli(str(path), "--no-lint", "--profile", "draft")
        _, doc = self.run_cli(str(path), "--no-lint")
        self.assertEqual(self.rules(draft), {(2, "hard-wrap")})
        self.assertEqual(self.rules(doc), set())

    def test_ignore_marker_and_allow(self):
        path = self.write("ignore.md", "Keep this -- on purpose. <!-- prose-check-ignore -->\n\nA -- B.\n")
        _, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual(self.rules(report), {(3, "double-hyphen")})
        code, allowed = self.run_cli(str(path), "--no-lint", "--allow", "double-hyphen")
        self.assertEqual((code, allowed["findings"]), (0, []))

    def test_config_phrases(self):
        self.cli.CONFIG = self.write("config.toml", """\
            [[phrase]]
            pattern = '\\bspine\\b'
            message = "Say structure"
            severity = "high"
            """)
        path = self.write("phrase.md", "The OU spine holds.\n")
        code, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(report), {(1, "phrase")})

    def test_config_allow_suppresses_one_match_of_a_rule(self):
        self.cli.CONFIG = self.write("config.toml", """\
            [[allow]]
            rule = "double-hyphen"
            match = '^--$'
            [[allow]]
            rule = "attribution"
            """)
        path = self.write("allow.md", "A -- B.\n\nGenerated with Claude\n\nThe tool serves as a gate.\n")
        code, report = self.run_cli(str(path), "--no-lint", "--severity", "low")
        self.assertEqual(code, 0)
        self.assertEqual(self.rules(report), {(5, "copula-swap")})

    def test_lint_findings_and_draft_skips(self):
        self.install("markdownlint-cli2", REPORTING_LINTER)
        path = self.write("lint.md", "# Title\n\ntext\n")
        code, doc = self.run_cli(str(path))
        _, draft = self.run_cli(str(path), "--profile", "draft")
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(doc), {(3, "MD009"), (4, "MD013")})
        self.assertEqual(self.rules(draft), {(3, "MD009")})

    def test_lint_never_leaves_a_file_changed(self):
        self.install("markdownlint-cli2", FIXING_LINTER)
        path = self.write("fixed.md", "# Title\n\ntrailing   \n")
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        code, report = self.run_cli(str(path))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(report), {(1, "lint-fix-reverted")})

    def test_missing_linter_is_a_note(self):
        path = self.write("nolint.md", "# Title\n\nPlain.\n")
        code, report = self.run_cli(str(path))
        self.assertEqual(code, 0)
        self.assertIn("markdownlint-cli2 not found; lint skipped", report["notes"])


if __name__ == "__main__":
    unittest.main()
