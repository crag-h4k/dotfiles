<!-- docs/agent-skills.md -->
# Cross-harness agent skills

## Table of Contents

- [Selection and layout](#selection-and-layout)
- [Harness support](#harness-support)
- [Invocation](#invocation)
  - [Dotfiles maintenance](#dotfiles-maintenance)
  - [Compatibility updates](#compatibility-updates)
  - [Handoff](#handoff)
  - [Git publishing and review](#git-publishing-and-review)
  - [Unslop](#unslop)
  - [Shrooms](#shrooms)
  - [Prose check](#prose-check)
- [Provenance and pins](#provenance-and-pins)
  - [License boundaries](#license-boundaries)
  - [Update audit](#update-audit)
- [Threat boundaries](#threat-boundaries)
- [Validation](#validation)

## Selection and layout

Shared skills install automatically when any existing `ai` sub-feature
is selected. There is no separate skill picker or `writing_quality` flag. A host with
every `ai` sub-feature disabled gets none of these assets.

The only canonical copies live under `~/.local/share/agent-skills/`:

```text
~/.local/share/agent-skills/
├── PROVENANCE.md
├── chezmoi-dotfiles/
├── dotfiles-compat/
├── handoff/
├── git-publish/
├── pr-watch/
├── git-worktree/
├── shrooms/
├── unslop-code/
├── unslop-text/
└── unslop-ui/
```

Chezmoi creates one relative symlink per managed skill under `~/.agents/skills/`.
`~/.claude/skills` is one compatibility symlink to that root, so Claude Code,
Codex, and OpenCode V2 read the same physical skill entries. On a host with an
existing real Claude skills directory, apply previews the move and stops until
you explicitly approve it:

```sh
DOTFILES_MIGRATE_CLAUDE_SKILLS=true chezmoi apply
```

The migration moves unique local and synced skills into `~/.agents/skills`,
collapses byte-identical duplicates, and refuses conflicting same-name entries.
It does not replace or delete an independently added Agent Skills entry.
An interrupted migration leaves an owner-only journal at
`~/.local/state/dotfiles/claude-skills-migration.json`; later applies stop until
that state is reviewed instead of guessing how to continue.

A missing legacy directory has nothing to migrate, so apply continues. So does a
`~/.claude/skills` this account cannot list (no read or search permission): the
hook and helper say they are skipping the migration and exit cleanly. Chezmoi still
has to write the managed link, so a non-empty directory it cannot open stays yours
to fix. It fails loudly and removes nothing.

A `~/.claude` you own but cannot search is a different case, because it hides a real
skills directory from every check, and chezmoi would repair the mode and replace
that directory with the link without a backup. While the managed skills link is
selected, the hook runs `chmod u+rwx` on it, prints one line saying so, and then
treats the skills as above: the review gate comes first. It changes only the owner
bits, and never touches a symlink, a directory that is already searchable, or one
owned by another account. If the `chmod` fails, the hook warns and continues, and
chezmoi's own repair of the mode can still replace the directory. Fix the mode by
hand before applying in that case.

Conflicts, unsafe ownership, and unexpected link targets on a readable directory
keep stopping the apply.

Selecting `ai > openviking` adds two unmodified upstream instruction skills,
`openviking-memory` and `openviking-skills`, plus a local `ov-experience-memory`
adapter, an approval-first `openviking-cleanup` skill, and a plan-first
`openviking-import` skill that runs as an OpenCode 2 DAG. The adapter's pinned
upstream text stays outside skill discovery. These entries follow the same
canonical-store and Agent Skills link pattern, but their downloads and links are
gated on OpenViking only. Native discovery avoids the plugin's unsupported
skill-directory API. See [OpenViking local memory](openviking.md) for the
separate hook and authenticated MCP connections.

The Caveman skill directories are `700` on apply. Their source directories use
chezmoi's `private_` attribute and ignored `.keep` files, so the pinned upstream
skill files stay external without making the parent directories group-writable.

## Harness support

| Harness | Discovery root | Notes |
| --- | --- | --- |
| Claude Code | `~/.claude/skills` -> `~/.agents/skills` | Native skill discovery through the managed compatibility link |
| CodeCompanion | `~/.claude/skills` -> `~/.agents/skills` | Uses the Claude-compatible compatibility link |
| Codex | `~/.agents/skills` | Native skill discovery |
| OpenCode V2 | `~/.agents/skills` | Native compatibility root; it also discovers the Claude link, then selects the later Agent Skills definition for a matching ID |
| GitHub Copilot | `~/.agents/skills` | Native personal skill discovery |

OpenCode commands live at `~/.config/opencode/commands/dotfiles.md`,
`~/.config/opencode/commands/handoff.md`,
`~/.config/opencode/commands/unslop.md`,
`~/.config/opencode/commands/publish.md`,
`~/.config/opencode/commands/pr-watch.md`, and
`~/.config/opencode/commands/worktree.md`. They are prompt-only Markdown with no
shell interpolation.

Other harnesses are unsupported. A future integration should warn and continue
rather than fail chezmoi apply or create a parallel skill copy.

## Invocation

### Dotfiles maintenance

`chezmoi-dotfiles` is available for normal model selection and supports this
workstation repository, primarily through OpenCode2. It loads scoped guidance
and the references needed for the current task. Use OpenCode's prompt-only router:

```text
/dotfiles
/dotfiles diagnose a repeated package update
/dotfiles refresh-guidance
```

No arguments reports orientation without edits. `refresh-guidance` explicitly
reviews available history and current behavior; routine maintenance does not scan
all chats. A task keeps its authorized scope and execution mode. The command and
skill grant no tool permissions and do not automatically deploy or publish.

The canonical `SKILL.md` and references are first-party read-only assets. Read
the source skill directly when working on a checkout before its normal apply.
See [Agent guidance](agent-guidance.md) for the scoped contracts and evidence.

### Compatibility updates

`dotfiles-compat` is a child of `chezmoi-dotfiles` for upstream releases. It is
available for normal model selection and installs with the same AI gate. Use the
same router with a `compat` argument:

```text
/dotfiles compat opencode 2.5.0
/dotfiles compat
```

With a release named it audits that release against the repository and the live
install. With none it audits what is installed. The skill carries the order of
work and the rules; its `references/opencode.md` holds the OpenCode V2 checklist
(baseline, changelog and schema lookups, GitHub compare queries, type-check,
runtime and TUI smoke tests, dependency audit) and `references/upstreams.md`
covers the other pins (OpenViking, Caveman, prek, Actions, chezmoi, terminal
tools).

An audit reports first and labels each surface VERIFIED or UNVERIFIED. It changes
nothing without its own approval, and keeps machine-local fixes apart from
repository fixes. Installing a type-check or validator tool, restarting the shared
service, and editing live config each need an explicit go-ahead. The command and
skill grant no tool permissions.

### Handoff

`handoff` is available for normal model selection. In OpenCode, use:

```text
/handoff
/handoff resume <project>
/handoff integrate <project>
/handoff list
/handoff close <project>
```

Save writes a new file only on an explicit save. Resume reads the newest open
file, re-checks live state, reports drift, and stops. It does not start work.
Integrate does the same verification, incorporates the validated context into
the current session, and leaves the handoff open. It does not execute Next steps
unless the current request authorizes them. In Plan mode the skill and read-only
snapshot script remain available; only files under the configured handoff root
can be edited for save or close, not project files.
With `ai > opencode` selected, the managed Plan permissions allow edits to
`<Project>/<slug>-handoff-<YYYY-MM-DD>.md` under three roots:
`~/.local/share/agent-handoffs/`, `/opt/ai/handoffs/`, and `<agentsDir>/plans/`,
where `<agentsDir>` is `data.agentsDir` (default `$HOME/agents`), the agent
workspace, rendered as a literal absolute path. Sensitive file suffixes and other
filenames are denied inside those roots. Plan may read the workspace's
`scripts/`, `tools/`, and `scratch/` folders but not edit them. Review any later private Plan rules before relying on that
boundary. The rules also allow external access to the installed handoff snapshot
script. For a different root, configure a narrow private rule. The permission
rule does not choose or create a root. A higher-priority harness policy can still
block edits.

The handoff root comes from the user, then from harness instructions, then from
`$DOTFILES_AGENTS_DIR/plans` when that variable is set (`data.agentsDir`; see
[Worktree and agent directories](operation.md#worktree-and-agent-directories)).
Otherwise the skill asks; it does not invent one. The managed Plan rules cover
`$DOTFILES_AGENTS_DIR/plans`, so Plan mode can save handoffs there with no private
rule. If you change `data.agentsDir`, the next apply rewrites the managed block for
the new location.

The snapshot script prints git state only. It does not
print the environment or file contents. Chezmoi installs it read-only and
executable so the skill can invoke it directly. A draft that contains a private-key
block, a cloud access key, a service token, or a password assignment is not
written.

### Git publishing and review

Three read-only instruction packages adapt MIT-licensed EveryInc workflows:

| Skill | OpenCode command | Behavior |
| --- | --- | --- |
| `git-publish` | `/publish <change>` | Explicit staging, commit-message choices, approved push and template-based PR creation/update. |
| `pr-watch` | `/pr-watch <PR>` | Bounded CI watching and review-feedback checkpoints; no automatic fixes or external writes. |
| `git-worktree` | `/worktree <task or ref>` | Approved isolation using the repository's worktree layout; no silent switching or cleanup. |

They work through native skill discovery in standalone OpenCode V2 and the
other supported harnesses; OpenChamber is not required. They install with any
selected AI sub-feature, not with the unconditional Lazygit package. Their
normal skill discovery remains enabled, but invocation never grants write
permission. In OpenCode, decisions and Git approvals use `question`; other
harnesses use their available blocking question tool. Only a non-OpenCode
harness lacking such a tool may fall back to chat. OpenCode stops writes until
`question` works; errors and dismissed questions are not approval.

Publishing preserves unrelated index entries and stops on mixed user/task edits.
Before a commit it presents at least two Conventional Commit messages and asks
for a choice and explicit authorization. Push/PR changes use the verified head
and base repositories, including fork differences. Review uses an existing
review skill rather than installing EveryInc's multi-agent review framework.

PR monitoring defaults to a ten-minute bounded CI wait; `checkpoint` takes one
snapshot. Reviews and inline unresolved threads are inspected before and after
the wait, not streamed continuously. Changing the head invalidates earlier green
checks. No checks, failed API reads, incomplete thread pagination, or unknown
review requirements cannot establish merge readiness. Failures and feedback
go through question-tool decisions; fixes, Git writes, replies, resolutions,
CI reruns, and merge require their own scoped authorization. Monitoring ends
when checks finish, the budget expires, or it reaches a blocker; it does not
leave a daemon running. No autonomous EveryInc babysitter is installed.

Worktree setup detects an existing checkout before proposing another. A new
tree goes in the flat `<root>/<repo>-<slug>` layout, where `<root>` is
`$DOTFILES_WORKTREES_DIR` (default `$HOME/worktrees`, set by `data.worktreesDir`).
A repository's own documented convention or an existing checkout of the same
task wins over that default. The skill asks before fetch/create/switch
operations, and moves the primary session to a newly created tree only with
available host support. Independent feature work does not reuse another task's
worktree. Branches and trees remain after merge unless cleanup is separately
authorized.

The maintenance, worktree, and publishing skills probe `--is-bare-repository`
and `--is-inside-work-tree` before checkout-only checks. `~/dotfiles` can point
to a bare chezmoi repository even when source files sit beside `.git`.
Worktree creation uses the discovered Git directory; status, staging, and
publishing use the verified task checkout. Existing source edits stay in place.
The skills do not change `core.bare` or `core.worktree` to suppress
`fatal: this operation must be run in a work tree`.

The source revision, selected-file hashes, and adaptation boundaries are in
`~/.local/share/agent-skills/PROVENANCE.md`. Each package includes the original
MIT license. Updates are reviewed source changes, not floating downloads.

### Unslop

The three unslop skills remain available for normal model selection. Invoke one
directly by its native skill name, or use OpenCode's router:

```text
/unslop audit src/example.py
/unslop rewrite this paragraph: <text>
/unslop audit the UI in src/components
```

The router selects `unslop-code`, `unslop-text`, or `unslop-ui` from the target.
It defaults to an audit. It rewrites content or edits a file only when the
request explicitly asks for that action. A prose request ends with a
`prose-check` run.

### Shrooms

Shrooms is a read-only creative exercise for a stalled session. Ask the agent
to use `shrooms`, or use `/shrooms light` in Claude Code. The dose refers to how
many lines of `MIXTURE.md` the agent reads. The optional second argument selects
an almanac entry, for example `/shrooms light dmt`.

### Prose check

`~/.local/bin/prose-check` installs with the shared skills. It reports and never
rewrites: unslop-text and the agent do the rewriting, and prose-check is the final
gate.

```sh
prose-check docs/example.md
prose-check -p draft ~/agents/drafts/reply-2026-12-15.md
pbpaste | prose-check -p chat -
```

One run combines up to five sources:

- `markdownlint-cli2`, for `.md` files. It uses the repository's config when the
  Git root has one, otherwise `~/.markdownlint.yaml`, or `--lint-config`. A config
  that turns on `fix` cannot change the file: prose-check restores it and reports
  `lint-fix-reverted`. Without the linter it notes the skip and continues.
- The pinned `unslop-text` scanner, run unchanged. Its findings appear as
  `unslop/<rule>`. It owns em dashes; when it is missing, prose-check falls back
  to its own dash rules.
- [Vale](https://github.com/vale-cli/vale) with an allowlist of the pinned
  [ai-tells](https://github.com/tbhb/vale-ai-tells) rules, when `vale` is on
  `PATH`. Findings appear as `vale/ai-tells.<Rule>` at medium severity, so they
  advise and never fail a run.
- House rules the scanner leaves out: unspaced en dashes, `--` asides, AI
  attribution footers, `Decided:` callouts, pipes in drafts and chat, and
  hard-wrapped draft paragraphs. Rules adapted from Humanizer catch stacked
  qualifiers, vague associations, trailing `-ing` clauses, unnamed authorities,
  "serves as" for "is", curly quotes, a heading echoed by a one-line paragraph,
  repeated sentence openers, and docs that describe the old version.
- Drift from your own voice, when you have built a baseline (see below).

Profiles change the rules. `doc` is the default. `draft` is a message to send: it
also checks pipes, hard wraps, and voice drift, scans `text` and `markdown` fences
(where drafts keep the paste-ready body), and skips markdownlint's line-length and
bare-URL rules. `chat` checks pipes and voice drift and skips the linter.

It prints `file:line: severity rule: message [match]`, or JSON with `--json`.
`--severity` sets the floor (default `medium`); `--allow RULE` drops a rule for
one run (`PseudoCleft` matches `vale/ai-tells.PseudoCleft`). `--no-lint`,
`--no-unslop`, `--no-vale`, and `--no-voice` skip one source. A line containing
`prose-check-ignore` or `unslop-ignore` is skipped. The exit status is 1 when a
high finding or an error remains, otherwise 0.

#### Vale and ai-tells

Apply installs the ai-tells v1.37.0 rules from their release archive at a fixed
checksum, with the package's MIT license beside them, under
`~/.local/share/dotfiles/prose-check/`. The managed `vale.ini` there enables 58
of the 137 rules by name, so a future package update cannot switch a rule on
unreviewed. Run against 164 local drafts, plans, and docs, the full set reported
1,528 hits in 140 files; the allowlist reports 147 in 69. The file's header lists
each rule left out and why: the unslop scanner or a house rule already reports
it, it fights the maintainer's voice (fragments, short sentences, plain negation,
semicolons), or it reads literal technical wording such as "the role owns the
bucket" as a metaphor.

The package plan installs Vale for any AI sub-feature with an install flag:
Homebrew on macOS, the upstream release on Debian (Trixie does not package it),
checked against the release checksums before it replaces `~/.local/bin/vale`. The
hook-only Claude and Codex choices have no install flag, so a host with only
those gets prose-check without Vale, and prose-check notes the skip.
`$PROSE_CHECK_VALE_CONFIG` points prose-check at a different Vale config.

#### Voice baseline

A baseline records how you write, so prose-check can say when a draft doesn't
sound like you. Build it from text you typed yourself; text a model drafted
teaches it the model's habits instead.

```sh
prose-check --calibrate ~/writing/
prose-check --calibrate messages.jsonl
```

Inputs are `.md` and `.txt` files (one document each) or JSONL with a `text`
field (one document per line). It needs at least 1,000 words. The baseline goes to
`~/.config/prose-check/voice.json`, or to `voice-<profile>.json` beside it when you
pass `-p`, so chat and email habits stay apart:

```sh
prose-check --calibrate -p chat ~/.config/prose-check/corpus/slack.jsonl
prose-check --calibrate -p draft ~/.config/prose-check/corpus/email.jsonl
```

A check uses `voice-<profile>.json` when it exists, then `voice.json`, and
`--voice-file` overrides both. `$PROSE_CHECK_VOICE` moves `voice.json`; the
per-profile files are read from the same directory. Each baseline keeps numbers,
not your text: for each measure, the median and the median absolute deviation
across windows of about 200 words. A baseline more than 30 days old adds a note
to every voice check asking you to recalibrate; the note never changes the exit
code.

The measures cover length, pacing, and tone: median and 90th-percentile sentence
length, the share of fragments (4 words or fewer) and of sentences over 25 words,
first-sentence length, sentences per paragraph, and contractions, hedges,
intensifiers, and exclamation marks per 100 words. A corpus of mostly
one-paragraph texts leaves paragraph length out.

`draft` and `chat` runs check voice automatically; `--voice` adds it to any
profile. Every sentence longer than 95% of yours is reported. Texts of 75 words or
more also get each measure compared with your usual range, for example
`median sentence length: 17 words here, yours 8.5 words (usual 2.9 to 14.1)`. Short
texts are too noisy for that comparison. Voice findings are medium severity: they
describe a difference and never fail a run.

#### Personal rules

Personal phrase rules live outside the repository in
`~/.config/prose-check/config.toml` (or `$PROSE_CHECK_CONFIG`):

```toml
[[phrase]]
pattern = '\bcircling back\b'
message = "Say what you need"
severity = "high"
```

Each entry is a case-insensitive Python regular expression. `severity` defaults to
`medium`; `profiles` limits the entry to a list of profiles. An `[[allow]]` entry
drops a rule everywhere, or only where its `match` pattern matches the reported
text, for a domain word that a generic rule misreads:

```toml
[[allow]]
rule = "unslop/ai-diction"
match = '^harness'
```

Humanizer is retired. Its rewrite procedure overlapped unslop-text, and its
detectable patterns now run in prose-check. Apply removes the old store copy, the
`/humanize` command, and the `~/.agents/skills/humanizer` link.

## Provenance and pins

`handoff`, `chezmoi-dotfiles`, and `dotfiles-compat` are authored in this
repository and have no external pin. Maintenance references carry sanitized
decisions and workflows; private session data and local harness settings remain
outside the public source.

| Skills | Audited upstream | Archive SHA-256 |
| --- | --- | --- |
| `unslop-code`, `unslop-text`, `unslop-ui` | [`JCarterJohnson/vibecoded-design-tells` at `f7c4aefc2c797a66e55b49354a93917ab60d33ac`](https://github.com/JCarterJohnson/vibecoded-design-tells/tree/f7c4aefc2c797a66e55b49354a93917ab60d33ac) | `22e20121c59cb4f3a72d0bcc1bf7df7a71ff09a0d32eb7d0f6fb5d181d7b8d9a` |

The archive contained 179 members. The audit found no absolute paths, parent
traversal, links, or device entries. Each selected raw file matched its archive
member byte-for-byte.

Chezmoi fetches individual files from immutable commit URLs instead of fetching
the full archives. Every external has a fixed SHA-256 in
`home/.chezmoiexternal.toml`, has no refresh period or fallback URL, and lands
read-only. This avoids copying the research corpora or marketplace metadata into
the local cache.

### License boundaries

Shrooms installs the MIT license, skill instructions, mixture, and almanac.
The almanac's data and figures are CC BY-SA 4.0, with attribution in its
`README.md`. The per-file checksums live in
`home/.chezmoitemplates/shrooms-checksums`.

The unslop repository uses the MIT License and states that the grant covers code
and not harvested Reddit text. This integration installs the published skill
instructions, references, scanners, and license files only. It does not copy the
raw corpora, analysis datasets, charts, or collected comments. Each unslop skill
carries the applicable upstream license file in its own canonical directory.

prose-check's nine Humanizer-derived rules adapt patterns 7, 9, 14, 15, 17, 18,
21, 24, and 25 of
[`blader/humanizer` v3.0.0 at `9862685f575c65a8247f90369951df1b3416e3d6`](https://github.com/blader/humanizer/tree/9862685f575c65a8247f90369951df1b3416e3d6),
MIT licensed. The script header carries the copyright line and a link to that
license; no Humanizer file is installed.

The ai-tells rules (MIT, Tony Burns) come from the
[v1.37.0 release archive](https://github.com/tbhb/vale-ai-tells/releases/tag/v1.37.0)
at SHA-256 `f8d1e981abbfbac1aa092d1623a1ac9bc935f0b15e8071e7a072915abddf0570`.
The archive has no license file, so its `LICENSE` is fetched separately from
commit `dd60c5dc0d5432f71b0113fe2003fb06d069a71f`, the commit that tag points to.

### Update audit

1. Resolve the proposed public tag to a full commit.
2. Download the commit archive into an isolated temporary directory.
3. Reject absolute paths, parent traversal, links, and device entries.
4. Review the intended skill files and the license boundary.
5. Compare each immutable raw file with the matching archive member.
6. Recalculate the archive and per-file SHA-256 values.
7. Update the exact URLs, checksums, and provenance records together.
8. Run the offline focused tests and complete prek suite.

Do not replace a commit with a branch, moving tag, release-latest URL, package
registry tag, marketplace cache, or installer.

## Threat boundaries

- Skill behavior is instruction-only. No server, CLI plugin, prompt hook,
  telemetry, model side call, or network client is installed.
- `prose-check` is the one executable. It reads the named files, runs the pinned
  unslop scanner with `python3`, and runs `markdownlint-cli2` and `vale` when
  installed. It makes no network calls. It writes only to a private temporary
  directory and, with `--calibrate`, to the voice baseline, which holds numbers
  and file paths, not text. It restores any file a markdownlint `fix` setting
  changed.
- The upstream scanners are non-executable files. A host agent must choose to
  run them through its normal permission flow.
- No skill pre-approves shell or network tools.
- OpenCode commands contain no shell blocks. Their arguments are treated as
  untrusted data.
- Unslop's OpenCode router defaults to a read-only audit.
- Handoff resume is read-only until the user says to continue. Save refuses
  secret-shaped values instead of writing them.
- Upstream asset downloads happen through chezmoi during external
  materialization. It accepts bytes only from the exact public unslop commit
  path and the pinned ai-tells release and commit, and verifies every file before
  writing it. First-party maintenance uses
  the host agent's normal tool permissions for the requested task.

## Validation

Focused validation is offline and does not fetch or install anything:

```zsh
python3 scripts/validate-agent-skills.py
python3 -m unittest tests/test_agent_skills.py
python3 -m unittest tests/test_prose_check.py
scripts/validate-templates.sh
```

The validator checks pins, checksums, every current AI sub-feature gate, per-skill
symlink targets, duplicate discovery roots, retired Humanizer assets, forbidden
shell blocks, allowed URL hosts, and public-boundary patterns. prose-check's
tests use stub scanners and linters in a disposable directory. Tests also render
the maintenance assets into a disposable home, preserve unrelated skills, and
exclude repository guidance from managed targets and archives. The complete
repository gate remains:

```zsh
prek run --all-files
```
