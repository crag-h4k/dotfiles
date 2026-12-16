#!/usr/bin/env bats
# tests/test_package_plan.bats
# Verify the planner shared by init preview and package installation.

PLANNER="${BATS_TEST_DIRNAME}/../scripts/package-plan.sh"

@test "OpenViking plan uses the pinned release and honors an override" {
  for os in macos debian; do
    run env -u OPENVIKING_VERSION DOTFILES_PLAN_OS="$os" DOTFILES_PLAN_ASSUME_MISSING=1 \
      INSTALL_AI_OPENVIKING=true bash "$PLANNER" --records
    [ "$status" -eq 0 ]
    [[ "$output" == *$'uv-tool\topenviking\tplanned\tpinned:0.5.8\t'* ]]

    run env DOTFILES_PLAN_OS="$os" DOTFILES_PLAN_ASSUME_MISSING=1 \
      INSTALL_AI_OPENVIKING=true OPENVIKING_VERSION=0.5.7 bash "$PLANNER" --records
    [ "$status" -eq 0 ]
    [[ "$output" == *$'uv-tool\topenviking\tplanned\tpinned:0.5.7\t'* ]]
  done
}

@test "OpenViking package approval discloses backup and service restart" {
  local plan="${BATS_TEST_TMPDIR}/openviking-plan"
  printf '%s\n' $'uv-tool\topenviking\tupdate\tpinned:0.5.8\torigin\tprobe\t0.5.1.1\t0.5.8\tversion differs' >"$plan"
  run bash "$PLANNER" --display-file "$plan"
  [ "$status" -eq 0 ]
  [[ "$output" == *"Existing state will be backed up; a running managed service will be restarted."* ]]
}

@test "OpenCode bundles pinned Caveman and Node on both platforms" {
  for os in macos debian; do
    run env DOTFILES_PLAN_OS="$os" DOTFILES_PLAN_ASSUME_MISSING=1 \
      INSTALL_AI_OPENCODE=true bash "$PLANNER" --records
    [ "$status" -eq 0 ]
    [[ "$output" == *$'npm\t@caveman-ai/cli\tplanned\tpinned:2.1.0\t'* ]]
    [[ "$output" != *$'npm\tssh-mcp\tplanned'* ]]
    if [[ "$os" == macos ]]; then
      [[ "$output" == *$'brew-formula\tnode\t'* ]]
    else
      [[ "$output" == *$'apt\tnodejs\t'* ]]
    fi
  done
}

@test "SSH MCP is a removal row, present only where an earlier install exists" {
  local home="$BATS_TEST_TMPDIR/ssh-home"
  mkdir -p "$home"
  run env HOME="$home" DOTFILES_PLAN_OS=macos bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\tssh-mcp\tabsent\tremove\t'* ]]
  mkdir -p "$home/.local/lib/node_modules/ssh-mcp"
  printf '{}\n' >"$home/.local/lib/node_modules/ssh-mcp/package.json"
  run env HOME="$home" DOTFILES_PLAN_OS=macos bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\tssh-mcp\tremove\tremove\t'* ]]
}

@test "macOS plan dedupes overlaps and groups every package source" {
  run env DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_ZSH=true INSTALL_TMUX=true INSTALL_NEOVIM=true INSTALL_NOTIFY=true \
    INSTALL_AI_CODECOMPANION=true INSTALL_AI_STATUSLINE=true \
    INSTALL_TERMINAL_GHOSTTY=true INSTALL_TERMINAL_ITERM2=true \
    bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [ -z "$(printf '%s\n' "$output" | awk -F '\t' 'NF != 6 || ($3 != "absent" && $3 != "installed" && $3 != "planned" && $3 != "remove" && $3 != "update")')" ]
  [ "$(printf '%s\n' "$output" | grep -c $'^brew-formula\tpython3\t')" -eq 1 ]
  [[ "$output" == *$'brew-formula\tlazygit\tplanned\tfloating\tHomebrew core'* ]]
  [[ "$output" == *$'brew-cask\tghostty\tplanned\tfloating\tHomebrew cask'* ]]
  [[ "$output" == *$'npm\t@agentclientprotocol/claude-agent-acp\tplanned\t'* ]]
  [[ "$output" == *$'git-runtime\ttmux-plugins/tpm\tplanned\tfloating\t'* ]]
  [[ "$output" == *'https://github.com/tmux-plugins/tpm.git'* ]]
  [[ "$output" == *$'neovim-plugin\tlazy.nvim plugin set\tplanned\t'* ]]
}

