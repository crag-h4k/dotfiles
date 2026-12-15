#!/usr/bin/env bash
# scripts/package-plan.sh
# Build the deduped download plan used by both chezmoi init and install.sh.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source-path=SCRIPTDIR
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

INSTALL_ZSH="${INSTALL_ZSH:-false}"
INSTALL_TMUX="${INSTALL_TMUX:-false}"
INSTALL_NEOVIM="${INSTALL_NEOVIM:-false}"
INSTALL_NOTIFY="${INSTALL_NOTIFY:-false}"
INSTALL_AI_CODECOMPANION="${INSTALL_AI_CODECOMPANION:-false}"
INSTALL_AI_STATUSLINE="${INSTALL_AI_STATUSLINE:-false}"
INSTALL_AI_OPENCODE="${INSTALL_AI_OPENCODE:-false}"
INSTALL_AI_OPENCHAMBER="${INSTALL_AI_OPENCHAMBER:-false}"
INSTALL_AI_COPILOT="${INSTALL_AI_COPILOT:-false}"
INSTALL_AI_OPENVIKING="${INSTALL_AI_OPENVIKING:-false}"
INSTALL_TERMINAL_GHOSTTY="${INSTALL_TERMINAL_GHOSTTY:-false}"
INSTALL_TERMINAL_ITERM2="${INSTALL_TERMINAL_ITERM2:-false}"
install_flags_derive
OPENCODE2_VERSION="${OPENCODE2_VERSION:-latest}"
COPILOT_VERSION="${COPILOT_VERSION:-prerelease}"
PREK_VERSION="${PREK_VERSION:-0.5.4}"
OPENVIKING_VERSION="${OPENVIKING_VERSION:-0.5.8}"
_plan_mode="${1:---records}"
_status_result=planned
_brew_inventory_loaded=0
_brew_inventory_failed=0
_brew_outdated_failed=0
_brew_formulae=$'\n'
_brew_casks=$'\n'
_brew_outdated_loaded=0
_brew_outdated_formulae=$'\n'
_brew_outdated_casks=$'\n'
_apt_upgradable_loaded=0
_apt_upgradable=$'\n'
_npm_local_loaded=0
_npm_local_installed=$'\n'
_npm_local_outdated=$'\n'
_npm_opencode_loaded=0
_npm_opencode_installed=$'\n'
_npm_opencode_outdated=$'\n'

_refresh() {
    case "$(_plan_os)" in
        macos)
            require_cmd brew
            brew update
            ;;
        debian)
            require_cmd sudo
            sudo apt-get update
            ;;
        *)
            printf 'package-plan: unsupported platform\n' >&2
            return 1
            ;;
    esac
}

_plan_approved() {
    case "${DOTFILES_PLAN_APPROVED:-}" in
        1|true|TRUE|yes|YES|y|Y) return 0 ;;
        *) return 1 ;;
    esac
}

_version_policy() {
    if [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-.+][0-9A-Za-z.-]+)?$ ]]; then
        printf 'pinned:%s\n' "$1"
    else
        printf 'floating\n'
    fi
}

_plan_os() {
    if [[ -n "${DOTFILES_PLAN_OS:-}" ]]; then
        printf '%s\n' "$DOTFILES_PLAN_OS"
        return
    fi
    case "$(uname -s)" in
        Darwin) printf 'macos\n' ;;
        Linux)
            command -v apt-get >/dev/null 2>&1 && printf 'debian\n' || printf 'unsupported\n'
            ;;
        *) printf 'unsupported\n' ;;
    esac
}

_load_brew_inventory() {
    local output
    [[ "$_brew_inventory_loaded" -eq 1 ]] && return 0
    _brew_inventory_loaded=1
    _plan_approved || return 0
    command -v brew >/dev/null 2>&1 || return 0

    output=$(brew list --formula 2>/dev/null) || _brew_inventory_failed=1
    _brew_formulae=$'\n'"$output"$'\n'
    output=$(brew list --cask 2>/dev/null) || _brew_inventory_failed=1
    _brew_casks=$'\n'"$output"$'\n'
}

