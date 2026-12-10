#!/usr/bin/env bats
# tests/test_package_updates.bats
# Cover package-mode floating, pinned, selected-only, and pre-approval behavior.
# shellcheck source-path=SCRIPTDIR
# shellcheck disable=SC2031
# Bats isolates tests; sourced helpers' PATH changes do not cross test boundaries.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/.." && pwd)"
PLANNER="$REPO_ROOT/scripts/package-plan.sh"
COMMON="$REPO_ROOT/scripts/common.sh"
NVIM_INSTALL="$REPO_ROOT/scripts/install-neovim.sh"
OPENCODE2_INSTALL="$REPO_ROOT/scripts/install-opencode2.sh"

write_python3_stub() {
  local path="$1" log="$2"
  cat >"$path" <<STUB
#!/bin/sh
if [ "\$1" = -m ] && [ "\$2" = venv ]; then
  target="\$3"
  mkdir -p "\$target/bin"
  cat >"\$target/bin/python" <<'PY'
#!/bin/sh
printf '%s\\n' "\$*" >>'$log'
if [ "\$1" = -m ] && [ "\$2" = pip ] && [ "\${VENV_PIP_FAIL:-0}" = 1 ]; then
  exit 1
fi
if [ "\$1" = -c ] && [ "\${VENV_IMPORT_FAIL:-0}" = 1 ]; then
  exit 1
fi
exit 0
PY
  chmod +x "\$target/bin/python"
  exit 0
fi
exit 1
STUB
  chmod +x "$path"
}

write_opencode_stubs() {
  local stubs="$1" log="$2"
  cat >"$stubs/npm" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$log'
if [ -n "\${NPM_POLICY_LOG:-}" ]; then
  printf '%s\n' "\${NPM_CONFIG_MIN_RELEASE_AGE:-unset}" >>"\$NPM_POLICY_LOG"
fi
prefix=""
previous=""
for arg in "\$@"; do
  if [ "\$previous" = --prefix ]; then prefix="\$arg"; fi
  previous="\$arg"
done
  case "\$1" in
   --version) printf '%s\n' "\${NPM_TEST_VERSION:-11.15.0}" ;;
   outdated)
     [ "\${NPM_CANDIDATE_FAIL:-0}" = 1 ] && exit 2
     name=\$(node -p 'Object.keys(require(process.argv[1]).dependencies)[0]' "\$prefix/package.json")
     if [ "\${NPM_VERIFY_PEERS:-0}" = 1 ]; then
       selector=\$(node -p 'Object.values(require(process.argv[1]).dependencies)[0]' "\$prefix/package.json")
       case "\$name:\$selector" in
         '@opentui/solid:>=0.5.11'|'@opentui/core:>=0.5.11 0.5.11'|'solid-js:>=1.9.0 1.9.12') ;;
         *) exit 91 ;;
       esac
     fi
     case "\$name" in
       @opentui/solid) printf '{"@opentui/solid":{"wanted":"%s","latest":"0.5.17"}}\n' "\${NPM_TEST_TUI_VERSION:-0.5.11}" ;;
       @opentui/core) printf '{"@opentui/core":{"wanted":"%s"}}\n' "\${NPM_TEST_TUI_VERSION:-0.5.11}" ;;
       solid-js) printf '{"solid-js":{"wanted":"1.9.12"}}\n' ;;
       *) exit 1 ;;
     esac
     exit 1
     ;;
   view)
     case "\$2" in
       @opencode/plugin@*) printf '{"@opentui/solid":">=%s","@opentui/core":">=%s","solid-js":">=1.9.0"}\n' "\${NPM_TEST_TUI_VERSION:-0.5.11}" "\${NPM_TEST_TUI_VERSION:-0.5.11}" ;;
       @opentui/solid@latest) printf '0.5.11\n' ;;
        @opentui/solid@*)
          [ "\${NPM_TUI_METADATA_FAIL:-0}" = 1 ] && exit 1
          case "\${NPM_TEST_TUI_LAYOUT:-peers}" in
            dependencies) printf '{"dependencies":{"@opentui/core":"%s"},"peerDependencies":{"solid-js":"1.9.12"}}\n' "\${NPM_TEST_TUI_VERSION:-0.5.11}" ;;
            missing-core) printf '{"peerDependencies":{"solid-js":"1.9.12"}}\n' ;;
            *) printf '{"peerDependencies":{"@opentui/core":"%s","solid-js":"1.9.12"}}\n' "\${NPM_TEST_TUI_VERSION:-0.5.11}" ;;
          esac
          ;;
      *) exit 1 ;;
    esac
    ;;
   install)
    if printf '%s\n' "\$*" | grep -q '@opencode/cli@'; then
      [ "\${NPM_CLI_FAIL:-0}" = 1 ] && exit 1
      mkdir -p "\$prefix/bin"
      cat >"\$prefix/bin/opencode2" <<CLI
#!/bin/sh
printf 'opencode2 v2.0.8\\n'
CLI
      chmod +x "\$prefix/bin/opencode2"
    else
      [ "\${NPM_RUNTIME_FAIL:-0}" = 1 ] && exit 1
       mkdir -p "\$prefix/node_modules/@opencode/plugin" "\$prefix/node_modules/@opentui/core" \
        "\$prefix/node_modules/@opentui/solid" "\$prefix/node_modules/solid-js"
       printf '{"name":"@opencode/plugin","version":"%s","main":"index.js"}\n' "\${NPM_TEST_SDK_VERSION:-2.0.8}" >"\$prefix/node_modules/@opencode/plugin/package.json"
       printf 'module.exports = {}\n' >"\$prefix/node_modules/@opencode/plugin/index.js"
       printf '{"name":"@opentui/core","version":"%s","main":"index.js"}\n' "\${NPM_TEST_TUI_VERSION:-0.5.11}" >"\$prefix/node_modules/@opentui/core/package.json"
       printf 'module.exports = {}\n' >"\$prefix/node_modules/@opentui/core/index.js"
       printf '{"name":"@opentui/solid","version":"%s","main":"index.js"}\n' "\${NPM_TEST_TUI_VERSION:-0.5.11}" >"\$prefix/node_modules/@opentui/solid/package.json"
      printf 'module.exports = {}\n' >"\$prefix/node_modules/@opentui/solid/index.js"
       printf '{"name":"solid-js","version":"1.9.12","main":"index.js"}\n' >"\$prefix/node_modules/solid-js/package.json"
      printf 'module.exports = {}\n' >"\$prefix/node_modules/solid-js/index.js"
    fi
    ;;
esac
exit 0
STUB
  chmod +x "$stubs/npm"
}

@test "pre-approval plan does not invoke package managers" {
  local stubs="$BATS_TEST_TMPDIR/stubs" log="$BATS_TEST_TMPDIR/managers.log"
  mkdir -p "$stubs"
  for manager in brew apt npm pip luarocks; do
    cat >"$stubs/$manager" <<STUB
#!/bin/sh
printf '%s %s\n' '$manager' "\$*" >>'$log'
exit 0
STUB
    chmod +x "$stubs/$manager"
  done
  run env PATH="$stubs:$PATH" DOTFILES_PLAN_OS=macos DOTFILES_PLAN_APPROVED=1 \
    INSTALL_NEOVIM=true INSTALL_AI_OPENCODE=true DOTFILES_TTY="$BATS_TEST_TMPDIR/no-tty" \
    DOTFILES_PKG_CONFIRM_SENTINEL="$BATS_TEST_TMPDIR/no-sentinel" \
    bash -c "source '$COMMON'; pkg_confirm test"
  [ "$status" -ne 0 ]
  [ ! -e "$log" ]
}