@test "Debian AI-hook-only notify plan includes yq without Zsh or tmux externals" {
  run env DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_NOTIFY=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'github-release\tyq\tplanned\t'* ]]
  [[ "$output" != *$'git-external\tohmyzsh/ohmyzsh\t'* ]]
  [[ "$output" != *$'git-runtime\ttmux-plugins/tpm\t'* ]]
}

@test "an AI feature plans Vale for prose-check on both platforms, and nothing else does" {
  run env DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_AI_STATUSLINE=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'brew-formula\tvale\tplanned\t'* ]]

  run env DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_AI_OPENVIKING=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'github-release\tvale\tplanned\t'* ]]

  run env DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_NOTIFY=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" != *$'\tvale\t'* ]]
}

@test "Lazygit is in the base package set without any component selection" {
  for platform in macos debian; do
    run env DOTFILES_PLAN_OS="$platform" DOTFILES_PLAN_ASSUME_MISSING=1 \
      INSTALL_ZSH=false INSTALL_TMUX=false INSTALL_NEOVIM=false \
      bash "$PLANNER" --records
    [ "$status" -eq 0 ]
    case "$platform" in
      macos) [[ "$output" == *$'brew-formula\tlazygit\tplanned\tfloating\tHomebrew core'* ]] ;;
      debian) [[ "$output" == *$'apt\tlazygit\tplanned\tfloating\tDebian apt repository'* ]] ;;
    esac
  done
}

@test "Debian plan keeps fzf/zoxide in apt and uses one upstream Neovim tree" {
  run env DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_ZSH=true INSTALL_NEOVIM=true INSTALL_TERMINAL_GHOSTTY=true \
    bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  # fzf/zoxide install from Debian main; Neovim is one versioned upstream tree.
  [[ "$output" == *$'apt\tfzf\tplanned\tfloating\tDebian apt repository'* ]]
  [[ "$output" == *$'apt\tzoxide\tplanned\tfloating\tDebian apt repository'* ]]
  [[ "$output" == *$'apt\tlazygit\tplanned\tfloating\tDebian apt repository'* ]]
  [[ "$output" == *$'github-release\tneovim\tplanned\tfloating\t'* ]]
  [[ "$output" != *$'apt\tneovim\t'* ]]
  # ghostty is no longer part of the Debian plan even when its component is on.
  [[ "$output" != *ghostty* ]]
}

@test "Debian ghostty never appears in the apt name list" {
  run env DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_ZSH=true INSTALL_NEOVIM=true INSTALL_TERMINAL_GHOSTTY=true \
    bash "$PLANNER" --names apt
  [ "$status" -eq 0 ]
  [[ "$output" != *ghostty* ]]
}

@test "configs-only installer does not invoke package or component installers" {
  export HOME="${BATS_TEST_TMPDIR}/home"
  mkdir -p "$HOME"
  run env DOTFILES_INSTALL_MODE=configs INSTALL_ZSH=true INSTALL_NEOVIM=true \
    INSTALL_TMUX=false INSTALL_NOTIFY=true INSTALL_TERMINAL_GHOSTTY=false \
    INSTALL_TERMINAL_ITERM2=false bash "${BATS_TEST_DIRNAME}/../scripts/install.sh"
  [ "$status" -eq 0 ]
  [[ "$output" == *"configs-only mode: skipped packages"* ]]
  [[ "$output" != *"install-zsh:"* ]]
  [[ "$output" != *"install-neovim:"* ]]
}

@test "dedup keeps the first-added origin, not a later one" {
  # A duplicate key added a second time with a DIFFERENT origin must not overwrite
  # the first. The existing dedup test can't prove this (its overlapping call sites
  # share an origin), so add a controlled pair on a synthetic key. Source the
  # planner (its own _build output is discarded) to reach _add/_records directly.
  run bash -c '
    export DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1
    source "'"$PLANNER"'" >/dev/null 2>&1
    _add brew-formula zzz-dedup-probe "ORIGIN-FIRST"
    _add brew-formula zzz-dedup-probe "ORIGIN-SECOND"
    printf "%s\n" "${_records[@]}" | grep zzz-dedup-probe
  '
  [ "$status" -eq 0 ]
  [ "$(printf '%s\n' "$output" | grep -c zzz-dedup-probe)" -eq 1 ]
  [[ "$output" == *"ORIGIN-FIRST"* ]]
  [[ "$output" != *"ORIGIN-SECOND"* ]]
}