# Outdated inventories for the "needs update" tier. Loaded once, and only when a
# package is actually installed (so a fresh machine with nothing installed never
# pays for them). brew outdated is a local metadata check, not a network fetch.
_load_brew_outdated() {
    local output
    [[ "$_brew_outdated_loaded" -eq 1 ]] && return 0
    _brew_outdated_loaded=1
    _plan_approved || return 0
    command -v brew >/dev/null 2>&1 || return 0
    output=$(brew outdated --formula --quiet 2>/dev/null) || _brew_outdated_failed=1
    _brew_outdated_formulae=$'\n'"$output"$'\n'
    output=$(brew outdated --cask --quiet 2>/dev/null) || _brew_outdated_failed=1
    _brew_outdated_casks=$'\n'"$output"$'\n'
}

_load_apt_upgradable() {
    local output
    [[ "$_apt_upgradable_loaded" -eq 1 ]] && return 0
    _apt_upgradable_loaded=1
    _plan_approved || return 0
    command -v apt >/dev/null 2>&1 || return 0
    # apt list --upgradable prints "name/repo version ..."; keep the name.
    output=$(apt list --upgradable 2>/dev/null | sed -n 's|^\([^/][^/]*\)/.*|\1|p' || true)
    _apt_upgradable=$'\n'"$output"$'\n'
}

