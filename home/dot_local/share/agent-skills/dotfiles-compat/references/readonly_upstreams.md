# Other pinned upstreams

OpenCode V2 has its own checklist in `references/opencode.md`. This page covers
everything else the repository pins or depends on. Each row names where the pin
lives, so open that file rather than trusting this list: pins move and this page
can lag.

Resolve the checkout through `chezmoi-dotfiles`. Reading registries and release
pages is free. Changing a pin, installing, or fetching an external into the real
home needs approval and goes through the package approval flow, not an ad hoc
command.

## Table of upstreams

| Upstream | Where it is pinned | What to look up | What to run |
| --- | --- | --- | --- |
| OpenViking server | `OPENVIKING_VERSION` default in `scripts/install-openviking.sh`, echoed in `scripts/package-plan.sh` and `scripts/common.sh` | release notes and PyPI metadata for the new version; the 0.5 behavior list in `docs/openviking.md` | `tests/test_openviking.py` and `tests/test_parallel_ai_runtimes.py` through their hooks; then the upgrade runbook |
| OpenViking OpenCode plugin | exact version in `modify_opencode.jsonc.tmpl` | `npm view @openviking/opencode-plugin version time peerDependencies`; for a changed release, `npm pack` it into scratch, unpack, and diff against the cached one under `~/.cache/opencode/npm` | `opencode2 plugin check`; load lines in the log; `openvikingctl check-opencode` |
| OpenViking skill files | three raw URLs at one upstream commit plus SHA-256s in `home/.chezmoiexternal.toml` and `EXPECTED_EXTERNALS` in `scripts/validate-agent-skills.py` | the upstream commit that matches the published plugin's skill bytes | the skill update audit in `docs/agent-skills.md`, then `python3 scripts/validate-agent-skills.py` |
| Caveman CLI | `@caveman-ai/cli` pinned in `scripts/install-caveman.sh` and `scripts/package-plan.sh` | npm metadata; the signed runtime bundle the CLI version pins | `docs/caveman.md` verification steps; `prek run` for the package-plan hooks |
| Caveman skills | raw URLs at one commit plus checksums in `home/.chezmoiexternal.toml` | upstream commit, license file unchanged | the same skill update audit |
| unslop skills | raw URLs at exact commits plus checksums in `home/.chezmoiexternal.toml` | upstream tag resolved to a full commit; archive member types | the skill update audit; license boundary notes in `PROVENANCE.md` |
| ai-tells Vale rules | release archive URL and SHA-256, plus the license at the tag's commit, in `home/.chezmoiexternal.toml` and `PROSE_CHECK_EXTERNALS` in `scripts/validate-agent-skills.py` | the release notes for new or renamed rules; the tag's commit | run Vale with the new rules over local drafts and docs, review new rules for the `vale.ini` allowlist, then `tests/test_prose_check.py` |
| Vale | not pinned; Homebrew on macOS, the latest upstream release on Debian through `install_vale_debian` | `vale --version`; release notes for config or JSON output changes | `prose-check --json` on a sample file, then the package plan tests |
| prek | `PREK_VERSION` in `.github/workflows/prek.yaml` and the install line in `CONTRIBUTING.md` | `uv tool` or PyPI release notes for hook-config changes | keep both pins equal; `prek run --all-files` |
| prek hook environments | `rev` and `additional_dependencies` in `.pre-commit-config.yaml` (for example the Bats runner) | each tool's release notes | the hook itself, then the full gate |
| GitHub Actions | SHA-pinned `uses:` lines in `.github/workflows/*.yaml` with the tag in a trailing comment | see "Verify an Actions pin" below | `actionlint` hook, then a PR so the workflows run |
| chezmoi | not pinned; CI installs the latest through its installer | `chezmoi --version`; release notes for template, `modify_`, and external behavior changes | `scripts/validate-templates.sh`; the merge test suites; render tests |
| Ghostty, tmux, iTerm2 | not pinned; versions are whatever the host has | `ghostty --version`, `tmux -V`; the app's release notes for keybind or config-key changes | validate a rendered copy of the managed Ghostty config with `ghostty +validate-config`; the isolated-tmux and notifier tests |
| Neovim and its plugins | Lazy and Mason state is local; managed source declares what to provision | the plugin branch or API actually in use | an isolated home and data tree; never the real `~/.local/share/nvim` |

## Verify an Actions pin

A pin is a full commit SHA with its tag in a comment. Confirm the comment is true
and find newer releases:

```sh
gh api repos/<owner>/<repo>/releases/latest --jq '.tag_name'
gh api repos/<owner>/<repo>/git/ref/tags/<tag> --jq '.object.type + " " + .object.sha'
```

A `commit` type returns the SHA to compare with the pinned one. A `tag` type is an
annotated tag: dereference it with `git/tags/<sha>` and read `.object.sha`. Read
the release notes for runtime changes. Node runtime deprecations, a changed input
name, or a new permission requirement are the usual breakers. The CI log
annotation "Node.js NN is deprecated" names the actions to bump. Bump one action
per commit where practical, and run the workflow on a PR before merging, because a
local `act` run does not enforce permissions, org secrets, or the runner
allow-list.

## OpenViking upgrade

`docs/openviking.md` has the runbook: drain queued work, stop the service, back up
the whole store to private storage, apply the pin, restart, and verify `/ready`, a
fresh session commit followed by a search for its fact, and `openvikingctl
check-opencode`. Reading the notes against that page is the compatibility work;
the server version is a user decision and the store backup is not optional. Do not
run the sequence yourself unless the user asks for it in this task.

## Skill and external pins

Third-party skill bytes land only through the immutable URL and checksum path.
For a bump, follow the update audit in `docs/agent-skills.md`: resolve the tag to a
full commit, download the archive into scratch, reject absolute paths, parent
traversal, links, and device entries, compare each raw file with its archive
member, recalculate the SHA-256 values, and update the URLs, checksums,
`EXPECTED_EXTERNALS`, and `PROVENANCE.md` together. Never replace a commit with a
branch, a moving tag, or a registry tag.

## After any bump

Run the focused hook for the pin you changed, then the whole gate:

```sh
python3 scripts/validate-agent-skills.py
python3 scripts/prek-changed.py
```

CI runs `prek run --all-files` and the macOS and Trixie deployments. A transient
CI failure seen here: a GitHub API rate limit while a prek hook installs, a
cancelled macOS deployment, and a failed runtime-binary download in the Caveman
install. Re-run the failed jobs once before investigating, and say in the report
that you did.