@test "Homebrew inventory is queried once per run, not per package" {
  local stubdir="${BATS_TEST_TMPDIR}/stub" log="${BATS_TEST_TMPDIR}/brew-list.log"
  mkdir -p "$stubdir"
  cat > "${stubdir}/brew" <<STUB
#!/bin/sh
echo "\$*" >> "${log}"
exit 0
STUB
  chmod +x "${stubdir}/brew"
  cat > "${stubdir}/npm" <<'STUB'
#!/bin/sh
[ "$1" != outdated ] || printf '{}\n'
exit 0
STUB
  chmod +x "${stubdir}/npm"
  # No DOTFILES_PLAN_ASSUME_MISSING, so status probing loads the brew inventory.
  # Multiple formula packages must still collapse to a single brew list of each kind.
  run env PATH="${stubdir}:${PATH}" DOTFILES_PLAN_OS=macos DOTFILES_PLAN_APPROVED=1 \
    INSTALL_ZSH=true INSTALL_TMUX=true INSTALL_NEOVIM=true \
    bash "$PLANNER" --display
  [ "$status" -eq 0 ]
  [ "$(grep -c 'list --formula' "$log")" -eq 1 ]
  [ "$(grep -c 'list --cask' "$log")" -eq 1 ]
}

@test "Homebrew Python alias ignores outdated inactive versioned formulae" {
  local stubdir="${BATS_TEST_TMPDIR}/python-alias-stub"
  mkdir -p "$stubdir"
  cat >"${stubdir}/brew" <<'STUB'
#!/bin/sh
case "$*" in
  "list --formula") printf 'python@3.10\npython@3.11\npython@3.14\n' ;;
  "list --cask") ;;
  "outdated --formula --quiet") printf 'python@3.10\npython@3.11\n' ;;
  "outdated --cask --quiet") ;;
  "--prefix python3") printf '/opt/homebrew/opt/python@3.14\n' ;;
  *) exit 91 ;;
esac
STUB
  chmod +x "${stubdir}/brew"

  run env PATH="${stubdir}:${PATH}" DOTFILES_PLAN_OS=macos DOTFILES_PLAN_APPROVED=1 \
    INSTALL_AI_STATUSLINE=true bash "$PLANNER" --records

  [ "$status" -eq 0 ]
  [[ "$output" == *$'brew-formula\tpython3\tinstalled\t'* ]]
  [[ "$output" != *$'brew-formula\tpython3\tupdate\t'* ]]
}

@test "package metadata refresh is one manager call before the plan" {
  local stubdir="${BATS_TEST_TMPDIR}/refresh-stub" log="${BATS_TEST_TMPDIR}/refresh.log"
  mkdir -p "$stubdir"
  cat > "${stubdir}/brew" <<STUB
#!/bin/sh
echo "\$*" >> "${log}"
exit 0
STUB
  chmod +x "${stubdir}/brew"

  run env PATH="${stubdir}:${PATH}" DOTFILES_PLAN_OS=macos bash "$PLANNER" --refresh

  [ "$status" -eq 0 ]
  [ "$(grep -c '^update$' "$log")" -eq 1 ]
}

@test "Homebrew plan removes the legacy pre-commit formula without removing dependencies" {
  local stubdir="${BATS_TEST_TMPDIR}/pre-commit-removal"
  mkdir -p "$stubdir"
  cat > "${stubdir}/brew" <<'STUB'
#!/bin/sh
case "$*" in
  "list --formula") printf 'pre-commit\nprek\n' ;;
  "list --cask"|"outdated --formula --quiet"|"outdated --cask --quiet") ;;
esac
STUB
  chmod +x "${stubdir}/brew"

  run env PATH="${stubdir}:${PATH}" DOTFILES_PLAN_OS=macos DOTFILES_PLAN_APPROVED=1 \
    bash "$PLANNER" --records

  [ "$status" -eq 0 ]
  [[ "$output" == *$'brew-formula\tpre-commit\tremove\tremove\tLegacy hook runner removal'* ]]
  [[ "$output" == *$'brew-formula\tprek\tinstalled\tfloating\tHomebrew core'* ]]
}

@test "Homebrew plan never installs an absent legacy pre-commit formula" {
  local stubdir="${BATS_TEST_TMPDIR}/pre-commit-absent"
  mkdir -p "$stubdir"
  cat > "${stubdir}/brew" <<'STUB'
#!/bin/sh
case "$*" in
  "list --formula") printf 'prek\n' ;;
  "list --cask"|"outdated --formula --quiet"|"outdated --cask --quiet") ;;