# Load one npm prefix at a time. `npm list` and `npm outdated` each operate on
# every selected global package in the prefix, avoiding one registry request per
# package in the displayed plan. npm exits 1 when updates exist, so retain its
# JSON output instead of treating that status as a planner failure.
_load_npm_inventory() {
    local prefix="$1" kind loaded_var installed_var outdated_var output names
    if [[ "$prefix" == "$HOME/.local/share/opencode2" ]]; then
        kind=opencode
    else
        kind=local
    fi
    loaded_var="_npm_${kind}_loaded"
    installed_var="_npm_${kind}_installed"
    outdated_var="_npm_${kind}_outdated"
    [[ "${!loaded_var}" -eq 1 ]] && return 0
    printf -v "$loaded_var" '%s' 1
    _plan_approved || return 0
    command -v npm >/dev/null 2>&1 || return 0

    output=$(npm list -g --depth=0 --parseable --prefix "$prefix" 2>/dev/null || true)
    names=$(printf '%s\n' "$output" | sed -n 's#^.*/node_modules/##p')
    printf -v "$installed_var" '%s' $'\n'"$names"$'\n'

    output=$(npm outdated -g --json --prefix "$prefix" 2>/dev/null || true)
    names=$(printf '%s' "$output" | node -e '
let input = ""
process.stdin.setEncoding("utf8")
process.stdin.on("data", (chunk) => { input += chunk })
process.stdin.on("end", () => {
  try { console.log(Object.keys(JSON.parse(input)).join("\n")) } catch {}
})
' 2>/dev/null || true)
    printf -v "$outdated_var" '%s' $'\n'"$names"$'\n'
}

_npm_member() {
    local name="$1" inventory="$2"
    [[ "$inventory" == *$'\n'"$name"$'\n'* ]]
}

# Membership test against a newline-delimited brew inventory, alias-aware: a
# digit-suffixed alias (python3) also matches its versioned formula (python@3.x),
# which is the name `brew list` and `brew outdated` actually report.
_brew_member() {
    local lookup="$1" inv="$2" stem
    [[ "$inv" == *$'\n'"$lookup"$'\n'* ]] && return 0
    if [[ "$lookup" == *[0-9] ]]; then
        stem="${lookup%%[0-9]*}"
        [[ "$inv" == *$'\n'"$stem"@* ]] && return 0
    fi
    return 1
}

_brew_outdated_member() {
    local lookup="$1" inv="$2" formula
    [[ "$inv" == *$'\n'"$lookup"$'\n'* ]] && return 0
    [[ "$lookup" == *[0-9] ]] || return 1
    formula=$(brew --prefix "$lookup" 2>/dev/null) || return 1
    formula=${formula##*/}
    [[ "$inv" == *$'\n'"$formula"$'\n'* ]]
}

_status() {
    local source="$1" name="$2" probe="${3:-}" policy="${4:-floating}"
    local lookup="${name##*/}"
    _status_result=planned
    if [[ "${DOTFILES_PLAN_ASSUME_MISSING:-0}" == 1 ]]; then
        [[ "$policy" == remove ]] && _status_result=absent
        return 0
    fi
    [[ "$_plan_mode" == --names ]] && return 0
    if [[ "$source" == npm && "$policy" == remove ]]; then
        if [[ -e "$HOME/.local/lib/node_modules/$name/package.json" ]]; then
            _status_result=remove
        else
            _status_result=absent
        fi
        return 0
    fi
    if [[ "$_plan_mode" == --resolved ]]; then
        case "$source" in
            apt|npm|github-release|pip|luarocks|uv-tool) return 0 ;;
        esac
    fi
    case "$source" in
        brew-formula)
            if _plan_approved; then
                _load_brew_inventory
                if _brew_member "$lookup" "$_brew_formulae"; then
                    _status_result=installed
                    _load_brew_outdated
                    _brew_outdated_member "$lookup" "$_brew_outdated_formulae" && _status_result=update
                fi
            fi
            ;;
        brew-cask)
            if _plan_approved; then
                _load_brew_inventory
                if _brew_member "$lookup" "$_brew_casks"; then
                    _status_result=installed
                    _load_brew_outdated
                    _brew_member "$lookup" "$_brew_outdated_casks" && _status_result=update
                elif [[ "$name" == ghostty && -d /Applications/Ghostty.app ]]; then
                    _status_result=installed
                fi
            elif [[ "$name" == ghostty && -d /Applications/Ghostty.app ]]; then
                _status_result=installed
            fi
            ;;
        apt)
            if _plan_approved && command -v dpkg-query >/dev/null 2>&1 &&
                [[ "$(dpkg-query -W -f='${Status}' "$name" 2>/dev/null || true)" == "install ok installed" ]]; then
                _status_result=installed
                _load_apt_upgradable
                [[ "$_apt_upgradable" == *$'\n'"$name"$'\n'* ]] && _status_result=update
            fi
            ;;
        github-release)
            command -v "$probe" >/dev/null 2>&1 && _status_result=installed
            ;;
        npm)
            if [[ "$name" == "@openchamber/web" ]]; then
                [[ ! -x "$HOME/.local/share/openchamber-web/current/bin/openchamber" ]] || _status_result=installed
                return 0
            fi
            local npm_prefix="$HOME/.local"
            [[ "$name" == "@opencode/cli" ]] && npm_prefix="$HOME/.local/share/opencode2"
            if _plan_approved; then
                _load_npm_inventory "$npm_prefix"
                local npm_kind=local npm_installed npm_outdated npm_installed_var npm_outdated_var
                [[ "$npm_prefix" == "$HOME/.local/share/opencode2" ]] && npm_kind=opencode
                npm_installed_var="_npm_${npm_kind}_installed"
                npm_outdated_var="_npm_${npm_kind}_outdated"
                npm_installed="${!npm_installed_var}"
                npm_outdated="${!npm_outdated_var}"
                if _npm_member "$name" "$npm_installed"; then
                    _status_result=installed
                    _npm_member "$name" "$npm_outdated" && _status_result=update
                fi
            fi
            ;;
        pip)
            if _plan_approved && [[ -x "$HOME/.local/share/nvim-venv/bin/python" ]] &&
                "$HOME/.local/share/nvim-venv/bin/python" -m pip show "$name" >/dev/null 2>&1; then
                _status_result=installed
            fi
            ;;
        luarocks)
            local -a rock_args=(--tree "$HOME/.luarocks")
            [[ "$(_plan_os)" != macos ]] || rock_args+=(--lua-version=5.4)
            if _plan_approved; then
                if command -v luarocks >/dev/null 2>&1 && luarocks "${rock_args[@]}" show "$name" >/dev/null 2>&1; then
                    _status_result=installed
                fi
            elif [[ -x "$HOME/.luarocks/bin/$probe" ]]; then
                _status_result=installed
            fi
            ;;
        npm-runtime)
            [[ -d "$probe" ]] && _status_result=installed
            ;;
        astral-uv)
            command -v "$probe" >/dev/null 2>&1 && _status_result=installed
            ;;
        uv-tool)
            if command -v "$probe" >/dev/null 2>&1; then
                local want="${policy#pinned:}" have
                have=$("$probe" --version 2>/dev/null | awk '{print $2}')
                [[ "$have" == "$want" ]] && _status_result=installed
            fi
            if [[ "$name" == openviking && -x "$probe" ]]; then
                local have
                have=$("$probe" -c 'import importlib.metadata, openviking, openviking_sdk, litellm; print(importlib.metadata.version("openviking"))' 2>/dev/null || true)
                [[ "$have" != "${policy#pinned:}" ]] || _status_result=installed
            fi
            ;;
        git-external|git-runtime)
            [[ -e "$probe" ]] && _status_result=installed
            ;;
        neovim-plugin)
            [[ -d "$probe" ]] && _status_result=installed
            ;;
        treesitter-parsers|mason-packages)
            [[ -d "$probe" ]] && _status_result=installed
            ;;
    esac
    # Fallback: a tool is often installed by a method the source-specific probe
    # above cannot see - system python3 or a brew formula whose name differs from
    # its binary. LuaRocks uses the account tree above.
    # If its command is on PATH, it is installed. $probe is the binary for CLI
    # tools; for the path/library probes (git externals, pip modules) command -v
    # simply returns false, so this adds no false positives.
    if [[ "$_status_result" == planned ]]; then
        case "$source" in
            luarocks) ;;
            brew-formula|brew-cask|apt|npm|pip)
                _plan_approved || { command -v "$probe" >/dev/null 2>&1 && _status_result=installed; }
                ;;
            *) command -v "$probe" >/dev/null 2>&1 && _status_result=installed ;;
        esac
    fi
    if [[ "$policy" == remove ]]; then
        case "$_status_result" in
            installed|update) _status_result=remove ;;
            *) _status_result=absent ;;
        esac
    fi
    # _status communicates only through $_status_result; its exit code is
    # meaningless. Return 0 explicitly: otherwise a not-installed probe leaves the
    # final `[[ ... ]] && ...` short-circuiting to 1, and under `set -e` that aborts
    # _build at the first uninstalled package (e.g. on a fresh machine where git is
    # not yet installed) - which would take confirm-install's plan capture with it.
    return 0
}

