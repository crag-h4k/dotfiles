<!-- docs/components.md -->
# Components

## Table of Contents

- [Choosing components](#choosing-components)
  - [Palette and install confirmation](#palette-and-install-confirmation)
  - [Adding APT repositories](#adding-apt-repositories)
  - [Sub-feature submenus (git, ai, terminal)](#sub-feature-submenus-git-ai-terminal)
  - [Shared agent skills](#shared-agent-skills)
  - [OpenViking](#openviking)
  - [OpenCode Sidequest](#opencode-sidequest)
  - [OpenCode attention tabs](#opencode-attention-tabs)
  - [OpenCode V2 footer](#opencode-v2-footer)
  - [Terminal (Ghostty, iTerm2)](#terminal-ghostty-iterm2)
    - [Ghostty](#ghostty)
    - [iTerm2](#iterm2)
- [Changing components later](#changing-components-later)
  - [Updating packages](#updating-packages)
  - [Changing the palette](#changing-the-palette)
  - [Changing the Zsh prompt](#changing-the-zsh-prompt)

## Choosing components

With [`gum`](https://github.com/charmbracelet/gum) installed, `chezmoi init`
opens a checkbox picker. Space toggles a component, Enter confirms, and Escape
cancels.

On later runs, the picker preselects the current host configuration. The header
also lists what is enabled. Gum is part of both platform base sets, so it is
available after the first package-mode apply.

The persisted `[data.components.*]` values preserve the resolved host state.
Older `all` selections migrate to `default`. Retired `all+` selections migrate
to explicit selections for all six current components without replaying setup
actions. The removed `opencode2` sub-feature migrates to canonical
`ai.opencode` V2 while old nested Git, AI, and terminal selections remain intact.

Without Gum, the same choices appear as a numbered prompt:

```text
Components to install:
  1) Zsh                oh-my-zsh, plugins, custom functions, aliases
  2) tmux               tmux + plugins (tpm, resurrect, sensible, yank)
  3) Neovim             Neovim, lazy.nvim, language servers, linters
  4) Git                managed config and independent global ignore
  5) AI tools           OpenCode V2, OpenChamber, OpenViking, statusline, hooks, Copilot, CodeCompanion
  6) terminal emulators independent Ghostty and iTerm2 configuration

Setup actions:
  7) theme        choose the shared color theme (unchecked keeps it)
  8) package mode choose configs-only or package installation (unchecked keeps it)

  default  the default component set (1 2 3 4)

Enter numbers (e.g. "1 3"), type default, or press Enter for default (1 2 3 4)
```

Both interfaces persist their selection and resolve the same
`[data.components]` tables.

Lazygit is a base package on both macOS (Homebrew) and Debian (Trixie APT),
regardless of which components are selected in Gum or the typed menu. It has
no Oh My Zsh plugin requirement. Package mode still shows it in the approval
plan; configs-only mode does not install it. Its config follows the selected
palette even on machines without Zsh.

| Input | Selects |
| --- | --- |
| Numbers (e.g. `1 3`) | Any subset; spacing/order don't matter - `1 3`, `13`, and `3 1` are equivalent |
| Enter | The default, `1 2 3 4` (zsh + tmux + neovim + git; no AI tools) |
| `default` | The default set (`1 2 3 4`) |

Component rows and setup-action rows are separate. Actions reopen a picker for
that init and never become component booleans.

The component list in `home/.chezmoi.toml.tmpl` is the source of truth for both
interfaces. Set `DOTFILES_NO_TUI=1` to force the numbered prompt.

`theme` and `package mode` are init-time actions. They live outside
`[data.components]` and reopen the relevant picker when selected. The Git and AI
submenus have one each, typed number `10` on both pages: `worktrees` opens the
worktrees folder editor and `workspace` opens the agent workspace editor. They
follow the same rule: never a component, never saved, and the numbers of the
sub-features do not change.

### Sub-feature submenus (git, ai, terminal)

`git`, `ai`, and `terminal` open a second picker for sub-features. Their values
live in nested tables such as `[data.components.git]`; the parent is considered
on when any child is true.

Git is in the default component set. AI and terminal configuration are opt-in.

| Component | Sub-feature | Target | Submenu default | Notes |
| --- | --- | --- | --- | --- |
| `git` | `config` | `~/.gitconfig` | off | generic Git behavior plus an unmanaged `~/.gitconfig.override` include; creates an empty mode-600 override only when absent |
| `git` | `ignore_global` | `~/.gitignore_global` | on | independent of the managed Git config |
| `ai` | `opencode` | OpenCode V2 (`@opencode/cli`) + V2 config + attention plugin | on when AI is selected | isolated npm prefix, managed wrapper, native permissions, and npm-latest statusline plugin |
| `ai` | `openviking` | local memory runtime, user services, and starter profiles | off | actual configuration and memory remain unmanaged; optional official OpenCode plugin |
| `ai` | `statusline` | `~/.claude/settings.json` + `~/.codex/config.toml` (merge) | off | Claude renderer plus a matching selected-palette Codex theme; keeps those files managed when notify hooks are off |
| `ai` | `openchamber` | `openchamber-local`, the native OpenChamber web UI, and OpenChamber's shared-service setting | off | includes `opencode`; the browser, the desktop app and ordinary terminal share the machine's OC2 service |
| `ai` | `claude_hooks` | `~/.claude/settings.json` (merge) | off | merges the Claude notify hooks |
| `ai` | `codex_hooks` | `~/.codex/config.toml` (merge) | off | merges the Codex notify hook + `tui.notifications` |
| `ai` | `copilot` | GitHub Copilot CLI (`@github/copilot` npm, `prerelease` tag) | off | npm-only channel (no Homebrew/apt); binary into `~/.local`; needs Node 22+ |
| `ai` | `codecompanion` | CodeCompanion.nvim + `claude-agent-acp` bridge | off | selecting it also enables and installs the Neovim component |
| `terminal` | `ghostty` | Ghostty config + quick-terminal dropdown | on | macOS and Linux |
| `terminal` | `iterm2` | iTerm2 Dynamic Profiles | off | macOS only; hidden in the submenu on non-macOS (data key still emitted for column parity), also gated in `home/.chezmoiignore` |

Gum preselects the parent's current sub-features on a re-init. A new parent uses
its documented defaults. The typed submenu behaves the same way, with Enter
accepting the defaults. The AI page lists `opencode`, `openviking`, and
`statusline` first and `codecompanion` last, but each typed number is a saved
token rather than a position, so the numbers keep their old meaning and show out
of sequence:

```text
AI tools (enter numbers or keys):
  4) opencode - OpenCode V2 + managed wrapper (shared service) + tmux notifier
  8) openviking - local memory service + unmanaged starter configs
  3) statusline - Claude token/context statusline + matching Codex theme
  11) openchamber - localhost web UI for shared terminal sessions (includes opencode)
  1) claude_hooks - Claude settings.json notify hooks
  2) codex_hooks - Codex config.toml notify hook
  5) copilot - GitHub Copilot CLI (npm @github/copilot; pulls in the copilot binary)
  6) codecompanion - CodeCompanion.nvim assistant (also installs Neovim, Node + claude-agent-acp)
  10) workspace - change the agent workspace folder (unchecked keeps it)
  now: agent workspace $HOME/agents

Enter (e.g. "1 3"), or press Enter for default (opencode)
```

An old saved `aiSelection` such as `1 4 8` still selects the same three
features, and the retired `7` and `9` still migrate to `opencode`. The typed Git
menu works the same way: `1) config`, `3) ignore_global`, and `10) worktrees`
(the retired `2` migrates to `config`).

Sub-feature descriptions use `/` instead of commas in the Gum option string.
Gum treats commas as selection separators, which otherwise breaks preselection.
The submenu only appears when its parent is selected.

Nothing AI-related installs unless the AI component is selected.

Selecting OpenCode includes the Caveman runtime. Its MCP entry starts disabled
and preserves local enablement on later applies. Individual MCPs do not add
picker rows. Older `ssh_mcp` selections still migrate to OpenCode, but SSH MCP
itself is retired; see [Retired: SSH MCP](operation.md#retired-ssh-mcp). Caveman
also requires explicit private proxy setup; see [Caveman](caveman.md).

### Shared agent skills

Selecting any `ai` sub-feature also installs `chezmoi-dotfiles`,
`dotfiles-compat`, `handoff`, `unslop-code`, `unslop-text`, `unslop-ui`, and the
report-only `prose-check` CLI.
There is no separate submenu choice. A single canonical store under
`~/.local/share/agent-skills` feeds per-skill links in `~/.agents/skills`.
`~/.claude/skills` is a compatibility symlink to that root. A legacy real
Claude skills directory is migrated only with explicit approval during apply.

The same selection creates the agent workspace, `data.agentsDir` (default
`$HOME/agents`), with its `plans/`, `specs/`, `drafts/`, `scripts/`, `tools/`,
`scratch/`, and `tmp/` folders. `handoff` and other skills keep plans, specs,
drafts, and handoffs there, and agents keep reusable scripts, installed tools,
and throwaway work there. Worktrees have a sibling setting, `data.worktreesDir`
(default `$HOME/worktrees`), that is created on every host regardless of
selection. Both are exported from `~/.zshenv`.

To change the agent workspace, check the `workspace` entry at the bottom of the
AI page; for the worktrees folder, check `worktrees` at the bottom of the Git
page. Each page shows its current folder in the header, and each entry starts
unchecked. Checked, it opens one editor page with that path, pre-filled with the
saved value, the env seed, or the default. Unchecked, nothing is asked. The
entries are init-time actions, not sub-features: they are never saved, and they
are not offered with `DOTFILES_NO_TUI`, without a terminal, or on a `cup`
re-init. See
[Worktree and agent directories](operation.md#worktree-and-agent-directories).

Claude Code and CodeCompanion use the Claude compatibility root. Codex,
OpenCode V2, and GitHub Copilot use the Agent Skills root. OpenCode may discover
both roots, but both paths resolve to the same entries and one effective ID per
skill.

`prose-check` reports prose problems and never edits: markdownlint, the unslop
scanner, Vale with the ai-tells rules, house rules, and drift from your own
voice in one run. The AI sub-features with an install flag also plan Vale:
Homebrew on macOS, the checksum-verified upstream release on Debian. Humanizer is
retired, and apply removes its old files. OpenCode also receives prompt-only
`/dotfiles`, `/handoff`, and `/unslop` commands. See
[Cross-harness agent skills](agent-skills.md) for pins, licenses, invocation,
update audit, and threat boundaries, and [Agent guidance](agent-guidance.md)
for the maintenance workflow.

CodeCompanion can send buffer contents to an LLM, so
`~/.config/nvim/.codecompanion-enabled` gates it at startup. Add or remove that
file to toggle the plugin on one host without re-running init.

The npm-installed `claude-agent-acp` bridge lives in `~/.local/bin` and reuses
the existing Claude login. Selecting CodeCompanion automatically enables
Neovim before the package plan and confirmation are shown.

The npm-based AI CLIs (`opencode2` and `copilot`) and the
`claude-agent-acp` bridge all need a Node runtime, so selecting any of them plans
Node and npm automatically. On Debian, any such selection enables the
NodeSource Node.js 24 repository. If repository setup, package installation, or
Node 24-or-newer verification fails, only npm-dependent steps are skipped. Python,
LuaRocks, Git externals, and editor updates continue.

Prek is the managed hook runner. macOS installs the Homebrew formula and removes
the legacy `pre-commit` formula during the same approved package run without
autoremove or cache deletion. Debian installs Astral uv with its official
standalone installer, then uses it to install the CI-pinned `prek==0.5.4` tool
under `~/.local/bin`.

The OpenCode wrapper, Copilot CLI, and ACP bridge live in `~/.local/bin`. They are
reachable by name only through the `zsh` component, which puts that directory on
`PATH` (via `~/.zshenv`) and defines the `opencode`, `oc2` and `oc2sa` aliases. With
`zsh` deselected they are not on `PATH` by name and have no aliases. The same
holds for `git wt`: the `git` component installs `~/.local/bin/git-wt`, and Git
runs it as a subcommand only when that directory is on `PATH`. See
[git wt](operation.md#git-wt).

The managed `opencode2` wrapper attaches interactive sessions to the shared
background service, one process for every session in every pane, started on first
use. Every TUI sees one session list and one event stream, and it saves roughly
864 MB per pane. `oc2` and `opencode` use that default. `oc2sa`
(or `--standalone`, or `OPENCODE2_BACKGROUND_SERVICE=false`) gives one launch a
private per-pane server instead; its sessions stay on disk but are not live in
the other panes. Notifications stay per pane in both modes: the attention-tabs
plugin alerts from inside each TUI, and on the shared service only the TUI that
shows a session, or showed it last, alerts for it. See
[Notifications](notifications.md#which-pane-alerts).

The shared service is one long-lived process. It loads server config and server
plugins once, so a `chezmoi apply` that changes either, or an `opencode2 update`,
takes effect only after `opencode2 service restart`, which interrupts every
attached TUI. TUI plugins and `cli.json` load per TUI, so a relaunch is enough for
those. Standalone panes pick up everything on their next launch.

The managed `~/.local/bin/opencode2` wrapper executes the isolated binary at
`~/.local/share/opencode2/bin/opencode2` and sets that directory as the npm
prefix. npm owns the CLI version in that isolated prefix. OpenCode's native
`/update` action sees the same prefix, so it and package mode update the same
installation. `opencode2 update` and `opencode2 upgrade` add `--method npm`
unless an explicit method is present before `--`. Interactive launches attach to
the shared service. An explicit `--standalone` or `--server` passes through, and
`OPENCODE2_BACKGROUND_SERVICE=false` makes the wrapper add `--standalone`. Other
subcommands pass through unchanged. The wrapper canonicalizes its paths and
rejects a prefix whose binary resolves back to the managed wrapper. Except for
`--version` and `--help`, it also points `TMPDIR` at the agent workspace's
`tmp/` folder for the whole OpenCode process tree, including every command an
agent runs, and prunes old files there in the background; see
[OpenCode temp directory](operation.md#opencode-temp-directory).

With **AI tools → openchamber** selected, package mode also installs the web UI
on macOS or Debian. Run `openchamber-local` and open <http://127.0.0.1:3000>
on the same machine. When Zsh finds `openchamber-local` on `PATH`, it defines
`oc` as a shortcut for it. For a different web port use `oc --port 3100`.
No Docker, VPN, relay, or home server is needed.

Chezmoi selects the [shared palette](palettes.md#openchamber-theme) and turns
on OpenChamber's shared-service mode in `~/.config/openchamber/settings.json`; see
[OpenChamber settings](operation.md#openchamber-settings). OpenChamber 2.8.0 and
newer then looks up the OC2 background service the TUI uses instead of starting
its own `opencode2 serve`. That covers the browser UI and the OpenChamber desktop
app, which reads the same settings file, so the desktop needs no extra host
entry. `openchamber-local` refuses to start while that setting is off, because
OpenChamber would otherwise start a second OC2 server on the same session store.

Open the same project directory in both clients. A session started in `oc2`
can be continued in the browser; a browser session can be resumed from the
TUI's `/sessions` picker or with `oc2 -s SESSION_ID`. Both clients use your
local providers, project files and session store. Previously saved standalone
sessions in that store are available too. A private `override.zsh` that points
the TUI at a different server still takes precedence. Ctrl-C stops the web UI
and leaves the shared OC2 service running. OpenChamber does not follow the
service to a new address on its own: if the OC2 service restarts on a new port,
restart `openchamber-local` or relaunch the desktop app so it looks the service
up again.

Desktop app releases before 2.7.0 cannot use OpenCode V2 2.2.6 or newer through
their own managed server. They forward the packaged UI's
`Sec-Fetch-Site: cross-site` header, and OpenCode answers nearly every API call
with 403, so sessions do not load or resume. Update the desktop app; 2.8.0 or
newer is needed for the shared service.

The launcher binds only to loopback. On a personal machine where remote access
is wanted, set a private `OPENCHAMBER_UI_PASSWORD` before starting it and
configure a tailnet HTTPS proxy separately. Dotfiles never starts that proxy.

On npm 12 and newer, the installer explicitly allows `@opencode/cli`'s
postinstall script, which replaces the package's placeholder launcher with the
native executable. `~/.config/opencode/sync-runtime.sh` installs the local
plugin SDK at the active CLI version. The wrapper runs it before OpenCode starts
when the versions differ, including after a native `/update`, so the runtime is
not version-pinned in dotfiles and cannot remain stale.

The installer migrates `bin/opencode2` links into an older `releases/` layout
before npm takes ownership. It retains the old release and restores its link
if CLI verification or the matching runtime installation fails.

A later install that succeeds without migrating anything deletes that old
layout from the prefix: the `<version>-<epoch>.<pid>` trees under `releases/`
and `plugin-runtime/releases/`, the `previous-` runtimes it moved aside, and
`.stage.*` leftovers from interrupted runs. Anything else in those folders
stays. A run that just moved the link, or replaced a `node_modules` link into
`plugin-runtime/`, keeps the old trees until the next successful install.

`~/.config/opencode/opencode.jsonc` is merge-managed. Chezmoi reasserts the
schema, agent colors, Ricer's subagent mode, Plan handoff permissions,
`worktree.directory` (OpenCode's own worktrees go under `data.worktreesDir`; see
[OpenCode worktrees](operation.md#opencode-worktrees)), and the
`@latest` V2 registrations in a marked managed section. Local plugin entries
remain after that section, with their order, options, and comments preserved.
Managed object options also survive package-pin updates; competing registrations
warn and leave the target unchanged. See
[OpenCode server plugins](operation.md#opencode-server-plugins) for additions and
disable controls. Unknown top-level keys and comments remain intact.
A fresh host receives native ordered
`permissions`; only the exact old generated `permission` block is migrated.
Customized V1 policies remain untouched. Existing native V2 policies retain
their local choices except generic `pre-commit *` and `prek *` hook allows are
kept together, the generic
`git worktree *` allow narrows to read-only `git worktree list *`, and the
generic mutating Git deny rules become ask. A marked block in every native
policy lets agents write in the agent workspace's `scripts/`, `tools/`, and
`scratch/` folders without a prompt, ahead of the secret-file denials; see
[Agent workspace](operation.md#agent-workspace). Within `agents`, Build and Plan
colors, Ricer's mode, and Plan handoff rules are managed; other fields and
comments survive unchanged. Ricer's public definition is a subagent under
`~/.config/opencode/agents/ricer.md`, so it does not enter the Shift+Tab cycle.

Ricer configures Zsh, tmux, Neovim, terminal emulators, and CLI tools through
chezmoi. Its prompt covers shared palette and font checks, measured startup
tuning, component-picker pitfalls, terminal-chain diagnostics, and private
override boundaries. It follows the selected palette and prompt, with Dracula
and Gud as the repository defaults. It inherits the session model unless a
local agent configuration selects another one. Repository work does not
authorize a live apply or reload. The public-text validator scans its managed
definition; local prompts and memory remain outside source.

Outside YOLO mode, the seeded policy allows native reads, searches, questions, skills, subagents,
Code Mode, external document access, read-only MCP methods, browser inspection,
and common shell-based file inspection without prompting. Mutating MCP calls,
browser interaction, edits, arbitrary shell commands, and publishing still ask.
Read-only Git commands are allowed; mutating Git operations, including worktree
changes, ask. The managed global OpenCode instructions also require an explicit
`question` decision before Git mutations. Before a commit they require at least
two Release Please Conventional Commit message candidates and a user selection.
Syncing a feature branch with its base is the one pre-approved exception: a
fetch and a plain merge with the message `chore: merge <base> into <branch>`
need no question, and a push of the result still does.
Credential files and recursive removal commands remain denied.
Terraform validation and linters are allowed, while `plan`, `apply`, and
`destroy` ask, and so do the same runs through `tf`, `tofu`, and `terragrunt`
(its shortcuts, `run-all`, and `run` with or without `--all`). The explicit asks
sit after the allows, so a broad local `terraform *` allow added there does not
silence them. The managed instructions add a `question` decision before
`apply` or `destroy`, because Auto approves plain asks. Terraform state files
and the Terraform CLI credentials file are denied, `.tfvars` reads ask, and
`.env.example`, `.env.sample`, and `.env.template` files are readable. `rg` is
allowed except for its command-running `--pre` and `--hostname-bin` flags. The
recursive removal denials match `rm` as a whole word, so flags such as
`terraform fmt -recursive` are not blocked. The policy is seeded only into a
config that has no `permissions` array; an existing array keeps its own rules,
so copy later seed changes into it by hand.

The global instructions also carry a short soul block: how the agent should
sound and what it holds to, such as answers that lead with the point, a working
result over a green check, and caution scaled to what a change can break. It
states character, not rules, and says that specific rules elsewhere win. OpenCode
V2 loads only `AGENTS.md` files and the `instructions` array, so the block lives
in the managed global `AGENTS.md` instead of a standalone `soul.md`. Its
Continuity section, which has the agent save a correction to OpenViking the first
time it is made, renders only when OpenViking is selected. Like the other marked
blocks, apply rewrites the text between the markers and leaves the rest of the
file alone.

The agent suggests a fork for a side investigation that needs the existing
conversation. For a new goal, it suggests a fresh chat and offers a short
prompt to carry over what still matters. Follow-ups stay in the current chat.

`cli.json` enables session tabs and keeps OpenCode's default `Ctrl+X` as a
1500 ms leader. Chezmoi merge-manages it, so settings changed with **Open
settings** persist; see
[OpenCode terminal settings](operation.md#opencode-terminal-settings) for the
enforced and seeded keys.
Under the leader every direction key moves between tabs, so the same keys work
whether the tabs are a top bar or a side column: `<leader>h`, `<leader>k`,
`<leader>left` and `<leader>up` go to the previous tab, and `<leader>l`,
`<leader>j`, `<leader>right` and `<leader>down` go to the next. The arrows and
`<leader>t` give up OpenCode's pane-focus and terminal defaults for this, so
dotfiles releases those bindings. The session-workflow CLI plugin uses Shift+Tab
to cycle Build → Plan → Auto → YOLO → Build for the current session. Before a
session exists, the plugin yields Shift+Tab
to OpenCode's native agent cycle, whose `agent.cycle` binding is seeded to
`shift+tab`, so the first prompt need not start in Build. Custom or disabled
native bindings survive apply.
Auto is a primary agent with a red identity pill; Ricer remains available as
a subagent rather than occupying a slot in this cycle. While a terminal client
is open, Auto mirrors native `--auto`: it replies once to pending permission asks,
including a subagent's, never to configured denials or question forms. The explicit `question` decision
before Git writes remains required. Auto is stored as the session's agent,
but its permission handler needs an attached terminal client. Do not launch
that client with the global `--auto` flag when using the per-session cycle.

YOLO uses the active palette's orange for a single amber mode accent. Its
server plugin allows ordinary tool permission requests before a client sees
them, including when no terminal is attached. Configured denials, hard policies
and host permissions still apply. For work you've authorized, YOLO skips the
dotfiles confirmation questions for Git writes, commit messages and Terraform
apply/destroy. You still decide changes of scope and answer questions about the
task. A subagent follows its root session's mode. Under YOLO or Auto it
inherits the allowance for permission requests, so a background subagent does
not stall waiting for an approval. Under Build or Plan it keeps its own agent's
rules. The Git and Terraform confirmation exception stays with the primary
agent. Switching back to Build restores Build's rules; other sessions keep
their own modes.

`<leader>t` opens the built-in session list. Session tabs follow activity order
from the attention-tabs plugin; set its `order` option to `"default"` for
OpenCode's own order. See [OpenCode attention tabs](#opencode-attention-tabs).

`Home` and `<leader>f` move to the first message; the second works on keyboards
without a Home key. `Ctrl+G`, OpenCode's default for that action, is no longer
bound.

In the main prompt, Option+Enter sends and Enter inserts a newline. Both
bindings are seeded in `cli.json`, and Ghostty's Enter bindings are untouched. See
[OpenCode prompt submit keys](operation.md#opencode-prompt-submit-keys) for how
the chord travels, the autocomplete gotcha, how a host can use Cmd+Enter, and
how to opt out.

Option also moves and deletes by word in the prompt: Option+Left and
Option+Right, Option+Backspace, Option+fn+Delete, and Option+B, F, and D, with
Alt in the same place on Linux. Those are OpenCode's native bindings and are not
seeded; on macOS, Ghostty's Option keys act as Alt so the letter chords arrive.
See [OpenCode Option word keys](operation.md#opencode-option-word-keys).

### OpenViking

`ai > openviking` installs an isolated Python memory-service runtime, native
macOS/Debian user-service definitions, and read-only starter profiles. It is
off by default. Your live model configuration, provider credentials, and memory
database remain unmanaged; service activation is explicit.

Selecting it alongside OpenCode registers the official pinned plugin in the
managed section without replacing local plugin additions. See
[OpenViking local memory](openviking.md) for guided setup, private initialization,
provider authentication, loopback-only service activation, and trial measurements.

### OpenCode Sidequest

Selecting `ai > opencode` includes
[opencode-sidequest](https://github.com/crag-h4k/opencode-sidequest), tracking
npm `latest`. Its server tools run explicitly requested dependency graphs as child
sessions. The terminal panel shows the graph and step conversations; enabling
the plugin does not start a DAG on its own.

`opencode.jsonc` registers the server package. `cli.json` repeats the same
`@latest` reference to pass `options.focusKey: "<leader>p"` to the terminal half. OpenCode combines
matching package references into one terminal instance. A different version or
a local checkout path is a different reference, so remove old local registrations
when switching to the published packages.

| Key or command | Action |
| --- | --- |
| `Ctrl+X`, then `B` | Show or hide the Sidequest panel |
| `Ctrl+X`, then `P` | Open the panel or move focus between it and the session |
| `Ctrl+X`, then `O` | Return from a step session to the DAG's origin |
| `/dag` | Open the newest graph and focus the panel |
| `/side-panel`, `/dag-origin` | Command alternatives for panel toggle and return |

Dotfiles keeps OpenCode's default `Ctrl+X` as the leader. The focus shortcut is a Sidequest plugin
option, not a custom entry under `keybinds`, which only accepts native command
IDs. Existing `focusKey` options survive applies. Native session navigation
bindings remain unchanged.

The stock `session.sidebar.toggle: "<leader>b"` is migrated to `"none"` to free
the panel toggle. Custom sidebar bindings and explicitly disabled values are
preserved. `session.sidebar: "hide"` is seeded only when absent.

Sidequest's own panel and composer strip show DAG progress. Pillbox's optional
Sidequest pill has no data adapter yet and stays disabled by default. See the
Sidequest README for the unresolved step-message navigation and focus-return
issues. Both npm packages must exist before deploying this integration.

### OpenCode attention tabs

Selecting `ai > opencode` includes `v2-plugins/attention-tabs`, a small local CLI
plugin that makes tabs aware of what needs you. One OpenCode process hosts every
session tab, so the plugin reads the tab list and each tab's whole session
family, including subagents. It works without tmux. Only the pane tint needs
tmux and the notifier.

Every tab gets an urgency class. The class drives the jump order, the banner, and
the pane tint. It never moves a tab.

| Class | Rank | Source |
| --- | --- | --- |
| Permission or error | 4 | A pending permission in the tab or its subagents, or an `error` unread marker |
| Question | 3 | A pending question form |
| Completion | 2 | An `activity` unread marker |
| Busy or idle | 0 | Nothing waiting on you |

Tab order follows activity instead, newest furthest right. A tab moves to the
right end when one of these arrives:

| Activity | Event |
| --- | --- |
| You send a prompt, or a queued one starts | `session.execution.started` on the tab's root session |
| A turn finishes or fails | `session.execution.succeeded` or `session.execution.failed` on the root |
| You interrupt a turn | `session.execution.interrupted` with reason `user` |
| The tab or one of its subagents asks for permission or asks a question | `permission.asked` or `form.created` |

Looking at a tab never moves it, and neither does its unread marker or busy
flag. A subagent's own turns, a server shutdown, and an idle eviction don't count
either. The server sends one start and one end per busy period, so answering a
permission mid-turn is not a second move. Nothing is re-sorted at launch: a tab
with no activity since the TUI started stays where you left it.

| Surface | Behavior |
| --- | --- |
| Activity order | On by default (`order`). Moves a tab to the right end on activity, after a 300 ms trailing debounce. A burst moves each tab once, in the server's event order, and waits while a leader chord is pending. The tab in view moves too and keeps focus, because the TUI tracks it by session, not by position |
| Toast | A permission or question in another tab raises a toast. OpenCode adds its clickable Open action when that tab's root differs from the one on screen |
| Banner | A clickable line above the prompt names the top-ranked other tab with a pending permission, question, or error. Unread completion markers do not leave a banner. Clicking it focuses that tab |
| Jump | `attention.jump` (default `<leader>z`, `/attention-jump`, command palette) focuses the most urgent other tab. Repeat to step through the rest in rank order |
| Pause | `attention.sort.pause` (`/attention-sort`, command palette) toggles sorting so you can drag a tab by hand. Activity while paused is dropped, not replayed on resume |
| tmux tint | Asks the notifier to tint the pane: `tint own <group>` for the tab in view, `tint elsewhere <group>` for another tab that is waiting on a permission, question, or error, `tint clear` for none. Another tab that only finished does not tint the pane, because with many tabs one is nearly always unread. The first state is always sent, so a tint an earlier process left is dropped, and the tint is cleared when the TUI exits. A tint for a waiting tab is held for 400 ms after the plugin starts, so the release of a controller it replaced on a reload cannot erase it. Applied on a change of state only, so a keypress or click that clears a tint, an elsewhere one included, is not undone. See [notifications](notifications.md) |

TUIs on one server share a tab list (`tabs.scope` `global`, or `cwd` in the same
directory), and every one of them hears every event, so only one of them moves
tabs. Each TUI writes its active tab, a key for its set of open tabs, and a
heartbeat to the plugin's shared storage. Among the live TUIs that publish the
same key, the lowest id moves and the rest skip the batch. An entry stops counting
once it is older than `activeTtlMs`, so a crashed mover hands over. Two `cwd`
lists that happen to hold the same sessions elect a single mover between them, and
the other list stays put.

Set the options on the `./v2-plugins/attention-tabs` entry in `cli.json`:

| Option | Default | Meaning |
| --- | --- | --- |
| `order` | `"activity"` | `"activity"` moves a tab to the right end on activity. `"default"` keeps OpenCode's own order. Not seeded, so a host's choice survives |
| `jumpKey` | `<leader>z` | Chord for `attention.jump`. `false` or `"none"` leaves it unbound. Seeded |
| `toast` | `true` | Toast for another tab's permission or question |
| `banner` | `true` | Banner above the prompt |
| `tmuxSink` | `true` | Tint the tmux pane through the notifier |
| `notifierCommand` | `~/.config/notify/opencode-events.sh` | The command the tint calls |
| `debounceMs` | `300` | Trailing debounce before tabs move |
| `activeTtlMs` | `15000` | How long another TUI's entry counts without a heartbeat, for ownership and the mover |
| `debugLog` | none | A file path; appends one JSON line per decision for diagnosis |

The tint runs only when `tmuxSink` is true, `$TMUX` and `$TMUX_PANE` are set, and
`notifierCommand` exists and is executable. Otherwise it does nothing and the rest
keeps working. The command is started detached with its output ignored and is never
awaited.

An earlier sorter was disabled over a focus problem on macOS that no headless
test reproduces. Activity order moves the tab in view too; a hand check on macOS
on 2026-12-14 kept focus on the moved tab. Earlier releases had a `sort` option
for an urgency sort, seeded `false`. That sort is gone, and the `cli.json` merge
removes the leftover key. A click on the banner and the pane tint were confirmed
with synthetic mouse events in isolated tmux; the real Ghostty click is a manual
check.

The older `plugins/priority-tabs` experiment is gone. It sorted by view time, so
every tab you visited moved, and that is the likely cause of its focus bug.
Activity order never reads view time.

### OpenCode V2 footer

The footer comes from the
[opencode-pillbox-statusline](https://github.com/crag-h4k/opencode-pillbox-statusline)
npm package, tracking npm `latest`. It draws a row of pills: project, Git,
agent and model, elapsed time, subagents, context, session cost, model tier,
and provider quota at the right edge. As the terminal narrows, lower-priority
pills shrink and then drop. Colors come from the active OpenCode theme, so
`gud-lucent` keeps the footer on the shared palette.

OpenCode passes `opencode.jsonc` options only to a plugin's server half, so
dotfiles registers the package twice:

- `opencode.jsonc` loads the server half, which fetches provider quota. The
  managed entry carries a reference audit for a known release, not future versions.
- `cli.json` loads the terminal half with the dotfiles options, after
  `-opencode.prompt.footer` disables the stock footer and its command-palette
  hint.

The managed options color the dirty-Git, effort, and quota-warning pills
`hue.yellow`, and the spinner, elapsed, and context pills `hue.cyan`. The native
`gud-lucent` theme maps both hues to the exact palette colors; other themes
fall back to `feedback.warning` and `hue.accent`. The `tierIcons` chezmoi data
key (`value` or `heat`) sets the tier pill's icon ramp on every apply.

Change options in the pillbox entry of `~/.config/opencode/cli.json`. The merge
owns the `@latest` reference and the tier ramp, and seeds the other options one key at
a time, so your edits survive `chezmoi apply`. Change the ramp through
`tierIcons` instead. A managed option you delete comes back on the next apply;
set it to the value you want instead. The pillbox README covers every option,
the layout rules, and each quota endpoint.

Copilot model tiers stay off. Without them the tier pill bands models by
catalog price and makes no network call. Turning them on sends Copilot `/models`
requests that identify as VS Code Copilot Chat; read the README's data and
privacy section first. To opt in, replace the managed string in
`opencode.jsonc` with the object form below. The merge keeps its options when it
changes the reference.

```jsonc
{ "package": "opencode-pillbox-statusline@latest", "options": { "tiers": true } }
```

On existing hosts, `home/.chezmoiremove` deletes the old local footer
(`v2-plugins/statusline`) and its `plugin/` quota helpers, and the `cli.json`
merge drops their registrations.

The local CLI plugins (the agent catalog, attention tabs, and `/demo`) import `@opencode/plugin`,
OpenTUI, and Solid. `sync-runtime.sh` installs versions matching the CLI into
`~/.config/opencode/node_modules`. Package mode runs it, and the `opencode2`
wrapper reruns it at launch, where it exits early once the versions match.
Chezmoi does not track that tree.

Older releases pinned that runtime with a managed `package.json` and
`package-lock.json` in `~/.config/opencode`. Left behind, they make `npm ls`
and `npm audit` describe the old pins, and a plain `npm install` there would
downgrade the runtime. `home/.chezmoiremove` deletes them on apply while they
still carry the retired `dotfiles-opencode-runtime` name. OpenCode lets you keep
your own `package.json` in that folder, and one with any other name stays.

Selecting `ai.opencode` includes this footer. The separate `ai.statusline`
selection controls Claude's statusline and Codex's theme.

`/demo` comes from a small dotfiles CLI plugin in `v2-plugins/demo`. It opens a
fresh session using the selected provider and model, with the lowest supported
reasoning variant. Its dedicated agent reads one small bundled file and answers
in at most 60 words, with a two-step limit. It cannot edit files, run shell
commands, or launch subagents. The completion toast reports actual usage;
normal system and tool instructions still consume input tokens. `/demo` takes
no arguments, and an argument never starts a model request.

The same palette overrides the built-in prompt metadata colors through
`agents.build.color` and `agents.plan.color`. Build renders in palette green;
Plan renders in palette blue.

An unselected component is excluded twice. Its targets are ignored by
`home/.chezmoiignore`, and its externals disappear from
`home/.chezmoiexternal.toml`.

The Git ignore file follows `git > ignore_global`. Claude and Codex config files
remain managed when either their hooks or the shared statusline needs them.
Ghostty follows `terminal > ghostty`; iTerm2 additionally requires macOS.

Standalone tool configs install regardless of component selection:
`~/.darglint`, `~/.flake8`, `~/.tflint.hcl`, `~/.markdownlint.yaml`, and
`~/.config/yamllint/config`. These belong to their command-line tools, not to
Neovim.

The Neovim component also installs the command-line tools behind its
integrations. The cross-platform package plan owns shell-visible
markdownlint-cli2, ShellCheck, yamllint, and Luacheck. Mason owns TFLint.

Mason owns language servers and editor-only Gitleaks. It installs missing
packages at startup but does not update or reconcile existing versions. See
[Neovim tooling](neovim.md) for the complete ownership model.

Neovim activates servers with `vim.lsp.config()` and `vim.lsp.enable()`,
including Docker's official Dockerfile and Compose server.

tenv reads `.terraform-version`, `.tfswitchrc`, `.tool-versions`, Terragrunt
constraints, and Terraform `required_version`. It verifies checksums and
HashiCorp signatures for missing Terraform versions.

The raw answer is stored as `componentSelection` and parsed into component
tables in `~/.config/chezmoi/chezmoi.toml`. Later applies reuse it without
prompting.

### Palette and install confirmation

The palette picker opens only when the `theme` setup action is selected.
Otherwise init keeps the current value.

With Gum, the picker lists each theme as a colored row (its name on its own
background, then its accents), supports type-to-filter, and lists the current
theme first so Enter keeps it. Without Gum, the same rows appear as a numbered
list and a short prompt asks for a number. Interactive use never requires
memorizing a palette ID. The result is stored as `data.palette`, with Dracula as
the default. Rows drop to plain text under `NO_COLOR` or `TERM=dumb`, and use
256-color codes unless `COLORTERM` is `truecolor` or `24bit`. See
[Picker preview](palettes.md#picker-preview) for the details.

The committed catalog renders every supported terminal and AI surface. It is
generated from the vendored base16 collection at authoring time, so apply does
not need Python, the submodule, or network access.

Set `DOTFILES_PALETTE=<id>` for a non-interactive selection. See
[Palette catalog](palettes.md) for generation and mapping details.

The final screen shows pending install, update, removal, check, and blocked
actions. Current packages remain in the resolved plan but stay out of the
display. Colors honor `NO_COLOR`, and every line names its package source and
whether it floats or is pinned.

The plan refreshes Homebrew or APT metadata before it is shown, then uses the
fresh inventory and upstream versions to resolve one plan. The installer and
its child scripts consume those same decisions and exact target versions.
Matching installed versions are skipped. Failed metadata lookups are reported
as blocked instead of prompting blind reinstalls. Missing executable or runtime
files still trigger repair. The saved approval is scoped to the source tree,
component selection, and relevant installer content.
Pending package work uses one `[y/N]` confirmation. A fully current plan prints
`Everything is up to date.` in green and continues without a prompt. On macOS,
dotfiles passes Homebrew's `--no-ask` after approval so Homebrew does not ask
again. On Debian, a new selected third-party repository triggers one extra
metadata refresh after it is added.

Package mode installs missing tools and updates the managed set. Config-only
mode still clones missing selected chezmoi externals and runs safe finalizers,
but skips external refreshes, package managers, release binaries, language
packages, `chsh`, and Neovim synchronization.

Missing selected Git externals are part of chezmoi's configuration payload.
Chezmoi clones them while materializing selected configuration, before the
post-apply installer. Existing checkout refreshes are different: package mode
checks status, tracking configuration, and declared URL after package approval,
then fetches only the matching tracking remote and fast-forwards clean branches.

On macOS, package mode batches selected formula and cask installs and upgrades.
An existing Ghostty app that is not managed by Homebrew is reported as a manual
exception. On Debian, NodeSource's Node.js package bootstraps Node.js 24 and
bundled npm first. The remaining APT packages use one batch install with the
resolved candidates, without running a distribution upgrade. Debian's separate
`npm` package is not selected because it conflicts with the bundled runtime.
Ghostty remains a manual install there too.

Floating npm CLIs, Neovim Python providers, LuaRocks tools, and
checksum-verified GitHub release binaries install only when their resolved
version differs or their installation needs repair. The plan also lists each
Lazy plugin, Treesitter parser, Mason package, and selected Zsh or tmux Git
checkout with its installed and candidate version or revision. Current items
are skipped; metadata failures appear under `Could not check`.

Floating npm candidates resolve through `npm outdated`, which honors npm's date
filters, with `NPM_CONFIG_MIN_RELEASE_AGE=0` set in the process environment.
Chezmoi-driven npm work therefore sees the newest release despite a release-age
cooldown in the user's npm config, and the preview shows the version the
installer will fetch. The override applies to the package plan, every npm
installer, and runtime synchronization; it never edits `~/.npmrc`, and npm run
outside these entrypoints keeps the user's policy. See
[OpenCode updates](operation.md#opencode-updates).

Native discovery refreshes registry metadata and Git objects without installing
packages or changing checked-out files. Parser candidates come from the planned
Treesitter plugin revision. Execution uses the selected versions and commits
instead of resolving a different update set after approval. Dirty, detached,
ahead, or diverged managed Git checkouts are reported before installation.

On a fresh host, missing Git or Neovim managers appear as bootstrap
prerequisites. Missing chezmoi externals are resolved after configuration
materializes them. The installer then displays the concrete package details
and installs them under the approval already given; it does not ask again. A
resolved source that was not in the approved plan still asks, and so does a
standalone run with no prior approval. Unattended mode retains its explicit
assume-yes behavior.

Every installer run saves output, its plan, and final exit status under
`${XDG_STATE_HOME:-~/.local/state}/dotfiles/install/`, with private permissions.
`scripts/install.sh --log` displays the latest log and `--log-path` prints its
path; neither option starts installation. Independent steps continue after a
failure, but the final installer result is nonzero so chezmoi can retry it.

Exact versions remain source-controlled. Package mode reasserts the pinned
tree-sitter CLI instead of advancing it. The pinned OpenCode statusline plugin
reference, prek revisions, and palette submodule commit change only
through repository updates. Initializing that exact palette submodule commit
happens only after package approval.

The plan appears on first init or when the `package mode` setup action is
selected. A normal later init reuses the saved mode.

Every package-mode apply refreshes and shows the plan, including unchanged
component selections. `cup` uses a scoped re-init that keeps the component
choices and opens the same plan and approval prompt.

Non-interactive init requires `DOTFILES_INSTALL_MODE=configs` or
`DOTFILES_INSTALL_MODE=packages`. Without one, chezmoi stops before apply.

An unattended package install also needs `DOTFILES_ASSUME_YES=1`. Without it, a
headless apply declines package changes and writes configuration only.

For unattended applies with package mode already saved, set
`DOTFILES_ASSUME_YES=1`. To switch from configs to packages with the scoped
headless re-init, all three opt-ins remain required:

```sh
DOTFILES_PACKAGE_UPDATE=1 \
DOTFILES_INSTALL_MODE=packages \
DOTFILES_ASSUME_YES=1 \
  chezmoi init --apply --no-tty
```

### Adding APT repositories

Some tools are not in Debian main and install from third-party APT repositories:
NodeSource (Node.js 24) and the GitHub CLI. The installer
adds each one only when a selected component needs it, and only if the host does
not already provide it.

On Debian, adding a repository asks first:

```text
dotfiles: add apt repository GitHub CLI (https://cli.github.com/packages)? [y/N]
```

Answer `y` to add it. Declining skips only that repository; the affected tool is
skipped with a warning instead of failing the run.

`DOTFILES_ASSUME_YES=1` adds the repositories without prompting. The Trixie
container and CI already set it, so unattended installs stay silent.

### Terminal (Ghostty, iTerm2)

Terminal configuration is opt-in. Ghostty is the cross-platform submenu
default; iTerm2 is macOS-only.

Both are gated by `home/.chezmoiignore`. iTerm2 also requires
`.chezmoi.os == "darwin"`, and its cask exists only in the macOS installer.
Selecting it on Debian is harmless.

The tmux status bar uses Nerd Font icons for wired network (U+EF09), CPU
(U+F2DB), memory (U+EFC5), and clock (U+F017). These Basic Multilingual Plane
glyphs preserve the rounded layout without the redraw stacking observed with
the previous icon set in Termius on iPadOS. Select a current Nerd Font in each
terminal, including Ghostty and iTerm2. In Termius, open the terminal side
panel's **Themes** tab and choose JetBrains Mono or Meslo. UTF-8 alone does not
guarantee that a terminal and tmux agree on glyph widths.

#### Ghostty

Ghostty runs on macOS and Linux. Its config at
`~/.config/ghostty/config` is rendered from
`home/dot_config/ghostty/config.tmpl`, with OS-specific keys gated in the
template.

The selected palette lands at `~/.config/ghostty/themes/dotfiles.conf`. Hack
Nerd Font Mono provides the prompt and tmux glyphs.

On macOS both Option keys act as Alt (`macos-option-as-alt = true`), so
Option+B, Option+F, and Option+D reach zsh and OpenCode as word keys on any
keyboard layout. Neither key then types accented or special characters. Set
`macos-option-as-alt` to `left`, `right`, or `false` in
`~/.config/ghostty/override.conf` to choose differently on one machine; see
[OpenCode Option word keys](operation.md#opencode-option-word-keys). Linux sets
nothing, because Alt already arrives as Alt.

A top-aligned, 40% quick terminal toggles with Command+backtick on macOS or
Control+backtick on Linux. macOS needs Accessibility permission. Linux needs a
desktop that implements the XDG GlobalShortcuts portal.

On macOS the toggle is a global keybind served by the running Ghostty process,
so it does nothing until Ghostty is up. Ghostty reads global keybinds through an
event tap, and macOS feeds no keys to any event tap while an app holds Secure
Input. A focused password field in a browser does exactly that, so
Command+backtick did nothing while a login page had its password box focused.

A managed LaunchAgent, `io.github.crag-h4k.dotfiles.ghostty-hotkey`, covers both
gaps. It runs `~/.local/bin/ghostty-hotkey`, which:

- Starts Ghostty at login with `open -g -b com.mitchellh.ghostty --args --initial-window=false`:
  no window, no focus grab, just the keybind. `open` leaves a running Ghostty
  alone, and opening Ghostty by hand while it is not running still gives you a
  normal window.
- Builds `~/.local/share/dotfiles/ghostty-hotkey/main.swift` with the Command
  Line Tools' `swiftc` into `~/Library/Caches/io.github.crag-h4k.dotfiles/`
  when the source has changed, which takes a couple of seconds, then runs it.

That program registers Command+backtick as a Carbon hotkey, which Secure Input
does not block. Ghostty's keybind still sees every press first and keeps the
ones it acts on, so the Carbon hotkey only fires for the rest: presses during
Secure Input, presses while Ghostty is frontmost, and presses while Ghostty is
not running. It toggles the dropdown with Ghostty's `toggle_quick_terminal`
AppleScript action. When Ghostty is not running, the press starts it without a
window and the next press opens the dropdown. Ghostty's AppleScript needs a
terminal to aim at, and a windowless Ghostty has none until the dropdown has
opened once, which is why the agent starts Ghostty at login instead of waiting
for a press.

macOS asks about the agent twice:

- System Settings, General, Login Items & Extensions lists it as
  `ghostty-hotkey` under Allow in the Background. Leave it on. The agent it
  replaced ran `/usr/bin/open`, showed up there as `open`, and was easy to switch
  off by mistake; apply deletes that old plist.
- The first Carbon press asks whether `ghostty-hotkey` may control Ghostty
  (Privacy & Security, Automation). Every rebuild is a new ad-hoc signed binary,
  so macOS asks again after the Swift source changes.

The agent logs to `~/Library/Logs/ghostty-hotkey.log`, one line per Carbon press
with the time the toggle took. Without the Command Line Tools, including a
selection `xcode-select -p` still prints after the tools were removed, it logs
that and exits, and Ghostty's own keybind keeps working everywhere except during
Secure Input. It also exits if another app already holds Command+backtick as a Carbon
hotkey. To change the chord, change the Ghostty keybind and the two constants at
the top of `main.swift` together.

To see whether Secure Input is on right now (no output means it is off):

```zsh
ioreg -l -w 0 -d 1 -k IOConsoleUsers | grep -o '"kCGSSessionSecureInputPID"=[0-9]*'
```

The PID is whichever app was frontmost when Secure Input started, which is not
always the app holding it.

Turn the agent off without touching the source (launchd remembers this across
applies):

```zsh
launchctl bootout "gui/$(id -u)/io.github.crag-h4k.dotfiles.ghostty-hotkey"
launchctl disable "gui/$(id -u)/io.github.crag-h4k.dotfiles.ghostty-hotkey"
```

Native autohide is off on macOS. Ghostty's `quick-terminal-autohide` hides the
dropdown on any loss of key focus, and system helpers such as Notification
Center and `CoreServicesUIAgent` take key focus for a few milliseconds with no
app switch, so the dropdown used to vanish at random. A second agent,
`io.github.crag-h4k.dotfiles.ghostty-quick-hide`, runs
`~/.local/bin/ghostty-quick-hide` (a JavaScript for Automation script, so there
is nothing to build). It hides the dropdown on two real signals:

- Another regular app, one with a Dock icon, becomes active. That covers
  Cmd+Tab and clicks into a different app. Background helpers never count.
- A mouse button goes down outside the dropdown. That covers clicking back into
  the app you summoned it from, which never lost activation, so no activation
  event fires for it.

The hide is Ghostty's own `toggle_quick_terminal` action sent over AppleScript,
so it needs no Accessibility permission, and it does not depend on which key
opens the dropdown. It does need Ghostty 1.3 or newer with `macos-applescript`
left at its default of `true`.

The first hide asks macOS whether `osascript` may control Ghostty. Allow it, or
the dropdown will not hide when you click away (System Settings, Privacy &
Security, Automation). The agent logs to `~/Library/Logs/ghostty-quick-hide.log`.
Run the script by hand with `--dry-run` to log what it would hide, or `--trace`
to log every activation and click. Clicking a regular Ghostty window does not
hide the dropdown, because the script ignores Ghostty's own activations.

Load both agents now instead of waiting for the next login:

```zsh
for label in ghostty-hotkey ghostty-quick-hide; do
  launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/io.github.crag-h4k.dotfiles.$label.plist
done
```

To go back to Ghostty's native autohide, set `quick-terminal-autohide = true`
in `override.conf` and stop the hide agent, or the two will both fire:

```zsh
launchctl bootout "gui/$(id -u)/io.github.crag-h4k.dotfiles.ghostty-quick-hide"
launchctl disable "gui/$(id -u)/io.github.crag-h4k.dotfiles.ghostty-quick-hide"
```

On macOS, Ghostty can also read
`~/Library/Application Support/com.mitchellh.ghostty/config`. These dotfiles
manage only the XDG path. Remove an old Application Support config or symlink
if it shadows the managed file.

On macOS, selecting Ghostty installs the Homebrew cask unless the app or cask is
already present.

##### Local overrides

`~/.config/ghostty/override.conf` holds machine-local Ghostty settings. The
managed config ends with `config-file = ?override.conf`, where the leading `?`
marks the include optional, so Ghostty starts clean when the file is absent and
nothing needs to be created for you. Included files load last, so the override
wins.

The file is not chezmoi-managed and is ignored by `chezmoi add`. See
[Local overrides](operation.md#local-overrides) for the shared pattern across
Ghostty, tmux, and Zsh.

##### Ghostty on Debian

Ghostty is not in Debian main and is no longer auto-installed. The third-party
apt repository it previously used goes subscription-only on 2026-10-01, so the
automated Debian path is dropped. Selecting the component still applies the
managed config; install the binary manually.

The free replacement is the community `mkasberg/ghostty-ubuntu` build (Trixie,
amd64 and arm64, per-asset SHA256). apt resolves the GTK dependencies from Trixie
main:

```zsh
arch=$(dpkg --print-architecture)
curl -fLO https://github.com/mkasberg/ghostty-ubuntu/releases/download/1.3.1-0-ppa2/ghostty_1.3.1-0.ppa2_${arch}_trixie.deb
sudo apt install ./ghostty_1.3.1-0.ppa2_${arch}_trixie.deb
```

The selection reaches the installer as `INSTALL_TERMINAL_GHOSTTY`; on Debian it
gates only the config, not a binary install. Other Linux installation options are
documented by [Ghostty](https://ghostty.org/docs/linux).

#### iTerm2

iTerm2 profiles are managed as Dynamic Profiles, not as a full preferences
plist. The source is `~/.config/iterm2/dotfiles.json`.

`scripts/install-iterm2.sh` links it into
`~/Library/Application Support/iTerm2/DynamicProfiles/`. This avoids committing
a `~/Library` tree or machine state such as window positions, bookmarks, and
updater timestamps.

Dynamic Profiles are read-only in the iTerm2 interface. Edit the JSON source.

Both profiles send Esc+ from the left and the right Option key
(`Option Key Sends` and `Right Option Key Sends` are 2), so Option+B, Option+F,
Option+D, Option+Backspace, and Option+Enter reach OpenCode and zsh as Alt, the
same bytes Ghostty sends. They also set `Treat Option as Alt` (iTerm2's "Treat
option as Alt for special keys like arrows"), so the arrows arrive as `ESC[1;3D`
and its relatives; with it off, Option+arrow typed `D`, `C`, `A`, or `B` in
OpenCode. Neither Option key then types accents or special characters.
Set both values back to 0 in `home/dot_config/iterm2/dotfiles.json.tmpl` to get
them back; see
[OpenCode Option word keys](operation.md#opencode-option-word-keys).

On a fresh machine, iTerm2 loads the profiles from JSON. If matching regular
profiles already exist, iTerm2 keeps them because it rejects duplicate GUIDs
and will not run with an empty profile list. The committed JSON remains the
clean source of truth.

When selected, apply installs the iTerm2 cask, writes the JSON, creates the
link, pins the default-profile GUID, and sets a few application defaults.
Restart iTerm2 afterward; a running process can rewrite its preferences on
exit.

The AI API key stays in the macOS Keychain and is never synced. Profile behavior
lives in `home/dot_config/iterm2/dotfiles.json.tmpl`; generated palette objects
should not be edited independently.

## Changing components later

> One-time migration: if your `~/.config/chezmoi/chezmoi.toml` predates the `git`/`ai` submenus
> (it has flat `gitconfig`/`ai` booleans under `[data.components]`), run `chezmoi init` once
> before the next `apply` to regenerate the config with the nested `[data.components.git]` /
> `[data.components.ai]` tables. The templates `dig` into those tables, so an `apply` against a
> stale flat config errors until the schema is regenerated.
>
> The same applies to the `terminal` component: if your config still has the old bare `iterm2`
> boolean under `[data.components]` (from before `iterm2` became the `terminal > iterm2`
> sub-feature), run `chezmoi init` once to regenerate the `[data.components.terminal]` table.
> To keep iTerm2 selected through the migration, pick `terminal` with both `ghostty` and
> `iterm2` in the submenu (a plain re-init defaults `terminal` to `ghostty` only). Digging
> `terminal.iterm2` against the stale bare `iterm2` key does not error (it just reads the
> default), but the file gates track `terminal.*`, so `iterm2` config is unmanaged until the
> table is regenerated.

There are two ways to change the selection.

- Re-open the picker. The `ccomp` alias runs `chezmoi init --apply`:

  ```zsh
  ccomp     # alias for: chezmoi init --apply
  ```

  With Gum installed, this reopens the picker with the current selection
  checked, then applies. Escape leaves the selection unchanged.

  Every apply checks the selected packages in package mode. Newly selected
  components install in that run, and unchanged selections can receive updates.

  Without Gum, `promptStringOnce` does not ask again while
  `componentSelection` is set. Clear the value first:

  ```zsh
  sed -i.bak '/componentSelection/d' ~/.config/chezmoi/chezmoi.toml
  chezmoi init --apply
  ```

- Or edit `~/.config/chezmoi/chezmoi.toml` directly and adjust the booleans, then
  `chezmoi apply`:

  ```toml
  [data]
      palette = "dracula"
      zshTheme = "gud"
      worktreesDir = "$HOME/worktrees"
      agentsDir = "$HOME/agents"
      installMode = "configs"
      packageRun = 0
  [data.components]
      zsh = true
      tmux = false
      neovim = true

  [data.components.git]
      config = false
      ignore_global = true

  [data.components.ai]
      codecompanion = false
      claude_hooks = false
      codex_hooks = false
      statusline = false
      opencode = true
      copilot = false

  [data.components.terminal]
      ghostty = true
      iterm2 = false
  ```

  Keep the bare `zsh`/`tmux`/`neovim` keys above the `[data.components.git]`,
  `[data.components.ai]`, and `[data.components.terminal]` tables - once a TOML sub-table is
  opened, later bare keys fall into it.

Turning a component off removes unmodified managed files on the next apply.
Locally edited files remain in place. Turning a component on writes its files
and fetches its plugins.

With `git > managed config` enabled, the installer creates an empty mode-600
`~/.gitconfig.override` only when the file does not exist. The managed Git
configuration contains no author identity, signing key, or work-specific path.
Use private aliases in the override to set repository-local identities. The
global ignore remains independently selectable.

The installer does not print, inspect, or overwrite an existing Git override.

The `run_after` installer runs on every apply using the saved component
booleans. Packages remain limited to `installMode = "packages"` and require
confirmation. Use `cup` to open only the package plan and mode prompt, without
changing your component choices.

To enable CodeCompanion later, set it to true under `[data.components.ai]` or
select it in the AI submenu, then apply. The selection also sets
`components.neovim = true`; choose package mode to install Neovim and the ACP
bridge.

### Updating packages

With package mode saved, any of these commands checks missing packages and
updates the selected floating set across package managers:

```sh
chezmoi update
chezmoi apply --refresh-externals
chezmoi init --apply
```

`cup` remains a shortcut for the package-only mode prompt. Its explicit
requests still increment `packageRun` for compatibility, but the installer no
longer depends on that integer changing.

A plain `chezmoi apply` also checks packages in package mode. Save
`installMode = "configs"` to keep configuration-only applies fast and free of
package-manager work. Source-controlled pins are reasserted, not advanced.

### Changing the palette

Re-run the picker and check `theme`, or set `data.palette` directly.

```zsh
ccomp     # re-opens the picker; check "theme" in the setup actions
```

With Gum, checking `theme` opens a single-select list of the catalog with the current
scheme pre-selected; leaving it unchecked keeps the current palette. Or edit the config and apply:

```toml
[data]
    palette = "gruvbox-dark"
```

Valid ids are the `paletteOrder` keys in `home/.chezmoidata/palettes.yaml`. To add a scheme, add it to
`CURATED` in `scripts/build-palettes.py`, run `python3 scripts/build-palettes.py` and
`python3 scripts/build-opencode-theme.py`, and commit both regenerated data files (CI's `--check`
gates fail if either is stale). See [Add a scheme](palettes.md#add-a-scheme).

### Changing the Zsh prompt

Gud remains the default prompt and follows the selected terminal ANSI palette. To use another
existing Oh My Zsh theme or a readable theme file, edit `data.zshTheme` and apply:

```toml
[data]
zshTheme = "robbyrussell"
# zshTheme = "~/src/my-prompt.zsh-theme"
```

An invalid name or unreadable path prints a warning and falls back to Gud.