@test "package result accounting continues after an independent failure" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  package_results_reset
  package_try first false || true
  package_try second true
  run package_results_summary focused
  [ "$status" -eq 0 ]
  [[ "$output" == *"focused summary: ok=1 failed=1 skipped=0"* ]]
}

@test "planner marks floating, managed, and exact dependencies explicitly" {
  run env DOTFILES_PLAN_OS=debian DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_NEOVIM=true INSTALL_AI_OPENCODE=true \
    OPENCODE2_VERSION=2.0.8 bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'github-release\ttree-sitter-cli\tplanned\tpinned:v0.26.11\t'* ]]
  [[ "$output" == *$'npm\t@opencode/cli\tplanned\tpinned:2.0.8\t'* ]]
  [[ "$output" == *$'astral-uv\tuv\tplanned\tmanaged\t'* ]]
  [[ "$output" == *$'uv-tool\tprek\tplanned\tpinned:0.5.4\t'* ]]
  [[ "$output" == *$'npm\t@fsouza/prettierd\tplanned\tfloating\t'* ]]
}

@test "selected-only planning excludes unselected component dependencies and Cargo" {
  run env DOTFILES_PLAN_OS=macos DOTFILES_PLAN_ASSUME_MISSING=1 \
    INSTALL_AI_COPILOT=true bash "$PLANNER" --records
  [ "$status" -eq 0 ]
  [[ "$output" == *$'npm\t@github/copilot\t'* ]]
  [[ "$output" == *$'brew-formula\tnode\t'* ]]
  [[ "$output" != *$'git-external\tohmyzsh/ohmyzsh\t'* ]]
  [[ "$output" != *$'neovim-plugin\t'* ]]
  [[ "$output" != *$'cargo\t'* ]]
}

@test "cup uses packageRun re-init without deleting the scriptState bucket" {
  local aliases="$REPO_ROOT/home/dot_zsh/aliases"
  grep -Fq 'alias "cup"="DOTFILES_PACKAGE_UPDATE=1 chezmoi init --apply"' "$aliases"
  grep -Fq 'alias "ccomp"="chezmoi init --apply"' "$aliases"
  run grep -F 'delete-bucket --bucket=scriptState' "$aliases"
  [ "$status" -ne 0 ]
}

@test "every Node-dependent AI feature selects the NodeSource path" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  for feature in INSTALL_AI_CODECOMPANION INSTALL_AI_OPENCODE INSTALL_AI_COPILOT; do
    # Bats intentionally isolates each test in a subshell.
    # shellcheck disable=SC2030
    export INSTALL_NEOVIM=false \
      INSTALL_AI_CODECOMPANION=false \
      INSTALL_AI_OPENCODE=false \
      INSTALL_AI_COPILOT=false
    printf -v "$feature" true
    run node_runtime_selected
    [ "$status" -eq 0 ]
  done
}

