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
import sys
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

STUB_VALE = textwrap.dedent('''\
    #!/bin/sh
    for last; do :; done
    case "$last" in *broken*) echo "E100 config error" >&2; exit 2 ;; esac
    printf '{"%s":[{"Check":"ai-tells.PseudoCleft","Message":"AI pseudo-cleft","Severity":"error","Line":2,"Match":"What I found"}]}\\n' "$last"
''')

SHORT_SENTENCES = ("Ship it. Check the logs first. Push the branch when tests pass. "
                   "Open the PR on my behalf. Done. What's next? Merge it after review.")


def load_cli():
    loader = importlib.machinery.SourceFileLoader("prose_check", str(CLI))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolves string annotations through sys.modules (Python 3.12).
    sys.modules[loader.name] = module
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
        self.cli.VOICE = self.root / "voice.json"
        self.cli.VALE_CONFIG = self.root / "vale.ini"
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

    def test_vale_findings_merge_as_advisory(self):
        self.install("vale", STUB_VALE)
        self.write("vale.ini", "StylesPath = styles\n")
        path = self.write("vale.md", "# Notes\n\nWhat I found was a gap.\n")
        code, report = self.run_cli(str(path), "--no-lint")
        self.assertEqual(code, 0)
        self.assertEqual({(f["line"], f["rule"], f["sev"]) for f in report["findings"]},
                         {(2, "vale/ai-tells.PseudoCleft", "medium")})
        _, allowed = self.run_cli(str(path), "--no-lint", "--allow", "PseudoCleft")
        self.assertEqual(allowed["findings"], [])

    def test_vale_failure_is_an_error_and_absence_is_a_note(self):
        self.install("vale", STUB_VALE)
        self.write("vale.ini", "StylesPath = styles\n")
        broken = self.write("broken.md", "Text.\n")
        code, report = self.run_cli(str(broken), "--no-lint")
        self.assertEqual(code, 1)
        self.assertTrue(any("vale exited 2" in error for error in report["errors"]))
        (self.bin / "vale").unlink()
        code, report = self.run_cli(str(broken), "--no-lint")
        self.assertEqual(code, 0)
        self.assertIn("vale not found; ai-tells rules skipped", report["notes"])

    def calibrate(self, documents, *extra):
        corpus = self.root / "corpus.jsonl"
        corpus.write_text("".join(json.dumps({"text": text}) + "\n" for text in documents), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            code = self.cli.main(["--calibrate", str(corpus), *extra])
        return code

    def test_each_register_gets_its_own_baseline(self):
        self.assertEqual(self.calibrate([SHORT_SENTENCES] * 60, "-p", "chat"), 0)
        chat = self.root / "voice-chat.json"
        self.assertTrue(chat.is_file())
        self.assertFalse(self.cli.VOICE.exists())
        long_sentence = ("We have taken the opportunity to review the configuration of every account in the "
                         "organization and we believe the change will improve the posture considerably. ")
        path = self.write("register.md", long_sentence)
        _, as_chat = self.run_cli(str(path), "--profile", "chat")
        _, as_draft = self.run_cli(str(path), "--no-lint", "--profile", "draft")
        self.assertIn("voice-long-sentence", {f["rule"] for f in as_chat["findings"]})
        self.assertFalse(any(f["source"] == "voice" for f in as_draft["findings"]))
        self.calibrate([SHORT_SENTENCES] * 60)
        _, fallback = self.run_cli(str(path), "--no-lint", "--profile", "draft")
        self.assertIn("voice-long-sentence", {f["rule"] for f in fallback["findings"]})

    def test_a_stale_baseline_is_a_reminder_note(self):
        self.calibrate([SHORT_SENTENCES] * 60, "-p", "chat")
        path = self.write("stale.md", SHORT_SENTENCES)
        _, fresh = self.run_cli(str(path), "--profile", "chat")
        self.assertFalse(any("days old" in note for note in fresh["notes"]))
        baseline_file = self.root / "voice-chat.json"
        baseline = json.loads(baseline_file.read_text(encoding="utf-8"))
        baseline["created"] = "2020-01-01"
        baseline_file.write_text(json.dumps(baseline), encoding="utf-8")
        code, stale = self.run_cli(str(path), "--profile", "chat")
        self.assertEqual(code, 0)
        self.assertTrue(any("voice-chat.json is" in note and "days old" in note for note in stale["notes"]))

    def test_calibrate_writes_a_baseline_without_copying_text(self):
        self.assertEqual(self.calibrate([SHORT_SENTENCES] * 60), 0)
        baseline = json.loads(self.cli.VOICE.read_text())
        self.assertEqual(baseline["documents"], 60)
        self.assertLessEqual(baseline["features"]["sentence_median"]["median"], 5)
        self.assertNotIn("paragraph_sentences", baseline["features"])
        self.assertNotIn("Check the logs", self.cli.VOICE.read_text())

    def test_calibrate_refuses_a_thin_corpus(self):
        self.assertEqual(self.calibrate(["Too short to judge."]), 1)
        self.assertFalse(self.cli.VOICE.exists())

    def test_voice_drift_is_advisory_and_draft_only_by_default(self):
        self.calibrate([SHORT_SENTENCES] * 60)
        long_sentence = ("We have taken the opportunity to review the configuration of every account in the "
                         "organization and we believe that the change will improve the posture considerably. ")
        path = self.write("drift.md", long_sentence * 4)
        code, draft = self.run_cli(str(path), "--no-lint", "--profile", "draft")
        rules = {f["rule"] for f in draft["findings"]}
        self.assertEqual(code, 0)
        self.assertIn("voice-long-sentence", rules)
        self.assertIn("voice-sentence-median", rules)
        self.assertTrue(all(f["sev"] == "medium" for f in draft["findings"] if f["source"] == "voice"))
        _, doc = self.run_cli(str(path), "--no-lint")
        self.assertFalse(any(f["source"] == "voice" for f in doc["findings"]))
        _, forced = self.run_cli(str(path), "--no-lint", "--voice")
        self.assertTrue(any(f["source"] == "voice" for f in forced["findings"]))

    def test_short_drafts_get_sentence_caps_only(self):
        self.calibrate([SHORT_SENTENCES] * 60)
        path = self.write("short.md", "Thanks for the quick review, the change looks good to me and I will merge "
                                      "it after the deployment checks finish later this afternoon.\n")
        _, report = self.run_cli(str(path), "--no-lint", "--profile", "draft")
        self.assertEqual({f["rule"] for f in report["findings"] if f["source"] == "voice"},
                         {"voice-long-sentence"})


if __name__ == "__main__":
    unittest.main()
