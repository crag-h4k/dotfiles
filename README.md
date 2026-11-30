# dotfiles

[![CI](https://github.com/crag-h4k/dotfiles/actions/workflows/ci.yaml/badge.svg?branch=main)](https://github.com/crag-h4k/dotfiles/actions/workflows/ci.yaml) [![Managed by chezmoi](https://img.shields.io/badge/managed%20by-chezmoi-2d3142)](https://chezmoi.io) [![Debian Trixie](https://img.shields.io/badge/Debian%20Trixie-A81D33?logo=debian&logoColor=white)](docs/ci.md) [![macOS](https://img.shields.io/badge/macOS-252525?logo=apple&logoColor=white)](docs/ci.md) [![Gum](https://img.shields.io/badge/picker-Gum-FF69B4)](https://github.com/charmbracelet/gum)

Professionally overengineered, personally unhinged dotfiles for people with
enterprise-level trust issues who think tmux has a spirit and deserves deployment CI.

Gum picks the loadout; headless macOS/Trixie runners make sure nothing shits the bed.

## Table of Contents

- [What this thing does](#what-this-thing-does)
- [Quick start](#quick-start)
- [Who owns what](#who-owns-what)
- [Documentation](#documentation)
- [Related projects](#related-projects)

## What this thing does

Chezmoi wrangles Zsh, Neovim, Ghostty/iTerm2, Claude/Codex hooks, palettes, and tools.

- [tmux notifier](docs/notifications.md)
  - Bespoke and fully customizable
  - tmux's pane color, then chirps, beeps, or cracks a whip to keep focus
    when a long process finishes, something errors, or when Claude/Codex
    needs attention
  - Configure volume, duration, process groupings for different notifications,
    enable/disable settings
- Selectively installs only the components and sub-features selected for a host
- Shares checksum-pinned writing-quality skills across Claude Code,
  CodeCompanion, Codex, OpenCode V2, and GitHub Copilot without duplicating them
- Keeps Ghostty, iTerm2, tmux, Neovim, Claude, and Codex on one shared palette
- Handles the Ghostty > SSH > tmux mouse, clipboard, and scrollback gauntlet
- Gives Neovim modern LSP activation, missing-only startup provisioning,
  package-mode Lazy, Treesitter, and Mason updates, and non-blocking Gitleaks
  warnings
- Plans and deduplicates packages before Homebrew or APT gets to touch anything
- Proves clean, unattended installs on native macOS and Debian Trixie before
  `main` gets the privilege
- Accumulates intentional releases instead of spraying tags after every merge

## Quick start

Install Python for configuration merges and `gum` for the checkbox picker,
then let chezmoi bootstrap the rest:

```sh
# macOS
command -v gum >/dev/null || brew install gum
command -v python3 >/dev/null || brew install python3
sh -c "$(curl -fsLS get.chezmoi.io)" -- init --apply crag-h4k

# Debian Trixie
if ! command -v gum >/dev/null || ! command -v python3 >/dev/null; then
  sudo apt-get update && sudo apt-get install -y gum python3
fi
sh -c "$(curl -fsLS get.chezmoi.io)" -- init --apply crag-h4k
```

Without `gum`, the same choices appear as typed menus. Local terminals and
interactive SSH sessions both work.

The bootstrap:

1. Installs chezmoi and clones the source into
   `~/.local/share/chezmoi/`.
1. Opens the component, sub-feature, palette, and install-mode pickers. A
   `worktrees` checkbox on the Git page and a `workspace` checkbox on the AI page
   each open one editor for where worktrees and the agent workspace live.
1. Shows the deduplicated package plan before anything mutates a package
   manager.
1. Backs up managed files and nearby local state under
   `~/.dotfiles-backup/<timestamp>/`. A pre-existing target whose type conflicts
   with what chezmoi writes (for example a symlinked `~/.config/nvim` where a real
   directory is managed) is *moved* into that snapshot as `<name>.pre-apply` so the
   apply can proceed instead of aborting.
1. Applies the selected configuration and, in package mode, installs the
   approved tools.

Split init from apply if you want to inspect the plan first:

```sh
chezmoi init crag-h4k
chezmoi diff
chezmoi apply
```

For automation, choose the mode explicitly. Package mode also needs the
confirmation override; without it, a headless apply falls back to configs only.

```sh
DOTFILES_INSTALL_MODE=configs \
  chezmoi init --apply --no-tty crag-h4k

DOTFILES_INSTALL_MODE=packages DOTFILES_ASSUME_YES=1 \
  chezmoi init --apply --no-tty crag-h4k
```

For a recurring headless package update, opt into the update trigger too. The
three variables are required together:

```sh
DOTFILES_PACKAGE_UPDATE=1 DOTFILES_INSTALL_MODE=packages \
  DOTFILES_ASSUME_YES=1 chezmoi init --apply --no-tty
```

## Who owns what

| Owner | Responsibility |
| --- | --- |
| Chezmoi | Component declarations, templates, configuration, externals, and host rendering |
| Package installer | General-purpose shell-visible tools from Homebrew, APT, GitHub releases, npm, pip, and LuaRocks |
| Mason | Neovim-only executables and the desired LSP server set |
| Lazy | Neovim plugins on the local machine |

Package mode updates installed Mason packages and Lazy plugins. It does not
reconcile every host to one exact runtime revision. `lazy-lock.json` stays
ignored on purpose, so a normal plugin update does not turn the dotfiles
checkout dirty.

## Documentation

| Guide | Use it for |
| --- | --- |
| [Principles](docs/principles.md) | What belongs here, the defaults it imposes, and how a change gets judged |
| [Components](docs/components.md) | Pickers, sub-features, package mode, and changing a host later |
| [Agent skills](docs/agent-skills.md) | Cross-harness layout, invocation policy, immutable pins, and threat boundaries |
| [Agent guidance](docs/agent-guidance.md) | Repository instructions, maintenance workflows, and recorded decisions |
| [Architecture](docs/architecture.md) | Source-root boundaries, ownership, and rendered paths |
| [Operation](docs/operation.md) | Daily chezmoi work, worktree and agent directories, tmux behavior, statuslines, and removal |
| [Neovim](docs/neovim.md) | Lazy, Mason, LSPs, linters, and local revision state |
| [Gitleaks](docs/gitleaks.md) | Editor warnings, project allowlists, exclusions, and prek enforcement |
| [Notifications](docs/notifications.md) | tmux-native process and Claude/Codex attention cues |
| [Sounds](docs/sounds.md) | Notifier sound provenance, licensing, auditioning, and loudness targets |
| [Palettes](docs/palettes.md) | Shared base16 catalog and authoring workflow |
| [CI](docs/ci.md) | PR metadata, prek, and parallel macOS/Trixie deployments |
| [Releases](docs/releases.md) | Conventional titles, Release Please, SemVer, and deliberate publishing |
| [Contributing](CONTRIBUTING.md) | Branches, worktrees, tests, and squash-merge rules |

## Related projects

The OpenCode toys have their own repos. You can use either plugin without
adopting this entire workstation's personality:

- [opencode-pillbox-statusline](https://github.com/crag-h4k/opencode-pillbox-statusline):
  configurable footer pills for project, Git, model, context, cost, and provider quota.
- [opencode-sidequest](https://github.com/crag-h4k/opencode-sidequest):
  dependency-aware sub-agent runs with a live graph and step conversations in a side panel.

Both are published on npm. Dotfiles follows each package's `latest` tag rather
than pinning a version. OpenCode checks for new versions on startup and every 24
hours, then installs and reloads them on its own.
Follow their READMEs for standalone installation or local development from a checkout.

<!--
command -v gum >/dev/null || { sudo apt-get update && sudo apt-get install -y gum; } && sh -c "$(curl -fsLS get.chezmoi.io)" -- init --apply crag-h4k # trixie oneliner
command -v gum >/dev/null || brew install gum && sh -c "$(curl -fsLS get.chezmoi.io)" -- init --apply crag-h4k # macOS oneliner
-->