@test "Neovim package step installs approved npm pip and LuaRocks targets" {
  local home="$BATS_TEST_TMPDIR/home" stubs="$BATS_TEST_TMPDIR/stubs"
  local npm_log="$BATS_TEST_TMPDIR/npm.log" pip_log="$BATS_TEST_TMPDIR/pip.log"
  local rock_log="$BATS_TEST_TMPDIR/rock.log" nvim_log="$BATS_TEST_TMPDIR/nvim.log"
  local age_log="$BATS_TEST_TMPDIR/npm-age.log"
  mkdir -p "$home/.config/nvim" "$stubs"
  : >"$home/.config/nvim/init.lua"
  cat >"$stubs/npm" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$npm_log'
printf '%s\n' "\${NPM_CONFIG_MIN_RELEASE_AGE:-unset}" >>'$age_log'
STUB
  write_python3_stub "$stubs/python3" "$pip_log"
  cat >"$stubs/luarocks" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$rock_log'
STUB
  cat >"$stubs/brew" <<'STUB'
#!/bin/sh
if [ "$1" = --prefix ]; then
  printf '/opt/homebrew/opt/lua@5.4\n'
fi
STUB
  cat >"$stubs/nvim" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$nvim_log'
STUB
  chmod +x "$stubs"/*

  local plan="$BATS_TEST_TMPDIR/approved.tsv"
  {
    printf 'npm\t@fsouza/prettierd\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
    printf 'npm\t@agentclientprotocol/claude-agent-acp\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
    printf 'pip\tpynvim\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
    printf 'luarocks\tluacheck\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
  } >"$plan"
  run env HOME="$home" PATH="$stubs:$PATH" DOTFILES_PLAN_OS=macos DOTFILES_PACKAGE_PLAN="$plan" \
    NPM_CONFIG_MIN_RELEASE_AGE=3 INSTALL_AI_CODECOMPANION=true bash "$NVIM_INSTALL"
  [ "$status" -eq 0 ]
  grep -Fq '@fsouza/prettierd@latest' "$npm_log"
  grep -Fq '@agentclientprotocol/claude-agent-acp@latest' "$npm_log"
  [ "$(sort -u "$age_log")" = 0 ]
  grep -Fq -- '-m pip install --quiet --upgrade pynvim' "$pip_log"
  grep -Fq "install --tree $home/.luarocks luacheck" "$rock_log"
  [ ! -e "$nvim_log" ]
}

@test "unready Node skips only Neovim npm work" {
  local home="$BATS_TEST_TMPDIR/no-node-home" stubs="$BATS_TEST_TMPDIR/no-node-stubs"
  local npm_log="$BATS_TEST_TMPDIR/no-node-npm.log" pip_log="$BATS_TEST_TMPDIR/no-node-pip.log"
  local rock_log="$BATS_TEST_TMPDIR/no-node-rock.log" nvim_log="$BATS_TEST_TMPDIR/no-node-nvim.log"
  mkdir -p "$home/.config/nvim" "$stubs"
  : >"$home/.config/nvim/init.lua"
  cat >"$stubs/npm" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$npm_log'
exit 1
STUB
  write_python3_stub "$stubs/python3" "$pip_log"
  cat >"$stubs/luarocks" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$rock_log'
STUB
  cat >"$stubs/brew" <<'STUB'
#!/bin/sh
[ "$1" = --prefix ] && printf '/opt/homebrew/opt/lua@5.4\n'
STUB
  cat >"$stubs/nvim" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$nvim_log'
STUB
  chmod +x "$stubs"/*

  local plan="$BATS_TEST_TMPDIR/approved.tsv"
  {
    printf 'npm\t@fsouza/prettierd\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
    printf 'npm\t@agentclientprotocol/claude-agent-acp\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
    printf 'pip\tpynvim\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
    printf 'luarocks\tluacheck\tplanned\tfloating\tregistry\t-\t-\t-\tmissing\n'
  } >"$plan"
  run env HOME="$home" PATH="$stubs:$PATH" DOTFILES_PLAN_OS=macos DOTFILES_PACKAGE_PLAN="$plan" \
    DOTFILES_NODE_READY=false INSTALL_AI_CODECOMPANION=true bash "$NVIM_INSTALL"
  [ "$status" -eq 0 ]
  [ ! -e "$npm_log" ]
  grep -Fq -- '-m pip install --quiet --upgrade pynvim' "$pip_log"
  grep -Fq "install --tree $home/.luarocks luacheck" "$rock_log"
  [ ! -e "$nvim_log" ]
}

@test "OpenCode 2 installs into its npm-owned isolated prefix" {
  local home="$BATS_TEST_TMPDIR/home" stubs="$BATS_TEST_TMPDIR/stubs"
  local prefix="$home/runtime" npm_log="$BATS_TEST_TMPDIR/npm.log"
  mkdir -p "$stubs" "$home/bin" "$prefix/bin"
  cp "$REPO_ROOT/home/dot_local/bin/executable_opencode2" "$home/bin/opencode2"
  chmod +x "$home/bin/opencode2"
  write_opencode_stubs "$stubs" "$npm_log"
  printf '#!/bin/sh\nexit 0\n' >"$stubs/sync-runtime"
  chmod +x "$stubs/sync-runtime"

  run env HOME="$home" PATH="$stubs:$PATH" INSTALL_AI_OPENCODE=true \
    OPENCODE2_VERSION=2.0.8 OPENCODE2_NPM_PREFIX="$prefix" \
    OPENCODE2_WRAPPER="$home/bin/opencode2" OPENCODE2_RUNTIME_SYNC="$stubs/sync-runtime" \
    bash "$OPENCODE2_INSTALL"
  [ "$status" -eq 0 ]
  grep -Fq 'install -g --prefix' "$npm_log"
  [ -x "$prefix/bin/opencode2" ]
  [ "$(OPENCODE2_NPM_PREFIX="$prefix" "$home/bin/opencode2" --version)" = "opencode2 v2.0.8" ]
}

@test "failed OpenCode npm install leaves the current executable in place" {
  local home="$BATS_TEST_TMPDIR/home" stubs="$BATS_TEST_TMPDIR/stubs"
  local prefix="$home/runtime" npm_log="$BATS_TEST_TMPDIR/npm.log"
  local old_cli="$home/old/opencode2"
  mkdir -p "$stubs" "$(dirname "$old_cli")" "$home/bin" "$prefix/bin"
  printf '#!/bin/sh\nprintf "old cli\\n"\n' >"$old_cli"
  chmod +x "$old_cli"
  ln -s "$old_cli" "$prefix/bin/opencode2"
  cp "$REPO_ROOT/home/dot_local/bin/executable_opencode2" "$home/bin/opencode2"
  chmod +x "$home/bin/opencode2"
  write_opencode_stubs "$stubs" "$npm_log"
  printf '#!/bin/sh\nexit 0\n' >"$stubs/sync-runtime"
  chmod +x "$stubs/sync-runtime"

  run env HOME="$home" PATH="$stubs:$PATH" INSTALL_AI_OPENCODE=true \
    NPM_CLI_FAIL=1 OPENCODE2_VERSION=2.0.8 OPENCODE2_NPM_PREFIX="$prefix" \
    OPENCODE2_WRAPPER="$home/bin/opencode2" OPENCODE2_RUNTIME_SYNC="$stubs/sync-runtime" \
    bash "$OPENCODE2_INSTALL"
  [ "$status" -ne 0 ]
  [ "$(readlink "$prefix/bin/opencode2")" = "$old_cli" ]
}

@test "OpenChamber activates only the web version in the approved plan" {
  local home="$BATS_TEST_TMPDIR/home" stubs="$BATS_TEST_TMPDIR/stubs"
  local plan="$BATS_TEST_TMPDIR/plan" current="$home/.local/share/openchamber-web/current"
  mkdir -p "$stubs" "$home"
  printf 'npm\t@openchamber/web\tupdate\tfloating\tnpm\topenchamber\t-\t2.8.2\tversion differs\n' >"$plan"
  cat >"$stubs/npm" <<'STUB'
#!/bin/sh
set -eu
if [ "$1" = --version ]; then echo 12.0.0; exit; fi
[ "$1" = install ] && [ "$3" = --prefix ] || exit 1
prefix=$4
for spec; do :; done
[ "$spec" = '@openchamber/web@2.8.2' ]
mkdir -p "$prefix/bin"
printf '#!/bin/sh\necho "%s"\n' "${FIXTURE_VERSION:-2.8.2}" >"$prefix/bin/openchamber"
chmod +x "$prefix/bin/openchamber"
STUB
  chmod +x "$stubs/npm"
  local -a install=(env HOME="$home" PATH="$stubs:$PATH" INSTALL_AI_OPENCHAMBER=true DOTFILES_PACKAGE_PLAN="$plan")
  run "${install[@]}" DOTFILES_PACKAGES_APPROVED=false bash "$REPO_ROOT/scripts/install-openchamber.sh"
  [ "$status" -ne 0 ]
  [ ! -e "$current" ]
  run "${install[@]}" DOTFILES_PACKAGES_APPROVED=true bash "$REPO_ROOT/scripts/install-openchamber.sh"
  [ "$status" -eq 0 ]
  local first
  first=$(readlink "$current")
  run "${install[@]}" DOTFILES_PACKAGES_APPROVED=true FIXTURE_VERSION=0.0.1 bash "$REPO_ROOT/scripts/install-openchamber.sh"
  [ "$status" -ne 0 ]
  [ "$(readlink "$current")" = "$first" ]
  [ "$("$current/bin/openchamber" --version)" = 2.8.2 ]
}

@test "the Copilot npm installer runs at release age 0 over an inherited cooldown" {
  local home="$BATS_TEST_TMPDIR/age-home" stubs="$BATS_TEST_TMPDIR/age-stubs"
  local age_log="$BATS_TEST_TMPDIR/age-installers.log" plan="$BATS_TEST_TMPDIR/age-plan.tsv"
  mkdir -p "$home" "$stubs"
  cat >"$stubs/npm" <<'STUB'
#!/bin/sh
for spec; do :; done
printf '%s %s %s\n' "$1" "$spec" "${NPM_CONFIG_MIN_RELEASE_AGE:-unset}" >>"$AGE_LOG"
STUB
  printf '#!/bin/sh\nprintf "1.0.0\\n"\n' >"$stubs/copilot"
  chmod +x "$stubs"/*

  run env HOME="$home" PATH="$stubs:$PATH" AGE_LOG="$age_log" NPM_CONFIG_MIN_RELEASE_AGE=3 \
    INSTALL_AI_COPILOT=true bash "$REPO_ROOT/scripts/install-copilot.sh"
  [ "$status" -eq 0 ]
  [ "$(cat "$age_log")" = "install @github/copilot@prerelease 0" ]
}

@test "atomic binary replacement leaves no partial destination" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local source="$BATS_TEST_TMPDIR/source" destination="$BATS_TEST_TMPDIR/bin/tool"
  printf 'new\n' >"$source"
  mkdir -p "$(dirname "$destination")"
  printf 'old\n' >"$destination"
  run atomic_install_binary "$source" "$destination"
  [ "$status" -eq 0 ]
  [ "$(cat "$destination")" = new ]
  [ -x "$destination" ]
  run find "$(dirname "$destination")" -name 'tool.tmp.*' -print
  [ -z "$output" ]
}

@test "failed atomic binary replacement keeps the prior executable" {
  local source="$BATS_TEST_TMPDIR/source" destination="$BATS_TEST_TMPDIR/bin/tool"
  printf 'new\n' >"$source"
  mkdir -p "$(dirname "$destination")"
  printf 'old\n' >"$destination"
  run bash -c "source '$COMMON'; mv() { return 1; }; atomic_install_binary '$source' '$destination'"
  [ "$status" -ne 0 ]
  [ "$(cat "$destination")" = old ]
}

@test "atomic path replacement does not follow a directory symlink" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local root="$BATS_TEST_TMPDIR/path-swap"
  local target="$root/current" replacement="$root/new"
  mkdir -p "$root/releases/old" "$root/releases/new"
  ln -s releases/old "$target"
  ln -s releases/new "$replacement"

  run atomic_replace_path "$replacement" "$target"

  [ "$status" -eq 0 ]
  [ "$(readlink "$target")" = releases/new ]
  [ ! -e "$replacement" ]
}

@test "portable SHA-256 helper uses stock macOS shasum fallback" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local stubs="$BATS_TEST_TMPDIR/sha-stubs" file="$BATS_TEST_TMPDIR/payload"
  local expected="0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
  mkdir -p "$stubs"
  printf 'payload\n' >"$file"
  cat >"$stubs/shasum" <<STUB
#!/bin/sh
printf '%s  %s\n' '$expected' "\${3:-\$2}"
STUB
  chmod +x "$stubs/shasum"
  PATH="$stubs" run sha256_file "$file"
  [ "$status" -eq 0 ]
  [ "$output" = "$expected" ]
}

@test "Neovim venv staging failure preserves the prior venv" {
  # shellcheck source=../scripts/install-neovim.sh
  source "$NVIM_INSTALL"
  local home="$BATS_TEST_TMPDIR/venv-fail" stubs="$BATS_TEST_TMPDIR/venv-stubs"
  local target="$home/nvim-venv" pip_log="$BATS_TEST_TMPDIR/venv-pip.log"
  mkdir -p "$target/bin" "$stubs"
  printf 'working prior\n' >"$target/marker"
  printf '#!/bin/sh\nexit 0\n' >"$target/bin/python"
  chmod +x "$target/bin/python"
  write_python3_stub "$stubs/python3" "$pip_log"
  PATH="$stubs:$PATH" VENV_PIP_FAIL=1 run update_nvim_venv "$target"
  [ "$status" -ne 0 ]
  [ ! -L "$target" ]
  [ "$(cat "$target/marker")" = "working prior" ]
}

@test "Neovim venv transaction repairs a corrupt existing venv" {
  # shellcheck source=../scripts/install-neovim.sh
  source "$NVIM_INSTALL"
  local home="$BATS_TEST_TMPDIR/venv-repair" stubs="$BATS_TEST_TMPDIR/venv-repair-stubs"
  local target="$home/nvim-venv" pip_log="$BATS_TEST_TMPDIR/venv-repair-pip.log"
  mkdir -p "$target" "$stubs"
  printf 'corrupt prior\n' >"$target/marker"
  write_python3_stub "$stubs/python3" "$pip_log"
  PATH="$stubs:$PATH" run update_nvim_venv "$target"
  [ "$status" -eq 0 ]
  [ -L "$target" ]
  [ -x "$target/bin/python" ]
  run find "${target}-releases" -path '*/previous-*/marker' -print
  [ -n "$output" ]
}