esac
STUB
  chmod +x "${stubdir}/brew"

  run env PATH="${stubdir}:${PATH}" DOTFILES_PLAN_OS=macos DOTFILES_PLAN_APPROVED=1 \
    bash "$PLANNER" --records

  [ "$status" -eq 0 ]
  [[ "$output" == *$'brew-formula\tpre-commit\tabsent\tremove\tLegacy hook runner removal'* ]]
}

@test "npm inventory checks each global prefix once" {
  local stubdir="${BATS_TEST_TMPDIR}/npm-inventory" log="${BATS_TEST_TMPDIR}/npm-inventory.log"
  mkdir -p "$stubdir"
  cat > "${stubdir}/brew" <<'STUB'
#!/bin/sh
exit 0
STUB
  cat > "${stubdir}/npm" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >> "${log}"
case "\$1" in
  list)
    case "\$*" in
      *opencode2*) printf '%s\n' "\$HOME/.local/share/opencode2/lib/node_modules/@opencode/cli" ;;
      *) printf '%s\n' "\$HOME/.local/lib/node_modules/markdownlint-cli2" "\$HOME/.local/lib/node_modules/@fsouza/prettierd" ;;
    esac
    ;;
  outdated) printf '{}' ;;
esac
STUB
  chmod +x "${stubdir}/brew" "${stubdir}/npm"

  run env PATH="${stubdir}:${PATH}" DOTFILES_PLAN_OS=macos DOTFILES_PLAN_APPROVED=1 \
    INSTALL_NEOVIM=true INSTALL_AI_OPENCODE=true bash "$PLANNER" --records

  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\t@opencode/cli\tinstalled\t'* ]]
  [[ "$output" == *$'npm\t@fsouza/prettierd\tinstalled\t'* ]]
  [ "$(grep -c 'list -g --depth=0 --parseable --prefix .*opencode2' "$log")" -eq 1 ]
  [ "$(grep -c 'list -g --depth=0 --parseable --prefix .*\.local$' "$log")" -eq 1 ]
  [ "$(grep -c 'outdated -g --json --prefix .*opencode2' "$log")" -eq 1 ]
  [ "$(grep -c 'outdated -g --json --prefix .*\.local$' "$log")" -eq 1 ]
}

@test "npm inventory runs at release age 0 over an inherited cooldown" {
  local stubdir="${BATS_TEST_TMPDIR}/npm-age" log="${BATS_TEST_TMPDIR}/npm-age.log"
  mkdir -p "$stubdir"
  cat > "${stubdir}/brew" <<'STUB'
#!/bin/sh
exit 0
STUB
  cat > "${stubdir}/npm" <<STUB
#!/bin/sh
printf '%s %s\n' "\$1" "\${NPM_CONFIG_MIN_RELEASE_AGE:-unset}" >> "${log}"
case "\$1" in
  outdated) printf '{}' ;;
esac
STUB
  chmod +x "${stubdir}/brew" "${stubdir}/npm"

  run env PATH="${stubdir}:${PATH}" NPM_CONFIG_MIN_RELEASE_AGE=3 DOTFILES_PLAN_OS=macos \
    DOTFILES_PLAN_APPROVED=1 INSTALL_NEOVIM=true INSTALL_AI_OPENCODE=true \
    bash "$PLANNER" --records

  [ "$status" -eq 0 ]
  grep -q '^list 0$' "$log"
  grep -q '^outdated 0$' "$log"
  [ "$(sort -u "$log" | grep -vc ' 0$')" -eq 0 ]
}

@test "managed Ghostty cask remains eligible for update" {
  local stubdir="${BATS_TEST_TMPDIR}/ghostty-stub"
  mkdir -p "$stubdir"
  cat >"${stubdir}/brew" <<'STUB'
#!/bin/sh
case "$*" in
  "list --cask") printf 'ghostty\n' ;;
  "outdated --cask --quiet") printf 'ghostty\n' ;;
esac
STUB
  chmod +x "${stubdir}/brew"
  run env PATH="${stubdir}:${PATH}" DOTFILES_PLAN_OS=macos DOTFILES_PLAN_APPROVED=1 \
    INSTALL_TERMINAL_GHOSTTY=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'brew-cask\tghostty\tupdate\tfloating\t'* ]]
}