_records=()
_seen=()

_add() {
    local source="$1" name="$2" origin="$3" probe="${4:-$2}" policy="${5:-floating}"
    local key="$source:$name" existing
    if (( ${#_seen[@]} > 0 )); then
        for existing in "${_seen[@]}"; do
            [[ "$existing" == "$key" ]] && return 0
        done
    fi
    _seen+=("$key")
    _status "$source" "$name" "$probe" "$policy"
    _records+=("$source"$'\t'"$name"$'\t'"$_status_result"$'\t'"$policy"$'\t'"$origin"$'\t'"$probe")
}

_build() {
    local os
    os=$(_plan_os)
    case "$os" in
        macos)
            _add brew-formula git "Homebrew core"
            _add brew-formula curl "Homebrew core"
            _add brew-formula gum "Homebrew core"
            _add brew-formula chezmoi "Homebrew core"
            _add brew-formula prek "Homebrew core"
            _add brew-formula lazygit "Homebrew core"
            if [[ "$INSTALL_ZSH" == true ]]; then
                _add brew-formula zsh "Homebrew core"
                _add brew-formula gh "Homebrew core"
                _add brew-formula zoxide "Homebrew core"
                _add brew-formula gnupg "Homebrew core"
                _add brew-formula fzf "Homebrew core"
                # git-delta: formula is git-delta, binary is delta.
                _add brew-formula git-delta "Homebrew core" delta
            fi
            if [[ "$INSTALL_TMUX" == true ]]; then
                _add brew-formula tmux "Homebrew core"
                _add brew-formula reattach-to-user-namespace "Homebrew core"
                # coreutils provides numfmt, used by the tmux-network-bandwidth
                # widget's format_speed. No gawk: the plugin's macOS path is POSIX
                # awk (system awk); only its Linux path needs gawk (3-arg match).
                _add brew-formula coreutils "Homebrew core"
            fi
            if [[ "$INSTALL_NEOVIM" == true ]]; then
                # tree-sitter is the C library; tree-sitter-cli is the parser
                # generator binary (`tree-sitter`) that nvim-treesitter's main
                # branch needs to build parsers. Homebrew split them, so both are
                # required on macOS (Debian gets the CLI via github-release below).
                # No cmake/llvm here: `tree-sitter build` compiles parsers with cc
                # (Apple CLT clang) directly, verified on macOS and Debian.
                for pkg in go lua@5.4 luarocks markdownlint-cli2 neovim node python3 shellcheck tenv tree-sitter tree-sitter-cli yamllint; do
                    _add brew-formula "$pkg" "Homebrew core"
                done
                _add brew-formula terraform-linters/tap/tflint "Legacy standalone TFLint removal" tflint remove
                # prettierd has no Homebrew formula; install-neovim.sh installs it
                # via npm on both platforms (conform.nvim formatter for json/yaml).
                _add npm @fsouza/prettierd "https://www.npmjs.com/package/@fsouza/prettierd" prettierd
            fi
            [[ "$INSTALL_NOTIFY" == true ]] && _add brew-formula yq "Homebrew core"
            if [[ "$INSTALL_AI_STATUSLINE" == true ]]; then
                _add brew-formula jq "Homebrew core"
                _add brew-formula python3 "Homebrew core"
            fi
            writing_tools_selected && _add brew-formula vale "Homebrew core"
            [[ "$INSTALL_TERMINAL_GHOSTTY" == true ]] && _add brew-cask ghostty "Homebrew cask"
            [[ "$INSTALL_TERMINAL_ITERM2" == true ]] && _add brew-cask iterm2 "Homebrew cask"
            _add brew-formula pre-commit "Legacy hook runner removal" pre-commit remove
            ;;
        debian)
            for pkg in git curl ca-certificates gnupg gum lazygit; do
                _add apt "$pkg" "Debian apt repository"
            done
            if [[ "$INSTALL_ZSH" == true ]]; then
                for pkg in zsh gnupg command-not-found; do
                    _add apt "$pkg" "Debian apt repository"
                done
                # dns-sniff (~/.zsh/bin/dns-sniff) deps: tcpdump is its capture
                # engine; python3 is its interpreter. Both are built-in on macOS
                # but not installed by default on Debian.
                _add apt tcpdump "Debian apt repository"
                _add apt python3 "Debian apt repository"
                _add apt gh "GitHub CLI apt repository"
                # zoxide and fzf ship in Debian main.
                _add apt zoxide "Debian apt repository"
                _add apt fzf "Debian apt repository"
                # git-delta: in Debian main (trixie ships 0.18.2). apt package is
                # git-delta, binary is delta.
                _add apt git-delta "Debian apt repository" delta
            fi
            if [[ "$INSTALL_TMUX" == true ]]; then
                for pkg in tmux xclip wl-clipboard mpg123 gawk net-tools; do
                    _add apt "$pkg" "Debian apt repository"
                done
            fi
            if [[ "$INSTALL_NEOVIM" == true ]]; then
                for pkg in build-essential golang jq luarocks python3 python3-pip python3-venv shellcheck unzip yamllint; do
                    _add apt "$pkg" "Debian apt repository"
                done
                _add apt nodejs "NodeSource Node.js 24 apt repository"
                # Neovim ships as one checksum-verified upstream tree so its
                # binary, runtime, and libraries switch as a unit.
                _add github-release neovim "https://github.com/neovim/neovim/releases" nvim
                _add github-release tenv "https://github.com/tofuutils/tenv/releases" tenv
                _add github-release terraform "https://releases.hashicorp.com/terraform/" terraform
                _add github-release tree-sitter-cli "https://github.com/tree-sitter/tree-sitter/releases" tree-sitter pinned:v0.26.11
                _add npm markdownlint-cli2 "https://www.npmjs.com/package/markdownlint-cli2"
                _add npm @fsouza/prettierd "https://www.npmjs.com/package/@fsouza/prettierd" prettierd
            fi
            [[ "$INSTALL_NOTIFY" == true ]] && _add github-release yq "https://github.com/mikefarah/yq/releases" yq
            _add astral-uv uv "https://astral.sh/uv" uv managed
            _add uv-tool prek "Astral uv tool" prek "pinned:$PREK_VERSION"
            if [[ "$INSTALL_AI_STATUSLINE" == true ]]; then
                _add apt jq "Debian apt repository"
                _add apt python3 "Debian apt repository"
            fi
            # Trixie does not package Vale; prose-check uses the upstream release.
            writing_tools_selected && _add github-release vale "https://github.com/vale-cli/vale/releases" vale
            # ghostty is not in Debian main and is no longer auto-installed on
            # Debian (see docs/components.md). The managed config still applies;
            # the binary is a documented manual install.
            ;;
        *)
            printf 'package-plan: unsupported platform\n' >&2
            return 1
            ;;
    esac

    if [[ "$INSTALL_NEOVIM" == true ]]; then
        _add pip pynvim "https://pypi.org/project/pynvim"
        _add luarocks luacheck "https://luarocks.org/modules/mpeterv/luacheck"
        _add neovim-plugin "lazy.nvim plugin set" "GitHub repositories declared in ~/.config/nvim/init.lua" "$HOME/.local/share/nvim/lazy"
        _add treesitter-parsers "installed parser set" "nvim-treesitter parser manifest" "$HOME/.local/share/nvim/site/parser"
        _add mason-packages "installed Mason package set" "mason-registry" "$HOME/.local/share/nvim/mason/packages"
    fi
    # Node/npm runtime. Needed by Neovim AND by every Node-dependent AI feature:
    # OpenCode V2 and Copilot install as npm globals, and CodeCompanion
    # pulls the claude-agent-acp npm bridge. The neovim block above plans it inside
    # the OS case; plan it here too, gated on ANY of those, so a Node-dependent AI
    # feature selected WITHOUT neovim still gets a runtime instead of the installer
    # finding no npm and soft-failing silently. _add dedups by source:name, so this
    # is a no-op when neovim already planned it. install.sh uses the same shared
    # predicate when deciding whether a Debian host needs the NodeSource repo.
    if node_runtime_selected; then
        case "$os" in
            macos)  _add brew-formula node "Homebrew core" ;;
            debian) _add apt nodejs "NodeSource Node.js 24 apt repository" ;;
        esac
    fi
    [[ "$INSTALL_AI_CODECOMPANION" == true ]] &&
        _add npm @agentclientprotocol/claude-agent-acp "https://www.npmjs.com/package/@agentclientprotocol/claude-agent-acp" claude-agent-acp
    # OpenCode V2: @opencode/cli is isolated under ~/.local/share/opencode2;
    # chezmoi manages the ~/.local/bin/opencode2 wrapper. Its runtime helper
    # derives the matching local plugin SDK from the installed CLI version.
    if [[ "$INSTALL_AI_OPENCODE" == true ]]; then
        _add npm @opencode/cli "https://www.npmjs.com/package/@opencode/cli" opencode2 "$(_version_policy "$OPENCODE2_VERSION")"
    fi
    if [[ "$INSTALL_AI_OPENCHAMBER" == true ]]; then
        _add npm @openchamber/web "https://www.npmjs.com/package/@openchamber/web" openchamber
    fi
    # GitHub Copilot CLI: @github/copilot npm package into the ~/.local prefix
    # (scripts/install-copilot.sh), cross-platform, so it sits outside the OS case
    # like the other npm globals. npm is the only channel (no Homebrew/apt).
    [[ "$INSTALL_AI_COPILOT" == true ]] &&
        _add npm @github/copilot "https://www.npmjs.com/package/@github/copilot" copilot "$(_version_policy "$COPILOT_VERSION")"
    # SSH MCP is no longer managed; an earlier install is removed under this run's approval.
    _add npm ssh-mcp "Legacy SSH MCP removal" ssh-mcp remove
    [[ "$INSTALL_AI_CAVEMAN" == true ]] &&
        _add npm @caveman-ai/cli "https://www.npmjs.com/package/@caveman-ai/cli (includes signed bin-v2.1.0 runtime)" caveman pinned:2.1.0

    if [[ "$INSTALL_AI_OPENVIKING" == true ]]; then
        case "$os" in
            macos)
                _add brew-formula uv "OpenViking Python environment"
                _add brew-formula python3 "OpenViking Python runtime"
                ;;
            debian) _add apt python3 "OpenViking Python runtime" ;;
        esac
        local openviking_root
        openviking_root=$(openviking_install_root)
        _add uv-tool openviking "https://pypi.org/project/openviking/" \
            "$openviking_root/current/bin/python" "pinned:$OPENVIKING_VERSION"
    fi

    if [[ "$INSTALL_ZSH" == true ]]; then
        _add git-external ohmyzsh/ohmyzsh "https://github.com/ohmyzsh/ohmyzsh.git" "$HOME/.zsh/ohmyzsh"
        _add git-external zsh-users/zsh-autosuggestions "https://github.com/zsh-users/zsh-autosuggestions.git" "$HOME/.zsh/custom/plugins/zsh-autosuggestions"
        _add git-external zsh-users/zsh-syntax-highlighting "https://github.com/zsh-users/zsh-syntax-highlighting.git" "$HOME/.zsh/custom/plugins/zsh-syntax-highlighting"
        _add git-external zsh-users/zsh-completions "https://github.com/zsh-users/zsh-completions.git" "$HOME/.zsh/custom/plugins/zsh-completions"
    fi
    if [[ "$INSTALL_TMUX" == true ]]; then
        _add git-runtime tmux-plugins/tpm "https://github.com/tmux-plugins/tpm.git" "$HOME/.tmux/plugins/tpm"
        _add git-runtime tmux-plugins/tmux-sensible "https://github.com/tmux-plugins/tmux-sensible.git" "$HOME/.tmux/plugins/tmux-sensible"
        _add git-runtime tmux-plugins/tmux-yank "https://github.com/tmux-plugins/tmux-yank.git" "$HOME/.tmux/plugins/tmux-yank"
        _add git-runtime tmux-plugins/tmux-cpu "https://github.com/tmux-plugins/tmux-cpu.git" "$HOME/.tmux/plugins/tmux-cpu"
        _add git-runtime xamut/tmux-network-bandwidth "https://github.com/xamut/tmux-network-bandwidth.git" "$HOME/.tmux/plugins/tmux-network-bandwidth"
        _add git-runtime tmux-plugins/tmux-resurrect "https://github.com/tmux-plugins/tmux-resurrect.git" "$HOME/.tmux/plugins/tmux-resurrect"
    fi
}