@test "Neovim activation rolls back its pointer when wrapper replacement fails" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local root="$BATS_TEST_TMPDIR/nvim-root" public="$BATS_TEST_TMPDIR/bin/nvim"
  local old="$root/releases/old" stage="$root/releases/.new-stage" stubs="$BATS_TEST_TMPDIR/sudo-stubs"
  mkdir -p "$old/bin" "$old/share/nvim/runtime" "$stage/bin" "$stage/share/nvim/runtime" "$(dirname "$public")" "$stubs"
  printf '#!/bin/sh\nexit 0\n' >"$old/bin/nvim"
  printf '#!/bin/sh\nexit 0\n' >"$stage/bin/nvim"
  printf '#!/bin/sh\nprintf "old public\\n"\n' >"$public"
  chmod +x "$old/bin/nvim" "$stage/bin/nvim" "$public"
  ln -s releases/old "$root/current"
  cat >"$stubs/sudo" <<STUB
#!/bin/sh
last=""
for arg in "\$@"; do last="\$arg"; done
if [ "\$1" = mv ] && [ "\$last" = '$public' ]; then exit 1; fi
exec "\$@"
STUB
  chmod +x "$stubs/sudo"
  PATH="$stubs:$PATH" run activate_neovim_tree "$root" "$public" v2 "$stage"
  [ "$status" -ne 0 ]
  [ "$(readlink "$root/current")" = releases/old ]
  [ "$("$public")" = "old public" ]
  [ -d "$old" ]
}

@test "Neovim activation switches one pointer and retains the prior full tree" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local root="$BATS_TEST_TMPDIR/nvim-success" public="$BATS_TEST_TMPDIR/nvim-bin/nvim"
  local old="$root/releases/old" stage="$root/releases/.new-stage" stubs="$BATS_TEST_TMPDIR/nvim-sudo"
  mkdir -p "$old/bin" "$old/share/nvim/runtime" "$old/lib" \
    "$stage/bin" "$stage/share/nvim/runtime" "$stage/lib" "$(dirname "$public")" "$stubs"
  printf '#!/bin/sh\nexit 0\n' >"$old/bin/nvim"
  printf '#!/bin/sh\nexit 0\n' >"$stage/bin/nvim"
  printf 'new lib\n' >"$stage/lib/marker"
  printf '#!/bin/sh\nprintf "old public\\n"\n' >"$public"
  chmod +x "$old/bin/nvim" "$stage/bin/nvim" "$public"
  ln -s releases/old "$root/current"
  printf '#!/bin/sh\nexec "$@"\n' >"$stubs/sudo"
  chmod +x "$stubs/sudo"
  PATH="$stubs:$PATH" run activate_neovim_tree "$root" "$public" v2 "$stage"
  [ "$status" -eq 0 ]
  [ "$(readlink "$root/current")" = releases/v2 ]
  [ -d "$old" ]
  [ "$(cat "$root/releases/v2/lib/marker")" = "new lib" ]
  [ -x "$public" ]
  [ -e "${public}.previous" ]
}

@test "Neovim launcher forwards health-check and filename arguments unchanged" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local root="$BATS_TEST_TMPDIR/nvim arguments" public="$BATS_TEST_TMPDIR/bin/nvim"
  local stage="$root/releases/.stage" stubs="$BATS_TEST_TMPDIR/stubs"
  mkdir -p "$stage/bin" "$stage/share/nvim/runtime" "$stubs"
  cat >"$stage/bin/nvim" <<'STUB'
#!/bin/sh
if [ "${1:-}" = --headless ]; then
  [ "$#" -eq 6 ] && [ "$6" = +quitall ]
else
  printf '<%s>\n' "$@"
fi
STUB
  printf '#!/bin/sh\nexec "$@"\n' >"$stubs/sudo"
  chmod +x "$stage/bin/nvim" "$stubs/sudo"

  PATH="$stubs:$PATH" run activate_neovim_tree "$root" "$public" vtest "$stage"
  [ "$status" -eq 0 ]
  run "$public" 'file with spaces' '' '*.lua'
  [ "$status" -eq 0 ]
  [ "$output" = $'<file with spaces>\n<>\n<*.lua>' ]
}

