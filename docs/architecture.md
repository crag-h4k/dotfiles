<!-- docs/architecture.md -->
# Architecture

## Table of Contents

- [How it works](#how-it-works)
- [Who owns what](#who-owns-what)
- [What lives where](#what-lives-where)

## How it works

Managed content lives under `home/`, selected by the repository-level
`.chezmoiroot`. Files there use chezmoi naming conventions:
`home/dot_zshrc` becomes `~/.zshrc`, for example.

Project scripts, tests, docs, workflows, linter policy, and `vendor/` stay
outside the managed source root. They cannot accidentally become files in a
host's home directory.

`home/.chezmoi.toml.tmpl` handles component selection during `chezmoi init`.
It uses a `gum` checkbox when Gum is on `PATH` and a numbered
`promptStringOnce` menu otherwise.

Both interfaces come from `$components`, with `$gitFeatures`, `$aiFeatures`,
and `$terminalFeatures` supplying the nested menus.

The resolved choices live in the host's `[data.components]` tables.
`home/.chezmoiignore` and `home/.chezmoiexternal.toml` read those values, so an
unselected component has neither local targets nor downloaded externals.
Both templates use `dig` for nested feature tables.

Selected upstream plugins are chezmoi externals. Chezmoi clones missing
checkouts during apply. Approved package mode owns routine updates so it can
check cleanliness and fast-forward safety first.

This creates an intentional boundary. Selected configuration payloads,
including missing externals, materialize through chezmoi before the installer.
Package managers, palette submodule initialization, and refreshes of existing
external checkouts happen only after package confirmation.
Agent skills are separate immutable file externals with exact commit URLs and
per-file SHA-256 checksums. They never use the floating plugin refresh path.

Shared palette data lives in `home/.chezmoidata/palettes.yaml`. Templates render
one selection into Ghostty, iTerm2, tmux, notifications, Claude, Codex, OpenCode,
OpenChamber, and Neovim. Consumers do not keep their own slightly different copies.

Package planning starts in `scripts/package-plan.sh`. It refreshes the active
package manager before init displays the deduplicated plan, and
`scripts/install.sh` uses those same records for Homebrew, APT, casks, release
archives, npm, pip, and LuaRocks.

The plan refreshes package metadata before one approval prompt. After approval,
Homebrew and APT use that fresh metadata and batch selected package-manager
operations. Independent operations report their own failure and the run ends
with an aggregate result summary.

After native packages, Node verification, and uv bootstrap complete, AI runtimes
install in up to three independent groups: OpenCode's isolated prefix,
OpenViking's Python environment, and the shared npm prefix. The OpenCode group
also stages the optional OpenChamber web package in its own release directory.
Copilot and Caveman remain serial within the shared-prefix group.
Each group uses the
same approved plan and reports its counts back to the top-level summary before
Git runtime updates begin. Neovim setup finishes before these groups because
its npm tools also use the shared prefix.

The installer uses a `run_after` hook, so every apply checks the selected set
when package mode is saved. Update, external refresh, and init/apply all use
this same path. Config-only mode does not resolve or install packages.

Each package run with pending work has one `[y/N]` confirmation after the
refreshed plan. An approval given during `chezmoi init` also covers the apply
that follows it, so init with apply asks once. A fully current plan displays a green `Everything is up to
date.` message and continues without prompting. Set `DOTFILES_ASSUME_YES=1`
for an unattended deployment. Declining, or running headlessly without that
opt-in, applies configuration only and does not change the stored `installMode`.

On Debian, NodeSource and Aqua Security use explicit signed APT sources.
NodeSource is selected for Neovim or any Node-dependent AI feature. Its Node.js
package bundles npm; it is installed and verified before the remaining APT
batch and npm consumers. Debian's older nodejs-only candidate is deferred until
NodeSource is configured. A current Node.js with broken npm triggers package
reinstallation rather than passing the runtime check. tenv,
Neovim, tree-sitter CLI, yq, and Vale release downloads are
checksum-verified; user-local executables use atomic replacement. tenv also
verifies HashiCorp signatures when its `terraform` proxy installs a project
version.

Neovim releases stage as complete versioned trees containing the binary,
runtime, and libraries. A headless health check runs before the stable pointer
and wrapper switch. The previous tree remains available for rollback, and an
APT-owned Neovim package is removed only after the staged tree works.

OpenCode 2 uses an isolated npm-owned CLI and a local plugin runtime. The SDK
matches the CLI version; OpenTUI and Solid.js candidates satisfy the declared
peer requirements. Metadata failure stops runtime installation before changing
existing modules. Chezmoi manages the wrapper and configuration, not runtime
`node_modules` or npm lockfiles.

The tmux `↓ • ↑` network indicator uses `xamut/tmux-network-bandwidth`,
replacing the Linux-only `tmux-net-speed`. Its package set includes
`coreutils` on macOS, and `gawk` and `net-tools` on Debian.

It sums every interface, so VPN and VM-bridge traffic is included.

## Who owns what

| Layer | Responsibility |
| --- | --- |
| Chezmoi | component declarations, templates, configuration, and selected externals |
| Agent skill store | one immutable canonical copy with per-skill harness links |
| Package installer | general-purpose CLI tools that should work outside Neovim |
| Mason | Neovim language servers and editor-only executables |
| Lazy | Neovim plugins |

The package installer owns shell-visible markdownlint-cli2, ShellCheck,
yamllint, and Luacheck. Mason owns TFLint, the configured language servers,
and editor-only Gitleaks.

Startup installs missing Mason packages. Package mode previews individual Mason
packages, Lazy plugins, and Treesitter parsers, then applies only approved
version or revision changes. Their revision state remains local and does not
dirty the dotfiles repository. See [Neovim tooling](neovim.md) for the full split.

## What lives where

| Path in repo | Target on host | Notes |
| --- | --- | --- |
| `home/dot_zshrc` | `~/.zshrc` | real file |
| `home/dot_zshenv.tmpl` | `~/.zshenv` | rendered template; exports `DOTFILES_WORKTREES_DIR` and `DOTFILES_AGENTS_DIR` as literal paths |
| `home/dot_zsh/aliases` | `~/.zsh/aliases` | real file |
| `home/dot_zsh/bin/executable_*` | `~/.zsh/bin/*` | exec bit preserved |
| `home/dot_zsh/custom/functions/*.zsh` | `~/.zsh/custom/functions/*.zsh` | |
| `home/dot_zsh/custom/themes/gud.zsh-theme` | `~/.zsh/custom/themes/gud.zsh-theme` | default custom prompt; override with `data.zshTheme` |
| `home/dot_zsh/theme.zsh.tmpl` | `~/.zsh/theme.zsh` | resolves an Oh My Zsh theme name or readable theme path, with Gud fallback |
| `home/dot_tmux.conf` | `~/.tmux.conf` | real file; sources `notify.conf` (notify config moved to `notify.yaml`) |
| `home/dot_tmux/conf.d/*.conf` | `~/.tmux/conf.d/*.conf` | incl. `notify.conf` (status-bar flag + focus-clear) |
| `home/dot_config/notify/sounds/*.mp3` | `~/.config/notify/sounds/*.mp3` | notification audio files |
| `home/dot_config/notify/notify.yaml.tmpl` | `~/.config/notify/notify.yaml` | notify behavior plus colors rendered from the selected palette; gated on every notify consumer |
| `home/dot_config/notify/lib.sh` | `~/.config/notify/lib.sh` | shared `notify_fire`/`notify_clear`/`notify_play` + yq reader (array-free POSIX) |
| `home/dot_config/notify/executable_clear-pane.sh` | `~/.config/notify/clear-pane.sh` | clears one flagged pane from tmux keyboard and mouse bindings |
| `home/dot_claude/hooks/notify-tmux.sh` | `~/.claude/hooks/notify-tmux.sh` | Claude `Stop`/`Notification`/`PreToolUse:AskUserQuestion` hook; gated on `ai > claude_hooks` |
| `home/dot_claude/hooks/notify-clear.sh` | `~/.claude/hooks/notify-clear.sh` | Claude `UserPromptSubmit` hook (clears); gated on `ai > claude_hooks` |
| `home/dot_claude/modify_settings.json.tmpl` | `~/.claude/settings.json` (merge) | chezmoi `modify_` template: injects the notify hooks under `ai > claude_hooks` and asserts the `statusLine` command under `ai > statusline`, preserving your other settings |
| `home/dot_codex/hooks/notify-tmux.sh` | `~/.codex/hooks/notify-tmux.sh` | Codex `agent-turn-complete` notify hook (color+sound); gated on `ai > codex_hooks` |
| `home/dot_codex/modify_private_config.toml.tmpl` | `~/.codex/config.toml` (merge) | chezmoi `modify_` template: injects `notify` + `tui.notifications` under `ai > codex_hooks` and `tui.status_line` + `tui.theme` + `tui.status_line_use_colors` under `ai > statusline`, folded into a single `[tui]` table; preserves Codex's `[projects.*]` tables, keeps mode 600 |
| `home/dot_claude/executable_statusline-command.sh` | `~/.claude/statusline-command.sh` | Claude statusline renderer; gated on `ai > statusline` |
| `home/dot_claude/executable_statusline-tokens.py` | `~/.claude/statusline-tokens.py` | detached updater that walks the transcript + subagents for a token total; gated on `ai > statusline` |
| `home/dot_config/statusline/palette.sh.tmpl` | `~/.config/statusline/palette.sh` | semantic truecolor exports rendered from the selected palette |
| `home/dot_codex/themes/dotfiles.tmTheme.tmpl` | `~/.codex/themes/dotfiles.tmTheme` | selected-palette Codex theme, configured through `tui.theme="dotfiles"` |
| `home/dot_local/share/agent-skills/` | `~/.local/share/agent-skills/` | canonical first-party skills and provenance; exact unslop files arrive through checksummed externals |
| `home/dot_local/bin/executable_prose-check` | `~/.local/bin/prose-check` | report-only prose gate: markdownlint, the unslop-text scanner, Vale with ai-tells, house rules, and voice drift; installs with the shared skills |
| `home/dot_local/share/dotfiles/prose-check/vale.ini` | `~/.local/share/dotfiles/prose-check/vale.ini` | prose-check's Vale config: the reviewed ai-tells rule allowlist; the rules themselves arrive through a checksummed external |
| `home/dot_claude/symlink_skills` | `~/.claude/skills` | compatibility link to `~/.agents/skills`; a guarded pre-apply migration moves legacy unique and synced skills first |
| `home/dot_agents/skills/symlink_*` | `~/.agents/skills/*` | canonical per-skill links for Claude Code, Codex, OpenCode V2, and GitHub Copilot |
| `home/dot_config/opencode/commands/{dotfiles,handoff,unslop}.md` | `~/.config/opencode/commands/{dotfiles,handoff,unslop}.md` | prompt-only routers with no shell blocks |
| `home/dot_config/nvim/init.lua` | `~/.config/nvim/init.lua` | lazy.nvim entrypoint |
| `home/dot_config/nvim/lua/dotfiles_palette.lua.tmpl` | `~/.config/nvim/lua/dotfiles_palette.lua` | selected Neovim plugin, flavor, and colorscheme |
| `home/dot_config/nvim/lua/gitleaks.lua` | `~/.config/nvim/lua/gitleaks.lua` | asynchronous read/save secret warnings; honors project `.gitleaks.toml` |
| `home/dot_config/nvim/lua/statusline.lua` | `~/.config/nvim/lua/statusline.lua` | |
| `home/dot_config/ghostty/themes/dotfiles.conf.tmpl` | `~/.config/ghostty/themes/dotfiles.conf` | selected terminal palette |
| `home/dot_config/iterm2/dotfiles.json.tmpl` | `~/.config/iterm2/dotfiles.json` | two Dynamic Profiles with generated palette colors |
| **Linter configs (base, each at its own path)** | | |
| `home/dot_darglint` | `~/.darglint` | docstring style |
| `home/dot_flake8` | `~/.flake8` | python style; `flake8` alias appends it |
| `home/dot_tflint.hcl` | `~/.tflint.hcl` | terraform lint rules |
| `home/dot_markdownlint.yaml` | `~/.markdownlint.yaml` | markdown rules; nvim-lint points `--config` here |
| `home/dot_config/yamllint/config` | `~/.config/yamllint/config` | yamllint's XDG config path |
| `home/dot_gitconfig` | `~/.gitconfig` | shared Git behavior and credential helpers; gated on `git > config` |
| `home/dot_gitconfig` | `~/.gitconfig` | generic settings only; includes the unmanaged `~/.gitconfig.override` last and sets `user.useConfigOnly` |
| `home/dot_gitignore_global` | `~/.gitignore_global` | global ignore patterns; gated on `git > ignore_global` (on by default) |
| `home/.chezmoi.toml.tmpl` | `~/.config/chezmoi/chezmoi.toml` | prompts for components, palette, and install mode before apply; the Git page's `worktrees` checkbox and the AI page's `workspace` checkbox each open one editor, for `worktreesDir` and `agentsDir`, which are persisted either way |
| `home/.chezmoitemplates/dotfiles-dir` | (shared template) | expands and validates `worktreesDir` and `agentsDir` for the config, `~/.zshenv`, the directory script, and the Plan handoff rules; check mode lets the init editor ask again and refuses text that could not be shown safely |
| `home/.chezmoiignore` | (templated) | ignores an off component's (or sub-feature's) target paths |
| `home/.chezmoiexternal.toml` | (templated externals) | plugins gated by `.components.zsh` / `.components.tmux` |
| `home/.chezmoiscripts/run_before_00-backup.sh` | apply hook | snapshots existing targets before changes |
| `home/.chezmoiscripts/run_after_00-install.sh.tmpl` | apply hook | checks selected packages on every package-mode apply |
| `home/.chezmoiscripts/run_after_02-ensure-dirs.sh.tmpl` | apply hook | creates the worktrees folder, and the agent workspace with its `plans/`, `specs/`, `drafts/`, `scripts/`, `tools/`, `scratch/`, and private `tmp/` folders when an AI sub-feature is selected; never moves or deletes; warns instead of using sudo |
| `home/dot_local/bin/executable_git-wt` | `~/.local/bin/git-wt` | `git wt`: flat `<worktreesDir>/<repo>-<slug>` worktrees; gated on the `git` component |

Repository-only lint policy lives under `config/linters/`: `gitleaks.toml`,
`luacheckrc`, `markdownlint.yaml`, and `stylua.toml`.

Pre-commit passes those paths explicitly. This keeps project validation
separate from similarly named configs installed in a host's home directory.

The runtime token cache at `~/.cache/claude-statusline/` is not managed. The
statusline creates it when needed and tolerates it being wiped.