# Status-first plan: pending installs and updates appear first, while current
# records stay in the saved plan but out of the display. Colored by status when
# the output lands on a terminal (or DOTFILES_PLAN_COLOR is set); honors NO_COLOR.
_display() {
    local tier wanted source name status policy origin probe record n label tcolor current candidate reason all_current=true
    local c_new c_upd c_old c_hdr c_rst
    if [[ ( -t 1 || -n "${DOTFILES_PLAN_COLOR:-}" ) && -z "${NO_COLOR:-}" ]]; then
        c_new=$'\033[32m'; c_upd=$'\033[33m'; c_old=$'\033[2m'
        c_hdr=$'\033[1m'; c_rst=$'\033[0m'
    else
        c_new=""; c_upd=""; c_old=""; c_hdr=""; c_rst=""
    fi
    for record in "${_records[@]}"; do
        IFS=$'\t' read -r source name status policy origin probe current candidate reason <<< "$record"
        [[ "$status" == installed || "$status" == absent ]] || all_current=false
    done
    if [[ "$all_current" == true ]]; then
        printf '%sEverything is up to date.%s\n' "$c_new" "$c_rst"
        return 0
    fi
    printf '%sInstall plan%s\n' "$c_hdr" "$c_rst"
        for tier in remove planned update check blocked; do
        n=0
        for record in "${_records[@]}"; do
            IFS=$'\t' read -r source name status policy origin probe current candidate reason <<< "$record"
            [[ "$status" == "$tier" ]] && n=$((n + 1))
        done
        [[ "$n" -eq 0 ]] && continue
        case "$tier" in
            remove)    label="To remove"  ; tcolor="$c_upd" ;;
            planned)   label="To install" ; tcolor="$c_new" ;;
            update)    label="To update"  ; tcolor="$c_upd" ;;
            installed) label="Installed"  ; tcolor="$c_old" ;;
            check)     label="To check"   ; tcolor="$c_upd" ;;
            blocked)   label="Could not check" ; tcolor="$c_upd" ;;
        esac
        printf '\n%s%s (%d)%s\n' "$c_hdr" "$label" "$n" "$c_rst"
        # Cluster by source within the tier, following the install order.
        for wanted in brew-formula brew-cask apt github-release astral-uv uv-tool npm npm-runtime pip luarocks neovim-plugin treesitter-parsers mason-packages git-runtime git-external; do
            for record in "${_records[@]}"; do
                IFS=$'\t' read -r source name status policy origin probe current candidate reason <<< "$record"
                [[ "$source" == "$wanted" && "$status" == "$tier" ]] || continue
                printf '  %s%s [%s] - %s%s\n' "$tcolor" "$name" "$policy" "$origin" "$c_rst"
                if [[ -n "${reason:-}" && "$reason" != - ]]; then
                    printf '    %s -> %s (%s)\n' "${current:--}" "${candidate:--}" "$reason"
                fi
                if [[ "$source" == uv-tool && "$name" == openviking ]]; then
                    printf '    Existing state will be backed up; a running managed service will be restarted.\n'
                fi
            done
        done
    done
}