@test "an installed floating package is omitted from the pending-action display" {
  local stubs="$BATS_TEST_TMPDIR/floating-stubs" tree="$BATS_TEST_TMPDIR/installed-tree"
  mkdir -p "$stubs" "$tree"
  printf '#!/bin/sh\nexit 0\n' >"$stubs/installed-tool"
  chmod +x "$stubs/installed-tool"
  # Assertions expand inside the child shell.
  # shellcheck disable=SC2016
  run env PATH="$stubs:$PATH" DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    bash -c '
      source "$1" --records >/dev/null
      unset DOTFILES_PLAN_ASSUME_MISSING
      for approved in 0 1; do
        export DOTFILES_PLAN_APPROVED=$approved
        _status github-release yq installed-tool floating
        [[ "$_status_result" == installed ]] || exit 1
        for source in git-external git-runtime neovim-plugin treesitter-parsers mason-packages; do
          _status "$source" installed-tree "$2" floating
          [[ "$_status_result" == installed ]] || exit 1
        done
      done
      _records=($'"'"'github-release\tyq\tinstalled\tfloating\thttps://github.com/mikefarah/yq/releases\tinstalled-tool'"'"')
      _display
    ' _ "$PLANNER" "$tree"
  [ "$status" -eq 0 ]
  [[ "$output" == *"Everything is up to date."* ]]
  [[ "$output" != *"Install plan"* ]]
  [[ "$output" != *"To update"* ]]
}

@test "npm reports multiple detected updates from one prefix" {
  local stubs="$BATS_TEST_TMPDIR/npm-outdated-stubs"
  mkdir -p "$stubs"
  cat >"$stubs/npm" <<'STUB'
#!/bin/sh
case "$1" in
  list) printf '%s\n' "$HOME/.local/lib/node_modules/markdownlint-cli2" "$HOME/.local/lib/node_modules/@fsouza/prettierd" ;;
  outdated) printf '%s' '{"markdownlint-cli2":{},"@fsouza/prettierd":{}}'; exit 1 ;;
esac
STUB
  chmod +x "$stubs/npm"
  run env PATH="$stubs:$PATH" DOTFILES_PLAN_OS=debian DOTFILES_PLAN_APPROVED=1 \
    INSTALL_NEOVIM=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\tmarkdownlint-cli2\tupdate\t'* ]]
  [[ "$output" == *$'npm\t@fsouza/prettierd\tupdate\t'* ]]
}

@test "OpenCode V2 alone plans @opencode/cli AND the Node runtime (macOS)" {
  # Node-dependent AI feature without neovim must still plan node (provides npm),
  # else install-opencode2.sh finds no npm and soft-fails silently.
  run env DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_AI_OPENCODE=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\t@opencode/cli\tplanned\t'* ]]
  [[ "$output" == *$'brew-formula\tnode\tplanned\t'* ]]
}

@test "OpenCode V2 alone plans @opencode/cli AND the Node runtime (Debian)" {
  run env DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_AI_OPENCODE=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\t@opencode/cli\tplanned\t'* ]]
  [[ "$output" == *$'apt\tnodejs\tplanned\t'* ]]
}

@test "copilot alone also plans the Node runtime (latent case fixed)" {
  run env DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_AI_COPILOT=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\t@github/copilot\tplanned\t'* ]]
  [[ "$output" == *$'brew-formula\tnode\tplanned\t'* ]]
}

@test "the local web UI adds OpenChamber and its OC2 dependency only on request" {
  local os
  for os in macos debian; do
    run env DOTFILES_PLAN_OS="$os" DOTFILES_PLAN_ASSUME_MISSING=1 INSTALL_AI_OPENCHAMBER=true bash "$PLANNER" --records
    [ "$status" -eq 0 ]
    [[ "$output" == *$'npm\t@openchamber/web\tplanned\tfloating\t'* ]]
    [[ "$output" == *$'npm\t@opencode/cli\tplanned\t'* ]]
    run env DOTFILES_PLAN_OS="$os" DOTFILES_PLAN_ASSUME_MISSING=1 INSTALL_AI_OPENCODE=true bash "$PLANNER" --records
    [ "$status" -eq 0 ]
    [[ "$output" != *'@openchamber/web'* ]]
  done
}

@test "CodeCompanion automatically plans Neovim" {
  run env DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_AI_CODECOMPANION=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'brew-formula\tneovim\tplanned\t'* ]]
  [[ "$output" == *$'npm\t@agentclientprotocol/claude-agent-acp\tplanned\t'* ]]
  [[ "$output" == *$'neovim-plugin\tlazy.nvim plugin set\tplanned\t'* ]]
}

@test "OpenCode V2 off keeps @opencode/cli out of the plan" {
  run env DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_ZSH=true INSTALL_TMUX=true INSTALL_NEOVIM=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" != *'@opencode/cli'* ]]
}
