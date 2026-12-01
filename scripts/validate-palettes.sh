#!/usr/bin/env bash
# scripts/validate-palettes.sh
# Render every palette consumer and validate its native file format.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE_DIR="$REPO_DIR/home"
TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT

# Read the scheme ids from the catalog so new schemes are covered automatically.
# ids have no spaces, so word-splitting the yq output is safe (and bash-3.2 ok).
for palette in $(yq '.paletteOrder[]' "$SOURCE_DIR/.chezmoidata/palettes.yaml"); do
    cfg="$TMP_DIR/$palette.toml"
    printf '[data]\npalette = "%s"\nzshTheme = "gud"\n' "$palette" > "$cfg"

    render() {
        # --source pins the repo under test as the chezmoi source directory, so
        # home/.chezmoidata/palettes.yaml loads regardless of machine or CI runner.
        # Without it, chezmoi falls back to its default source dir
        # (~/.local/share/chezmoi), which only happens to be this repo on a
        # dev machine that has it checked out there - a bare CI runner has no
        # such directory, so .palettes is silently absent from the template data.
        chezmoi execute-template --source "$REPO_DIR" --config "$cfg" < "$SOURCE_DIR/$1"
    }

    render dot_config/ghostty/themes/dotfiles.conf.tmpl > "$TMP_DIR/ghostty.conf"
    [[ "$(grep -c '^palette = ' "$TMP_DIR/ghostty.conf")" -eq 16 ]]
    grep -q '^background = #[0-9a-fA-F]\{6\}$' "$TMP_DIR/ghostty.conf"

    render dot_config/notify/notify.yaml.tmpl > "$TMP_DIR/notify.yaml"
    yq '.' "$TMP_DIR/notify.yaml" >/dev/null

    # The OpenCode V2 theme is a native V2 document (no V1 "theme" key) and keeps
    # its backgrounds transparent so terminal opacity shows through.
    # tests/test_opencode_theme.py checks its resolved colors against the palette.
    render dot_config/opencode/themes/gud-lucent.json.tmpl > "$TMP_DIR/opencode-gud-lucent.json"
    jq -e '(has("theme") | not) and .base.syntax.keyword and (.dark // .light).hue.neutral
      and (.base.background.base == "transparent")
      and (.base.background.raised.base == "transparent")' "$TMP_DIR/opencode-gud-lucent.json" >/dev/null

    red=$(PALETTE="$palette" yq -r '.palettes[strenv(PALETTE)].colors.red' "$SOURCE_DIR/.chezmoidata/palettes.yaml")
    render dot_config/opencode/agents/auto.md.tmpl > "$TMP_DIR/opencode-auto-agent.md"
    grep -q '^mode: primary$' "$TMP_DIR/opencode-auto-agent.md"
    grep -Fq "color: \"$red\"" "$TMP_DIR/opencode-auto-agent.md"

    orange=$(PALETTE="$palette" yq -r '.palettes[strenv(PALETTE)].colors.orange' "$SOURCE_DIR/.chezmoidata/palettes.yaml")
    render dot_config/opencode/agents/yolo.md.tmpl > "$TMP_DIR/opencode-yolo-agent.md"
    yq --front-matter=extract -p yaml -o json '.' "$TMP_DIR/opencode-yolo-agent.md" | jq -e --arg orange "$orange" '
      .mode == "primary" and .color == $orange and
      (.permissions == [{"action": "*", "resource": "*", "effect": "allow"}])
    ' >/dev/null

    # The footer comes from opencode-pillbox-statusline and inherits gud-lucent,
    # so cli.json carries theme tokens rather than palette values.
    render dot_config/opencode/modify_private_cli.json.tmpl > "$TMP_DIR/opencode-cli-merge.py"
    printf '{}' | python3 "$TMP_DIR/opencode-cli-merge.py" > "$TMP_DIR/opencode-cli.json"
    jq -e '.theme.name == "gud-lucent"
      and .tabs.mode == "on"
      and .attention.notifications == false
      and .attention.sound == false
      and .keybinds.leader == "ctrl+x"
      and .keybinds["session.tab.previous"] == "<leader>h,<leader>left,<leader>k,<leader>up"
      and .keybinds["session.tab.next"] == "<leader>l,<leader>right,<leader>j,<leader>down"
      and .keybinds["session.list"] == "<leader>t"
      and .keybinds["terminal.toggle"] == "none"
      and .keybinds["pane.focus.left"] == "none"
      and .keybinds["agent.cycle"] == "shift+tab"
      and .keybinds["session.first"] == "home,<leader>f"
      and .keybinds["theme.switch"] == "none"
       and .leader.timeout == 1500
        and .session.sidebar == "hide"
        and .session.permissions == "prompt"
        and (.plugins[:3] == ["-opencode.prompt.footer", "./v2-plugins/agent-catalog", "./v2-plugins/demo"])
        and (.plugins[3].package | startswith("opencode-pillbox-statusline@"))
        and (.plugins[3].options.pills.git.dirtyAccent == ["hue.yellow", "feedback.warning"])
        and (.plugins[3].options.pills.spinner.accent == ["hue.cyan", "hue.accent"])' "$TMP_DIR/opencode-cli.json" >/dev/null

    render dot_config/iterm2/dotfiles.json.tmpl > "$TMP_DIR/iterm2.json"
    jq -e '.Profiles | length == 2' "$TMP_DIR/iterm2.json" >/dev/null
    jq -e '[.Profiles[].Name] == ["dotfiles", "dotfiles opaque"]' "$TMP_DIR/iterm2.json" >/dev/null

    render dot_codex/themes/dotfiles.tmTheme.tmpl > "$TMP_DIR/dotfiles.tmTheme"
    python3 -c 'import plistlib,sys; plistlib.load(open(sys.argv[1], "rb"))' "$TMP_DIR/dotfiles.tmTheme"

    render dot_config/statusline/palette.sh.tmpl > "$TMP_DIR/palette.sh"
    bash -n "$TMP_DIR/palette.sh"

    render dot_config/nvim/lua/dotfiles_palette.lua.tmpl > "$TMP_DIR/dotfiles_palette.lua"
    command -v luac >/dev/null 2>&1 && luac -p "$TMP_DIR/dotfiles_palette.lua"

    render dot_zsh/theme.zsh.tmpl > "$TMP_DIR/theme.zsh"
    zsh -n "$TMP_DIR/theme.zsh"

    render dot_tmux/conf.d/status.conf.tmpl > "$TMP_DIR/status.conf"
    grep -q '^set -g status-bg "#[0-9a-fA-F]\{6\}"$' "$TMP_DIR/status.conf"
done

printf 'validate-palettes: OK - %s palettes render for Ghostty, notify, iTerm2, OpenCode, Codex, Claude, Neovim, Zsh, and tmux\n' \
    "$(yq '.paletteOrder | length' "$SOURCE_DIR/.chezmoidata/palettes.yaml")"