@test "Neovim current release repairs a broken launcher without downloading" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local root="$BATS_TEST_TMPDIR/nvim-current" public="$BATS_TEST_TMPDIR/bin/nvim"
  local release="$root/releases/v1.2.3" stubs="$BATS_TEST_TMPDIR/stubs"
  mkdir -p "$release/bin" "$release/share/nvim/runtime" "$(dirname "$public")" "$stubs"
  cat >"$release/bin/nvim" <<'STUB'
#!/bin/sh
case "${1:-}" in
  --version) printf 'NVIM v1.2.3\n' ;;
  --headless) [ "$#" -eq 6 ] && [ "$6" = +quitall ] ;;
  *) exit 1 ;;
esac
STUB
  printf '#!/bin/sh\nexit 1\n' >"$public"
  printf '#!/bin/sh\nexec "$@"\n' >"$stubs/sudo"
  printf '#!/bin/sh\nexit 1\n' >"$stubs/curl"
  printf '#!/bin/sh\nexit 1\n' >"$stubs/dpkg-query"
  chmod +x "$release/bin/nvim" "$public" "$stubs"/*
  ln -s releases/v1.2.3 "$root/current"
  # Called by install_neovim_debian through Bats run.
  # shellcheck disable=SC2317
  github_latest_release_tag() { printf 'v1.2.3\n'; }

  DOTFILES_NVIM_ROOT="$root" DOTFILES_NVIM_BIN="$public" PATH="$stubs:$PATH" run install_neovim_debian
  [ "$status" -eq 0 ]
  [ -x "$release/bin/nvim" ]
  [ "$(readlink "$root/current")" = releases/v1.2.3 ]
  run "$public" --version
  [ "$status" -eq 0 ]
  [ "$output" = 'NVIM v1.2.3' ]
}

@test "Neovim activation rolls back when its launcher health check hangs" {
  # shellcheck source=../scripts/common.sh
  source "$COMMON"
  local root="$BATS_TEST_TMPDIR/nvim-timeout" public="$BATS_TEST_TMPDIR/bin/nvim"
  local old="$root/releases/old" stage="$root/releases/.stage" stubs="$BATS_TEST_TMPDIR/stubs"
  mkdir -p "$old/bin" "$old/share/nvim/runtime" "$stage/bin" "$stage/share/nvim/runtime" \
    "$(dirname "$public")" "$stubs"
  printf '#!/bin/sh\nexit 0\n' >"$old/bin/nvim"
  printf '#!/bin/sh\nprintf "old public\\n"\n' >"$public"
  cat >"$stage/bin/nvim" <<'STUB'
#!/bin/sh
case "$VIMRUNTIME" in
  */current/*) exec sleep 60 ;;
esac
STUB
  printf '#!/bin/sh\nexec "$@"\n' >"$stubs/sudo"
  chmod +x "$old/bin/nvim" "$stage/bin/nvim" "$public" "$stubs/sudo"
  ln -s releases/old "$root/current"

  local started=$SECONDS
  PATH="$stubs:$PATH" run activate_neovim_tree "$root" "$public" vtest "$stage"
  [ "$status" -ne 0 ]
  [ "$((SECONDS - started))" -lt 30 ]
  [[ "$output" == *'rolled back'* ]]
  [ "$(readlink "$root/current")" = releases/old ]
  [ "$("$public")" = 'old public' ]
}

@test "Treesitter wait helper rejects a false task result" {
  command -v nvim >/dev/null 2>&1 || skip "nvim not available"
  run nvim --clean --headless -l "$REPO_ROOT/tests/test_neovim_update.lua"
  [ "$status" -eq 0 ]
}

@test "Node-dependent leaf installers refuse an unready Node runtime" {
  local stubs="$BATS_TEST_TMPDIR/leaf-stubs" npm_log="$BATS_TEST_TMPDIR/leaf-npm.log"
  mkdir -p "$stubs"
  cat >"$stubs/npm" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$npm_log'
STUB
  chmod +x "$stubs/npm"
  run env PATH="$stubs:$PATH" DOTFILES_NODE_READY=false INSTALL_AI_OPENCODE=true \
    bash "$REPO_ROOT/scripts/install-opencode2.sh"
  [ "$status" -eq 2 ]
  run env PATH="$stubs:$PATH" DOTFILES_NODE_READY=false INSTALL_AI_COPILOT=true \
    bash "$REPO_ROOT/scripts/install-copilot.sh"
  [ "$status" -eq 2 ]
  [ ! -e "$npm_log" ]
}

@test "top-level installer skips only Node-dependent AI work after failed verification" {
  local root="$BATS_TEST_TMPDIR/top-node" home="$BATS_TEST_TMPDIR/top-node-home"
  local stubs="$BATS_TEST_TMPDIR/top-node-stubs" npm_log="$BATS_TEST_TMPDIR/top-node-npm.log"
  mkdir -p "$root" "$home" "$stubs"
  cp -R "$REPO_ROOT/scripts" "$root/scripts"
  mkdir -p "$root/home/dot_config/opencode"
  cp "$REPO_ROOT/home/dot_config/opencode/npm-candidate.sh" "$root/home/dot_config/opencode/npm-candidate.sh"
  cat >"$stubs/brew" <<'STUB'
#!/bin/sh
case "$*" in
  "list --formula"|"list --cask"|"outdated --formula --quiet"|"outdated --cask --quiet") exit 0 ;;
esac
exit 0
STUB
  cat >"$stubs/node" <<'STUB'
#!/bin/sh
printf 'v23.0.0\n'
STUB
  cat >"$stubs/npm" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$npm_log'
STUB
  chmod +x "$stubs"/*
  run env HOME="$home" PATH="$stubs:$PATH" DOTFILES_PLAN_OS=macos \
    DOTFILES_INSTALL_MODE=packages DOTFILES_ASSUME_YES=1 \
    INSTALL_ZSH=false INSTALL_TMUX=false INSTALL_NEOVIM=false INSTALL_NOTIFY=false \
    INSTALL_AI_CODECOMPANION=false INSTALL_AI_STATUSLINE=false INSTALL_AI_OPENCODE=true \
    INSTALL_AI_COPILOT=false \
    INSTALL_TERMINAL_GHOSTTY=false INSTALL_TERMINAL_ITERM2=false \
    bash "$root/scripts/install.sh"
  [ "$status" -eq 1 ]
  [[ "$output" == *"OpenCode V2 CLI and matching runtime; Node.js 24+ unavailable: skipped"* ]]
  run grep -E '(^|[[:space:]])(install|ci)([[:space:]]|$)' "$npm_log"
  [ "$status" -ne 0 ]
}

retired_npm_fixture() {
  local root="$BATS_TEST_TMPDIR/retired" home="$BATS_TEST_TMPDIR/retired-home" stubs="$BATS_TEST_TMPDIR/retired-stubs"
  mkdir -p "$root" "$home" "$stubs"
  cp -R "$REPO_ROOT/scripts" "$root/scripts"
  mkdir -p "$root/home/dot_config/opencode"
  cp "$REPO_ROOT/home/dot_config/opencode/npm-candidate.sh" "$root/home/dot_config/opencode/npm-candidate.sh"
  printf '#!/bin/sh\nexit 0\n' >"$stubs/brew"
  printf '#!/bin/sh\nprintf "%%s\\n" "$*" >>"%s"\n' "$BATS_TEST_TMPDIR/retired-npm.log" >"$stubs/npm"
  chmod +x "$stubs"/*
  RETIRED_ROOT="$root" RETIRED_HOME="$home" RETIRED_STUBS="$stubs"
}

run_retired_installer() {
  run env HOME="$RETIRED_HOME" PATH="$RETIRED_STUBS:$PATH" DOTFILES_PLAN_OS=macos \
    DOTFILES_INSTALL_MODE=packages DOTFILES_ASSUME_YES=1 \
    INSTALL_ZSH=false INSTALL_TMUX=false INSTALL_NEOVIM=false INSTALL_NOTIFY=false \
    INSTALL_AI_CODECOMPANION=false INSTALL_AI_STATUSLINE=false INSTALL_AI_OPENCODE=false \
    INSTALL_AI_COPILOT=false INSTALL_TERMINAL_GHOSTTY=false INSTALL_TERMINAL_ITERM2=false \
    bash "$RETIRED_ROOT/scripts/install.sh"
}

@test "an earlier SSH MCP install is removed under the run's approval" {
  retired_npm_fixture
  mkdir -p "$RETIRED_HOME/.local/lib/node_modules/ssh-mcp"
  printf '{}\n' >"$RETIRED_HOME/.local/lib/node_modules/ssh-mcp/package.json"
  run_retired_installer
  [[ "$output" == *"To remove"* ]]
  [[ "$output" == *"ssh-mcp [remove]"* ]]
  [ "$(cat "$BATS_TEST_TMPDIR/retired-npm.log")" = "uninstall -g --prefix $RETIRED_HOME/.local ssh-mcp" ]
}

@test "a host without SSH MCP plans no removal and never calls npm" {
  retired_npm_fixture
  run_retired_installer
  [[ "$output" != *"ssh-mcp"* ]]
  [ ! -e "$BATS_TEST_TMPDIR/retired-npm.log" ]
}

debian_node_bootstrap_fixture() {
  local root="$BATS_TEST_TMPDIR/bootstrap" stubs="$BATS_TEST_TMPDIR/bootstrap-bin"
  mkdir -p "$root" "$stubs"
  cp -R "$REPO_ROOT/scripts" "$root/scripts"
  mkdir -p "$root/home/dot_config/opencode"
  cp "$REPO_ROOT/home/dot_config/opencode/npm-candidate.sh" "$root/home/dot_config/opencode/npm-candidate.sh"
  export BOOTSTRAP_LOG="$BATS_TEST_TMPDIR/bootstrap.log"
  export BOOTSTRAP_READY="$BATS_TEST_TMPDIR/bootstrap-ready"
  cat >>"$root/scripts/common.sh" <<'STUB'
ensure_nodesource_apt_repo() {
    printf 'repo\n' >>"$BOOTSTRAP_LOG"
    export DOTFILES_APT_REPO_CHANGED=true
}
STUB
  cat >"$stubs/sudo" <<'STUB'
#!/bin/sh
printf '%s\n' "$*" >>"$BOOTSTRAP_LOG"
case "$*" in
  *nodejs=24.21.0-1nodesource1*)
    [ "${BOOTSTRAP_FAIL:-false}" != true ] || exit 1
    touch "$BOOTSTRAP_READY"
    ;;
esac
STUB
  cat >"$stubs/apt-cache" <<'STUB'
#!/bin/sh
printf '  Candidate: 24.21.0-1nodesource1\n'
STUB
  cat >"$stubs/node" <<'STUB'
#!/bin/sh
if [ -e "$BOOTSTRAP_READY" ] || [ "${BOOTSTRAP_NODE_CURRENT:-false}" = true ]; then
  printf 'v24.21.0\n'
else
  printf 'v20.19.2\n'
fi
STUB
  cat >"$stubs/npm" <<'STUB'
#!/bin/sh
[ -e "$BOOTSTRAP_READY" ] || exit 127
if [ "$1" = --version ]; then
  printf '11.19.0\n'
else
  printf 'npm %s\n' "$*" >>"$BOOTSTRAP_LOG"
fi
STUB
  cat >"$root/scripts/install-opencode2.sh" <<'STUB'
#!/bin/sh
npm install @opencode/cli
STUB
  chmod +x "$stubs"/*
  # Bats isolates exported plans in separate test subshells.
  # shellcheck disable=SC2031
  export DOTFILES_PACKAGE_PLAN="$BATS_TEST_TMPDIR/bootstrap-plan"
  {
    printf 'apt\tnodejs\tcheck\tfloating\tNodeSource\tnode\t-\t-\tbootstrap\n'
    printf 'apt\tgit\tplanned\tfloating\tDebian\tgit\t-\t1.2.3\tmissing\n'
    printf 'npm\t@opencode/cli\tplanned\tfloating\tregistry\topencode2\t-\t2.0.8\tmissing\n'
  } >"$DOTFILES_PACKAGE_PLAN"
  run env HOME="$BATS_TEST_TMPDIR/bootstrap-home" PATH="$stubs:$PATH" \
    DOTFILES_PLAN_OS=debian DOTFILES_INSTALL_MODE=packages DOTFILES_ASSUME_YES=1 \
    DOTFILES_SOURCE_ROOT="$root" INSTALL_ZSH=false INSTALL_TMUX=false INSTALL_NEOVIM=false \
    INSTALL_NOTIFY=false INSTALL_AI_CODECOMPANION=false INSTALL_AI_STATUSLINE=false \
    INSTALL_AI_OPENCODE=true INSTALL_AI_COPILOT=false \
    INSTALL_TERMINAL_GHOSTTY=false INSTALL_TERMINAL_ITERM2=false \
    bash "$root/scripts/install.sh"
}

@test "Debian bootstraps NodeSource and npm before the APT batch and npm consumers" {
  debian_node_bootstrap_fixture
  [ "$status" -eq 0 ]
  [ "$(cat "$BOOTSTRAP_LOG")" = "repo
apt-get update
apt-get install -y nodejs=24.21.0-1nodesource1
apt-get install -y git=1.2.3
npm install @opencode/cli" ]
}

@test "Debian repairs bundled npm even when Node.js already satisfies the minimum" {
  export BOOTSTRAP_NODE_CURRENT=true
  debian_node_bootstrap_fixture
  [ "$status" -eq 0 ]
  grep -Fq 'apt-get install -y --reinstall nodejs=24.21.0-1nodesource1' "$BOOTSTRAP_LOG"
  grep -Fq 'npm install @opencode/cli' "$BOOTSTRAP_LOG"
}

@test "failed Debian npm bootstrap skips npm consumers but continues independent packages" {
  export BOOTSTRAP_FAIL=true
  debian_node_bootstrap_fixture
  [ "$status" -eq 1 ]
  grep -Fq 'apt-get install -y git=1.2.3' "$BOOTSTRAP_LOG"
  run grep -F 'npm install' "$BOOTSTRAP_LOG"
  [ "$status" -ne 0 ]
}

@test "Debian Luacheck uses an explicit account tree accepted by root" {
  local home="$BATS_TEST_TMPDIR/root home" stubs="$BATS_TEST_TMPDIR/rocks-stubs"
  local plan="$BATS_TEST_TMPDIR/rocks-plan" log="$BATS_TEST_TMPDIR/rocks-log"
  mkdir -p "$home" "$stubs"
  printf 'luarocks\tluacheck\tplanned\tfloating\tregistry\tluacheck\t-\t1.2.0-1\tmissing\n' >"$plan"
  cat >"$stubs/luarocks" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >>'$log'
case "\$*" in *--local*) printf 'Error: --local cannot be used by the superuser\n' >&2; exit 42 ;; esac
[ "\$1" = install ] && [ "\$2" = --tree ] && [ "\$3" = "\$HOME/.luarocks" ] || exit 43
mkdir -p "\$HOME/.luarocks/bin"
printf '#!/bin/sh\nexit 0\n' >"\$HOME/.luarocks/bin/luacheck"
chmod +x "\$HOME/.luarocks/bin/luacheck"
STUB
  chmod +x "$stubs/luarocks"
  run env HOME="$home" PATH="$stubs:$PATH" DOTFILES_PLAN_OS=debian \
    DOTFILES_PACKAGE_PLAN="$plan" bash "$NVIM_INSTALL"
  [ "$status" -eq 0 ]
  [ "$(cat "$log")" = "install --tree $home/.luarocks luacheck 1.2.0-1" ]
  [ -x "$home/.local/bin/luacheck" ]
}

@test "current Neovim dependencies do not invoke their installers" {
  local home="$BATS_TEST_TMPDIR/current-home" stubs="$BATS_TEST_TMPDIR/current-stubs"
  local plan="$BATS_TEST_TMPDIR/current-plan" log="$BATS_TEST_TMPDIR/current-log"
  mkdir -p "$home/.config/nvim" "$stubs"
  : >"$home/.config/nvim/init.lua"
  for manager in npm python3 luarocks nvim; do
    printf '#!/bin/sh\nprintf "%%s\\n" "%s $*" >>"%s"\nexit 1\n' "$manager" "$log" >"$stubs/$manager"
    chmod +x "$stubs/$manager"
  done
  for record in 'npm markdownlint-cli2' 'npm @fsouza/prettierd' 'npm @agentclientprotocol/claude-agent-acp' 'pip pynvim' 'luarocks luacheck'; do
    read -r source name <<<"$record"
    printf '%s\t%s\tinstalled\tfloating\tregistry\t-\t1.0\t1.0\tcurrent\n' "$source" "$name" >>"$plan"
  done
  {
    printf 'neovim-plugin\tlazy.nvim plugin set\tinstalled\tmanaged\t-\t-\t1\t1\tcurrent\n'
    printf 'treesitter-parsers\tinstalled parser set\tinstalled\tmanaged\t-\t-\t1\t1\tcurrent\n'
    printf 'mason-packages\tinstalled Mason package set\tinstalled\tmanaged\t-\t-\t1\t1\tcurrent\n'
  } >>"$plan"
  run env HOME="$home" PATH="$stubs:$PATH" DOTFILES_PLAN_OS=debian \
    INSTALL_AI_CODECOMPANION=true DOTFILES_PACKAGE_PLAN="$plan" bash "$NVIM_INSTALL"
  [ "$status" -eq 0 ]
  [ ! -e "$log" ]
  [[ "$output" == *'ok=0 failed=0 skipped=6'* ]]
}

@test "OpenCode permits its lifecycle script starting with npm 11.16" {
  local version home stubs prefix npm_log
  for version in 11.15.0 11.16.0 11.19.0 12.0.0; do
    home="$BATS_TEST_TMPDIR/npm-$version"
    stubs="$home/stubs"
    prefix="$home/runtime"
    npm_log="$home/npm.log"
    mkdir -p "$stubs" "$home/bin" "$prefix/bin"
    cp "$REPO_ROOT/home/dot_local/bin/executable_opencode2" "$home/bin/opencode2"
    chmod +x "$home/bin/opencode2"
    write_opencode_stubs "$stubs" "$npm_log"
    printf '#!/bin/sh\nexit 0\n' >"$stubs/sync-runtime"
    run env HOME="$home" PATH="$stubs:$PATH" INSTALL_AI_OPENCODE=true NPM_TEST_VERSION="$version" \
      OPENCODE2_VERSION=2.0.8 OPENCODE2_NPM_PREFIX="$prefix" OPENCODE2_WRAPPER="$home/bin/opencode2" \
      OPENCODE2_RUNTIME_SYNC="$stubs/sync-runtime" bash "$OPENCODE2_INSTALL"
    [ "$status" -eq 0 ]
    if [[ "$version" == 11.15.0 ]]; then
      run grep -Fq -- '--allow-scripts=' "$npm_log"
      [ "$status" -ne 0 ]
    else
      grep -Fq -- '--allow-scripts=@opencode/cli' "$npm_log"
    fi
  done
}

@test "current npm-owned OpenCode skips reinstall and checks its runtime" {
  local home="$BATS_TEST_TMPDIR/current-opencode" stubs="$BATS_TEST_TMPDIR/current-opencode/stubs"
  local prefix="$home/runtime" npm_log="$home/npm.log" runtime_log="$home/runtime.log"
  local package="$prefix/lib/node_modules/@opencode/cli"
  mkdir -p "$stubs" "$home/bin" "$prefix/bin" "$package/bin"
  printf '#!/bin/sh\nprintf "opencode2 v2.0.8\\n"\n' >"$package/bin/opencode.exe"
  printf '{"name":"@opencode/cli","version":"2.0.8"}\n' >"$package/package.json"
  chmod +x "$package/bin/opencode.exe"
  ln -s ../lib/node_modules/@opencode/cli/bin/opencode.exe "$prefix/bin/opencode2"
  cp "$REPO_ROOT/home/dot_local/bin/executable_opencode2" "$home/bin/opencode2"
  chmod +x "$home/bin/opencode2"
  write_opencode_stubs "$stubs" "$npm_log"
  printf '#!/bin/sh\nprintf "checked\\n" >>"%s"\n' "$runtime_log" >"$stubs/sync-runtime"
  run env HOME="$home" PATH="$stubs:$PATH" INSTALL_AI_OPENCODE=true NPM_TEST_VERSION=11.19.0 \
    OPENCODE2_VERSION=2.0.8 OPENCODE2_NPM_PREFIX="$prefix" OPENCODE2_WRAPPER="$home/bin/opencode2" \
    OPENCODE2_RUNTIME_SYNC="$stubs/sync-runtime" bash "$OPENCODE2_INSTALL"
  [ "$status" -eq 0 ]
  run grep -Fq 'install -g' "$npm_log"
  [ "$status" -ne 0 ]
  [ "$(cat "$runtime_log")" = checked ]
}

@test "runtime sync repairs missing dependencies and skips the healthy second run" {
  local home="$BATS_TEST_TMPDIR/runtime-home" stubs="$BATS_TEST_TMPDIR/runtime-stubs"
  local config="$home/config" log="$home/npm.log" binary="$home/opencode2"
  mkdir -p "$config/node_modules/@opencode/plugin" "$stubs"
  printf '#!/bin/sh\nprintf "opencode2 v2.0.8\\n"\n' >"$binary"
  chmod +x "$binary"
  printf '{"name":"@opencode/plugin","version":"2.0.8","main":"index.js"}\n' >"$config/node_modules/@opencode/plugin/package.json"
  printf 'module.exports = {}\n' >"$config/node_modules/@opencode/plugin/index.js"
  write_opencode_stubs "$stubs" "$log"
  run env HOME="$home" PATH="$stubs:$PATH" \
    bash "$REPO_ROOT/home/dot_config/opencode/executable_sync-runtime.sh" "$binary" "$config"
  [ "$status" -eq 0 ]
  grep -Fq 'install --prefix' "$log"
  : >"$log"
  run env HOME="$home" PATH="$stubs:$PATH" \
    bash "$REPO_ROOT/home/dot_config/opencode/executable_sync-runtime.sh" "$binary" "$config"
  [ "$status" -eq 0 ]
  [ ! -s "$log" ]
}

@test "runtime sync installs compatible resolved peers instead of an unconstrained metadata tag" {
  local home="$BATS_TEST_TMPDIR/aged-runtime" stubs="$BATS_TEST_TMPDIR/aged-stubs"
  local config="$home/config" log="$home/npm.log" binary="$home/opencode2" policy_log="$home/npm-policy.log"
  mkdir -p "$config" "$stubs"
  printf '#!/bin/sh\nprintf "opencode2 v2.0.8\\n"\n' >"$binary"
  chmod +x "$binary"
  write_opencode_stubs "$stubs" "$log"
  run env HOME="$home" PATH="$stubs:$PATH" NPM_CONFIG_MIN_RELEASE_AGE=3 NPM_VERIFY_PEERS=1 NPM_POLICY_LOG="$policy_log" \
    bash "$REPO_ROOT/home/dot_config/opencode/executable_sync-runtime.sh" "$binary" "$config"
  [ "$status" -eq 0 ]
  grep -Fq '@opentui/solid@0.5.11' "$log"
  grep -Fq '@opentui/core@0.5.11' "$log"
  grep -Fq 'solid-js@1.9.12' "$log"
  grep -Fq 'outdated --prefix' "$log"
  run grep -F 'view @opentui/solid@latest' "$log"
  [ "$status" -ne 0 ]
  run grep -F 'install --prefix' "$log"
  [[ "$output" != *'@opentui/solid@0.5.17'* ]]
  [ "$(sort -u "$policy_log")" = 0 ]
}

@test "runtime candidate failure leaves the existing SDK untouched without starting install" {
  local home="$BATS_TEST_TMPDIR/unresolved-runtime" stubs="$BATS_TEST_TMPDIR/unresolved-stubs"
  local config="$home/config" log="$home/npm.log" binary="$home/opencode2"
  mkdir -p "$config/node_modules/@opencode/plugin" "$stubs"
  printf '#!/bin/sh\nprintf "opencode2 v2.0.8\\n"\n' >"$binary"
  chmod +x "$binary"
  printf '{"version":"2.0.7"}\n' >"$config/node_modules/@opencode/plugin/package.json"
  local before
  before=$(cksum "$config/node_modules/@opencode/plugin/package.json")
  write_opencode_stubs "$stubs" "$log"
  run env HOME="$home" PATH="$stubs:$PATH" NPM_CANDIDATE_FAIL=1 \
    bash "$REPO_ROOT/home/dot_config/opencode/executable_sync-runtime.sh" "$binary" "$config"
  [ "$status" -ne 0 ]
  [[ "$output" == *'eligible OpenTUI Solid release'* ]]
  [ "$(cksum "$config/node_modules/@opencode/plugin/package.json")" = "$before" ]
  run grep -F 'install --prefix' "$log"
  [ "$status" -ne 0 ]
}

@test "SDK 2.0.26 installs its fresh required OpenTUI family at release age 0" {
  local home="$BATS_TEST_TMPDIR/fresh-sdk" stubs="$BATS_TEST_TMPDIR/fresh-sdk-stubs"
  local config="$home/config" log="$home/npm.log" binary="$home/opencode2" policy_log="$home/policy.log"
  mkdir -p "$config" "$stubs"
  printf '#!/bin/sh\nprintf "opencode2 v2.0.26\\n"\n' >"$binary"
  chmod +x "$binary"
  write_opencode_stubs "$stubs" "$log"
  run env HOME="$home" PATH="$stubs:$PATH" NPM_CONFIG_MIN_RELEASE_AGE=3 NPM_POLICY_LOG="$policy_log" \
    NPM_TEST_SDK_VERSION=2.0.26 NPM_TEST_TUI_VERSION=0.5.17 NPM_TEST_TUI_LAYOUT=dependencies \
    bash "$REPO_ROOT/home/dot_config/opencode/executable_sync-runtime.sh" "$binary" "$config"
  [ "$status" -eq 0 ]
  grep -Fq '@opencode/plugin@2.0.26' "$log"
  grep -Fq '@opentui/core@0.5.17' "$log"
  grep -Fq '@opentui/solid@0.5.17' "$log"
  [ "$(sort -u "$policy_log")" = 0 ]
}

@test "missing OpenTUI Core declarations fail before installing or replacing the SDK" {
  local home="$BATS_TEST_TMPDIR/missing-core" stubs="$BATS_TEST_TMPDIR/missing-core-stubs"
  local config="$home/config" log="$home/npm.log" binary="$home/opencode2"
  mkdir -p "$config/node_modules/@opencode/plugin" "$stubs"
  printf '#!/bin/sh\nprintf "opencode2 v2.0.8\\n"\n' >"$binary"
  chmod +x "$binary"
  printf '{"version":"2.0.7"}\n' >"$config/node_modules/@opencode/plugin/package.json"
  local before
  before=$(cksum "$config/node_modules/@opencode/plugin/package.json")
  write_opencode_stubs "$stubs" "$log"
  run env HOME="$home" PATH="$stubs:$PATH" NPM_TEST_TUI_LAYOUT=missing-core \
    bash "$REPO_ROOT/home/dot_config/opencode/executable_sync-runtime.sh" "$binary" "$config"
  [ "$status" -ne 0 ]
  [[ "$output" == *'incomplete SDK or OpenTUI dependency requirements'* ]]
  [ "$(cksum "$config/node_modules/@opencode/plugin/package.json")" = "$before" ]
  run grep -F 'install --prefix' "$log"
  [ "$status" -ne 0 ]
}

@test "OpenTUI metadata query failures do not start runtime installation" {
  local home="$BATS_TEST_TMPDIR/tui-metadata" stubs="$BATS_TEST_TMPDIR/tui-metadata-stubs"
  local config="$home/config" log="$home/npm.log" binary="$home/opencode2"
  mkdir -p "$config" "$stubs"
  printf '#!/bin/sh\nprintf "opencode2 v2.0.8\\n"\n' >"$binary"
  chmod +x "$binary"
  write_opencode_stubs "$stubs" "$log"
  run env HOME="$home" PATH="$stubs:$PATH" NPM_TUI_METADATA_FAIL=1 \
    bash "$REPO_ROOT/home/dot_config/opencode/executable_sync-runtime.sh" "$binary" "$config"
  [ "$status" -ne 0 ]
  [[ "$output" == *'could not read OpenTUI Solid dependency requirements'* ]]
  run grep -F 'install --prefix' "$log"
  [ "$status" -ne 0 ]
}