_names() {
    local wanted="$1" source name status policy origin probe record current candidate reason
    for record in "${_records[@]}"; do
        IFS=$'\t' read -r source name status policy origin probe current candidate reason <<< "$record"
        [[ "$source" == "$wanted" ]] && printf '%s\n' "$name"
    done
    # Return 0 explicitly: the final loop iteration's `[[ ... ]] && printf` leaves
    # $? at 1 whenever the last record isn't $wanted (e.g. trailing git-externals),
    # which would surface as a spurious non-zero exit to a `set -e` caller.
    return 0
}

if [[ "$_plan_mode" == --display-file ]]; then
    [[ -r "${2:-}" ]] || { printf 'package-plan: unreadable plan\n' >&2; exit 2; }
    while IFS= read -r record; do _records+=("$record"); done <"$2"
    _display
    exit
fi
_build
case "$_plan_mode" in
    --resolved)
        # shellcheck source-path=SCRIPTDIR
        # shellcheck source=package-resolve.sh
        source "$SCRIPT_DIR/package-resolve.sh"
        _resolve_records
        printf '%s\n' "${_records[@]}"
        ;;
    # `|| true`: _display's status is whatever its final loop / `[[ ... ]]`
    # membership test happened to return (a no-match returns 1), which is
    # accidental, not an error. Normalize it so a caller capturing the plan under
    # `set -e` - confirm-install.sh does `plan=$(... --display)` - does not abort
    # on that stray non-zero.
    --refresh) _refresh ;;
    --display) _display || true ;;
    --records) printf '%s\n' "${_records[@]}" ;;
    --names)
        [[ -n "${2:-}" ]] || { printf 'package-plan: --names requires a source\n' >&2; exit 2; }
        _names "$2"
        ;;
    *) printf 'usage: package-plan.sh --refresh | --display | --records | --resolved | --display-file FILE | --names SOURCE\n' >&2; exit 2 ;;
esac
