#!/usr/bin/env bats
# tests/test_opencode2_wrapper.bats
# Verify the managed wrapper and npm-owned isolated installer without package
# mutations.

bats_require_minimum_version 1.5.0

WRAPPER_SRC="${BATS_TEST_DIRNAME}/../home/dot_local/bin/executable_opencode2"
INSTALLER="${BATS_TEST_DIRNAME}/../scripts/install-opencode2.sh"

setup() {
  local real_tmpdir
  real_tmpdir="$(cd "$BATS_TEST_TMPDIR" && pwd -P)"
  export HOME="${real_tmpdir}/home"
  export PREFIX="$HOME/.local/share/opencode2"
  export WRAPPER="$HOME/.local/bin/opencode2"
  # The agent workspace and the "system" temp dir are disposable too: an inherited
  # DOTFILES_AGENTS_DIR must never point the wrapper at the real workspace.
  export DOTFILES_AGENTS_DIR="$HOME/agents"
  export TMPDIR="$real_tmpdir/systmp"
  unset BUN_TMPDIR OPENCODE2_TMP_MAX_AGE_DAYS
  mkdir -p "$PREFIX/bin" "$(dirname "$WRAPPER")" "$DOTFILES_AGENTS_DIR" "$TMPDIR"
  cp "$WRAPPER_SRC" "$WRAPPER"
  chmod +x "$WRAPPER"
  cat >"$PREFIX/bin/opencode2" <<'STUB'
#!/usr/bin/env zsh
print -r -- "prefix=$NPM_CONFIG_PREFIX"
if [[ "${TEST_NPM_POLICY:-false}" == true ]]; then
  print -r -- "age=${NPM_CONFIG_MIN_RELEASE_AGE:-unset}"
  print -r -- "exclude=${NPM_CONFIG_MIN_RELEASE_AGE_EXCLUDE:-unset}"
fi
if [[ -n "${OPENCODE_CLI_CONFIG_CONTENT:-}" ]]; then
  print -r -- "cli=$OPENCODE_CLI_CONFIG_CONTENT"
fi
if [[ "${TEST_TMP_ENV:-false}" == true ]]; then
  print -r -- "tmpdir=${TMPDIR:-unset}"
  print -r -- "buntmp=${BUN_TMPDIR:-unset}"
fi
for arg in "$@"; do
  print -r -- "arg=$arg"
done
STUB
  chmod +x "$PREFIX/bin/opencode2"
}

install_with_npm() {
  local stub_dir="$BATS_TEST_TMPDIR/stubs" npm_log="$BATS_TEST_TMPDIR/npm.log"
  mkdir -p "$stub_dir"
  cat >"$stub_dir/npm" <<'STUB'
#!/bin/sh
printf '%s\n' "$*" >>"$NPM_LOG"
if [ "$1" = --version ]; then
  printf '%s\n' "$TEST_NPM_VERSION"
  exit 0
fi
if [ "$1" = view ]; then
  case "$2" in
    @opencode/cli@latest) printf '2.0.8\n' ;;
    @opentui/solid@latest) printf '0.5.11\n' ;;
    @opentui/solid@0.5.11) printf '1.9.12\n' ;;
    *) exit 1 ;;
  esac
  exit 0
fi
  if [ "$1" = install ] && printf '%s\n' "$*" | grep -q '@opencode/cli@'; then
  case "$TEST_NPM_VERSION" in
    12.*) printf '%s\n' "$*" | grep -q -- '--allow-scripts=@opencode/cli' || exit 1 ;;
    11.*) case "$*" in *--allow-scripts*) exit 1 ;; esac ;;
  esac
    while [ "$#" -gt 0 ]; do
    if [ "$1" = --prefix ]; then
      prefix=$2
      break
    fi
    shift
    done
    if [ "${NPM_REQUIRE_FREE_BIN:-0}" = 1 ] && { [ -e "$prefix/bin/opencode2" ] || [ -L "$prefix/bin/opencode2" ]; }; then
      exit 1
    fi
    [ "${NPM_CLI_FAIL:-0}" = 1 ] && exit 1
    mkdir -p "$prefix/bin"
  cat >"$prefix/bin/opencode2" <<'BIN'
#!/bin/sh
printf 'opencode2 v2.0.8\n'
BIN
  chmod +x "$prefix/bin/opencode2"
fi
STUB
  cat >"$stub_dir/node" <<'STUB'
#!/bin/sh
exit 0
STUB
  cat >"$stub_dir/sync-runtime" <<'STUB'
#!/bin/sh
exit "${NPM_RUNTIME_FAIL:-0}"
STUB
  chmod +x "$stub_dir/npm" "$stub_dir/node" "$stub_dir/sync-runtime"
  before=$(cksum "$WRAPPER")

  run env PATH="$stub_dir:$PATH" NPM_LOG="$npm_log" TEST_NPM_VERSION="$1" \
    INSTALL_AI_OPENCODE=true OPENCODE2_VERSION=latest \
    OPENCODE2_NPM_PREFIX="$PREFIX" OPENCODE2_WRAPPER="$WRAPPER" \
    OPENCODE2_RUNTIME_SYNC="$stub_dir/sync-runtime" \
    OPENCODE2_CONFIG_DIR="$HOME/.config/opencode" bash "$INSTALLER"

  [ "$status" -eq "${2:-0}" ]
  [ "$(cksum "$WRAPPER")" = "$before" ]
  [ "${2:-0}" -eq 0 ] || return 0
  grep -Eq "^install -g --prefix $PREFIX( --allow-scripts=@opencode/cli)? @opencode/cli@2.0.8$" "$npm_log"
  [[ "$output" == *"@opencode/cli@2.0.8 and matching plugin runtime are current"* ]]
}

@test "update defaults to the isolated npm method" {
  run "$WRAPPER" update 2.1.0
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=update
arg=--method
arg=npm
arg=2.1.0" ]
}

@test "native interactive updater runs at release age 0 over an inherited cooldown" {
  run env -u NPM_CONFIG_MIN_RELEASE_AGE_EXCLUDE TEST_NPM_POLICY=true NPM_CONFIG_MIN_RELEASE_AGE=3 "$WRAPPER"
  [ "$status" -eq 0 ]
  [[ "$output" == *$'age=0\nexclude=unset\n'* ]]
  [[ "$output" == *'arg=--standalone'* ]]
}

@test "wrapper sets release age 0 when none is inherited" {
  run env -u NPM_CONFIG_MIN_RELEASE_AGE -u NPM_CONFIG_MIN_RELEASE_AGE_EXCLUDE TEST_NPM_POLICY=true "$WRAPPER" --version
  [ "$status" -eq 0 ]
  [[ "$output" == *$'age=0\nexclude=unset\n'* ]]
}

@test "command-line updater runs at release age 0 without changing npmrc" {
  printf 'min-release-age=3\n' >"$HOME/.npmrc"
  local before
  before=$(cksum "$HOME/.npmrc")
  run env -u NPM_CONFIG_MIN_RELEASE_AGE_EXCLUDE TEST_NPM_POLICY=true NPM_CONFIG_MIN_RELEASE_AGE=3 "$WRAPPER" update
  [ "$status" -eq 0 ]
  [[ "$output" == *$'age=0\nexclude=unset\n'* ]]
  [ "$(cksum "$HOME/.npmrc")" = "$before" ]
}

@test "upgrade preserves an explicit long method" {
  run "$WRAPPER" upgrade --method pnpm 2.1.0
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=upgrade
arg=--method
arg=pnpm
arg=2.1.0" ]
}

@test "upgrade preserves an explicit short method" {
  run "$WRAPPER" upgrade -m bun
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=upgrade
arg=-m
arg=bun" ]
}

@test "upgrade preserves an attached short method" {
  run "$WRAPPER" upgrade -mbun 2.1.0
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=upgrade
arg=-mbun
arg=2.1.0" ]
}

@test "upgrade preserves an equals-style long method" {
  run "$WRAPPER" upgrade --method=pnpm 2.1.0
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=upgrade
arg=--method=pnpm
arg=2.1.0" ]
}

@test "method-like arguments after double dash do not suppress npm default" {
  run "$WRAPPER" update -- --method curl
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=update
arg=--method
arg=npm
arg=--
arg=--method
arg=curl" ]
}

@test "non-updater arguments are forwarded unchanged" {
  run "$WRAPPER" run "two words" --standalone
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=run
arg=two words
arg=--standalone" ]
}

@test "interactive launches default to standalone mode" {
  run "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=--standalone" ]

  run "$WRAPPER" "$HOME/project"
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=--standalone
arg=$HOME/project" ]
}

@test "explicit server modes are not rewritten" {
  run "$WRAPPER" --standalone
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=--standalone" ]

  run "$WRAPPER" --server http://127.0.0.1:4096
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=--server
arg=http://127.0.0.1:4096" ]
}

@test "OpenChamber makes ordinary and resumed TUI launches use the shared service" {
  local root="${BATS_TEST_DIRNAME}/.." config="$BATS_TEST_TMPDIR/chezmoi.toml"
  mkdir -p "$HOME/.config/opencode"
  printf '[data.components.ai]\nopencode = true\nopenchamber = true\n' >"$config"
  chezmoi execute-template --source "$root" --config "$config" <"$root/home/dot_config/opencode/dotfiles-background-service.tmpl" >"$HOME/.config/opencode/dotfiles-background-service"
  run chezmoi execute-template --source "$root" --config "$config" <"$root/home/.chezmoiignore"
  [ "$status" -eq 0 ]
  [[ "$output" != *$'\n.local/bin/openchamber-local\n'* ]]
  run env -u OPENCODE2_BACKGROUND_SERVICE "$WRAPPER" -s ses_example
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=-s
arg=ses_example" ]

  run env OPENCODE2_BACKGROUND_SERVICE=false "$WRAPPER"
  [ "$status" -eq 0 ]
  [[ "$output" == *'arg=--standalone'* ]]

  printf '[data.components.ai]\nopencode = true\n' >"$config"
  chezmoi execute-template --source "$root" --config "$config" <"$root/home/dot_config/opencode/dotfiles-background-service.tmpl" >"$HOME/.config/opencode/dotfiles-background-service"
  run chezmoi execute-template --source "$root" --config "$config" <"$root/home/.chezmoiignore"
  [ "$status" -eq 0 ]
  [[ "$output" == *$'\n.local/bin/openchamber-local\n'* ]]
  run env -u OPENCODE2_BACKGROUND_SERVICE "$WRAPPER"
  [ "$status" -eq 0 ]
  [[ "$output" == *'arg=--standalone'* ]]
}

@test "local web launcher attaches through OpenChamber's shared-service mode" {
  local web="$HOME/.local/share/openchamber-web/current/bin/openchamber"
  local launcher="${BATS_TEST_DIRNAME}/../home/dot_local/bin/executable_openchamber-local"
  local settings="$HOME/.config/openchamber/settings.json"
  unset OPENCHAMBER_DATA_DIR
  mkdir -p "${web%/*}" "${settings%/*}"
  cat >"$WRAPPER" <<'SH'
#!/bin/sh
test "$*" = 'service start' && test -z "${OPENCODE_HOST:-}${OPENCODE_PASSWORD:-}"
SH
  # Every variable that pins an address or skips the shared lookup is dropped.
  cat >"$web" <<'SH'
#!/bin/sh
set -eu
test "$*" = 'serve --foreground --host 127.0.0.1 --port 3415'
test -z "${OPENCODE_HOST:-}${OPENCODE_PORT:-}${OPENCHAMBER_OPENCODE_PORT:-}${OPENCODE_SKIP_START:-}"
test -z "${OPENCHAMBER_SKIP_OPENCODE_START:-}${OPENCODE_PASSWORD:-}${OPENCODE_SERVER_PASSWORD:-}"
test "$OPENCODE_BINARY" = "$HOME/.local/bin/opencode2"
test "$OPENCHAMBER_RELAY_HOST" = off
SH
  chmod +x "$web"
  printf '{"themeId":"x","useGlobalOpenCodeService":true}' >"$settings"
  run env OPENCODE_HOST=http://example.invalid:1234 OPENCODE_PORT=1234 OPENCODE_SKIP_START=true \
    OPENCODE_PASSWORD=stale "$launcher" --port 3415
  [ "$status" -eq 0 ]
  [ -z "$output" ]

  # Without shared-service mode OpenChamber would start a second OC2 server.
  for content in '{"useGlobalOpenCodeService":false}' '[]' ''; do
    printf '%s' "$content" >"$settings"
    run "$launcher" --port 3415
    [ "$status" -ne 0 ]
  done
  rm "$settings"
  run "$launcher" --port 3415
  [ "$status" -ne 0 ]
  [[ "$output" == *"shared OC2 service; run chezmoi apply"* ]]
}

@test "background service opt-in and subcommands stay unchanged" {
  run env OPENCODE2_BACKGROUND_SERVICE=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX" ]

  run "$WRAPPER" service status
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=service
arg=status" ]
}

@test "missing isolated binary fails clearly" {
  rm "$PREFIX/bin/opencode2"
  run -127 "$WRAPPER" --version
  [ "$status" -eq 127 ]
  [[ "$output" == *"isolated binary not found at $PREFIX/bin/opencode2"* ]]
}

@test "wrapper rejects an npm prefix that resolves back to itself" {
  run timeout 2 env OPENCODE2_NPM_PREFIX="$HOME/.local" "$WRAPPER" --version
  [ "$status" -eq 126 ]
  [ "$status" -ne 124 ]
  [[ "$output" == *"isolated binary resolves to the managed wrapper"* ]]
}

@test "wrapper rejects a symlinked binary that resolves back to itself" {
  local recursive_prefix="$HOME/recursive-prefix"
  mkdir -p "$recursive_prefix/bin"
  ln -s "$WRAPPER" "$recursive_prefix/bin/opencode2"
  run timeout 2 env OPENCODE2_NPM_PREFIX="$recursive_prefix" "$WRAPPER" --version
  [ "$status" -eq 126 ]
  [ "$status" -ne 124 ]
  [[ "$output" == *"isolated binary resolves to the managed wrapper"* ]]
}

@test "installer rejects an npm prefix that contains the managed wrapper" {
  run timeout 2 env INSTALL_AI_OPENCODE=true \
    OPENCODE2_NPM_PREFIX="$HOME/.local" OPENCODE2_WRAPPER="$WRAPPER" \
    bash "$INSTALLER"
  [ "$status" -ne 0 ]
  [ "$status" -ne 124 ]
  [[ "$output" == *"isolated binary resolves to the managed wrapper"* ]]
}

@test "installer rejects a symlinked binary that resolves back to the wrapper" {
  local recursive_prefix="$HOME/installer-recursive-prefix"
  mkdir -p "$recursive_prefix/bin"
  ln -s "$WRAPPER" "$recursive_prefix/bin/opencode2"

  run timeout 2 env INSTALL_AI_OPENCODE=true \
    OPENCODE2_NPM_PREFIX="$recursive_prefix" OPENCODE2_WRAPPER="$WRAPPER" \
    bash "$INSTALLER"

  [ "$status" -ne 0 ]
  [ "$status" -ne 124 ]
  [[ "$output" == *"isolated binary resolves to the managed wrapper"* ]]
}

@test "npm 11 installer leaves the managed wrapper untouched" {
  install_with_npm 11.11.0
}

@test "npm 12 installer permits the CLI postinstall without enabling runtime scripts" {
  install_with_npm 12.0.2
}

@test "CLI overrides are passed to the native configuration loader" {
  mkdir -p "$HOME/.config/opencode"
  printf '%s\n' '{"session":{"sidebar":"show"}}' >"$HOME/.config/opencode/cli.override.json"
  run "$WRAPPER" --version
  [ "$status" -eq 0 ]
  [[ "$output" == *'cli={"session":{"sidebar":"show"}}'* ]]
}

@test "an explicit CLI overlay takes precedence over the local file" {
  mkdir -p "$HOME/.config/opencode"
  printf '%s\n' '{"session":{"sidebar":"hide"}}' >"$HOME/.config/opencode/cli.override.json"
  run env OPENCODE_CLI_CONFIG_CONTENT='{"session":{"sidebar":"show"}}' "$WRAPPER" --version
  [ "$status" -eq 0 ]
  [[ "$output" == *'cli={"session":{"sidebar":"show"}}'* ]]
}

# --- Native attention sound outside tmux ---------------------------------------
# The tmux notifier is silent outside tmux, so the wrapper hands OpenCode its own
# attention.sound, built from notify.yaml. These tests run the wrapper under a
# disposable HOME; TMUX is removed or set explicitly in each.

NOTIFY_SRC_DIR="${BATS_TEST_DIRNAME}/../home/dot_config/notify"

attention_home() {
  command -v yq >/dev/null 2>&1 || skip "yq not installed"
  yq --version 2>/dev/null | grep -qi mikefarah || skip "mikefarah yq not installed"
  command -v python3 >/dev/null 2>&1 || skip "python3 not installed"
  mkdir -p "$HOME/.config/notify/sounds"
  cp "$NOTIFY_SRC_DIR/lib.sh" "$HOME/.config/notify/lib.sh"
  cp "$NOTIFY_SRC_DIR/sounds/silence.mp3" "$HOME/.config/notify/sounds/silence.mp3"
  touch "$HOME/.config/notify/sounds/ping.mp3" "$HOME/.config/notify/sounds/knock.mp3"
  cat >"$HOME/.config/notify/notify.yaml" <<'YAML'
settings:
  volume: 50
integrations:
  opencode:
    sound: ping.mp3
  opencode_permission:
    sound: knock.mp3
  opencode_question:
    sound: ""
YAML
}

# cli_json <output>: the OPENCODE_CLI_CONFIG_CONTENT line the stub binary echoed,
# or empty.
cli_json() { printf '%s\n' "$1" | sed -n 's/^cli=//p'; }

jget() {
  printf '%s' "$1" | python3 -c 'import json, sys
v = json.load(sys.stdin)
for k in sys.argv[1:]:
    v = v[k]
print(v)' "${@:2}"
}

@test "outside tmux an interactive launch exports native attention sound from notify.yaml" {
  attention_home
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER"
  [ "$status" -eq 0 ]
  local cli
  cli=$(cli_json "$output")
  [ -n "$cli" ]
  [ "$(jget "$cli" attention sound)" = True ]
  [ "$(jget "$cli" attention volume)" = 0.5 ]
  [ "$(jget "$cli" attention sounds "done")" = "$HOME/.config/notify/sounds/ping.mp3" ]
  [ "$(jget "$cli" attention sounds subagent_done)" = "$HOME/.config/notify/sounds/silence.mp3" ]
  [ "$(jget "$cli" attention sounds permission)" = "$HOME/.config/notify/sounds/knock.mp3" ]
  [ "$(jget "$cli" attention sounds error)" = "$HOME/.config/notify/sounds/knock.mp3" ]
  # No popups: the wrapper must not turn system notifications on.
  [[ "$cli" != *notifications* ]]
  # The launch itself is unchanged.
  [[ "$output" == *"arg=--standalone"* ]]
}

@test "an empty sound in notify.yaml becomes the shipped silence file" {
  attention_home
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER"
  [ "$(jget "$(cli_json "$output")" attention sounds question)" = "$HOME/.config/notify/sounds/silence.mp3" ]
}

@test "inside tmux the wrapper exports no attention config" {
  attention_home
  run env -u OPENCODE_CLI_CONFIG_CONTENT TMUX=/tmp/tmux-test/default,1,0 "$WRAPPER"
  [ "$status" -eq 0 ]
  [ -z "$(cli_json "$output")" ]
}

@test "non-interactive subcommands do not pay for the attention config" {
  attention_home
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER" --version
  [ "$status" -eq 0 ]
  [ -z "$(cli_json "$output")" ]
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER" models
  [ "$status" -eq 0 ]
  [ -z "$(cli_json "$output")" ]
}

@test "a cli.override.json keeps the wrapper from adding attention config" {
  attention_home
  mkdir -p "$HOME/.config/opencode"
  printf '%s\n' '{"session":{"sidebar":"show"}}' >"$HOME/.config/opencode/cli.override.json"
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(cli_json "$output")" = '{"session":{"sidebar":"show"}}' ]
}

@test "a user-set OPENCODE_CLI_CONFIG_CONTENT is never clobbered" {
  attention_home
  run env -u TMUX OPENCODE_CLI_CONFIG_CONTENT='{"session":{"sidebar":"hide"}}' "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(cli_json "$output")" = '{"session":{"sidebar":"hide"}}' ]
}

@test "the wrapper exports nothing when yq is unavailable" {
  attention_home
  # The resolver memoizes its answer in these two globals; presetting them is the
  # same as having no mikefarah yq anywhere.
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT _NOTIFY_YQ_READY=1 _NOTIFY_YQ= "$WRAPPER"
  [ "$status" -eq 0 ]
  [ -z "$(cli_json "$output")" ]
  [[ "$output" == *"arg=--standalone"* ]]
}

@test "the wrapper exports nothing when notify.yaml is missing" {
  attention_home
  rm "$HOME/.config/notify/notify.yaml"
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER"
  [ "$status" -eq 0 ]
  [ -z "$(cli_json "$output")" ]
}

@test "the wrapper exports nothing when the notify library or silence file is missing" {
  attention_home
  rm "$HOME/.config/notify/sounds/silence.mp3"
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER"
  [ "$status" -eq 0 ]
  [ -z "$(cli_json "$output")" ]
  rm "$HOME/.config/notify/lib.sh"
  run env -u TMUX -u OPENCODE_CLI_CONFIG_CONTENT "$WRAPPER"
  [ "$status" -eq 0 ]
  [ -z "$(cli_json "$output")" ]
}

@test "local launch overrides can select a server before standalone routing" {
  mkdir -p "$HOME/.config/opencode"
  cat >"$HOME/.config/opencode/override.zsh" <<'OVERRIDE'
if [[ "$interactive" == true && "$explicit_server" == false ]]; then
  exec "$binary" --server https://example.invalid "$@"
fi
OVERRIDE
  run "$WRAPPER" "two words"
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=--server
arg=https://example.invalid
arg=two words" ]
  run "$WRAPPER" --standalone
  [ "$status" -eq 0 ]
  [ "$output" = "prefix=$PREFIX
arg=--standalone" ]
}

@test "a failed local override prevents launching with partial settings" {
  mkdir -p "$HOME/.config/opencode"
  printf 'return 7\n' >"$HOME/.config/opencode/override.zsh"
  run "$WRAPPER"
  [ "$status" -eq 7 ]
  [ -z "$output" ]
}

legacy_release_link() {
  local release="$PREFIX/releases/2.0.7/bin"
  mkdir -p "$release"
  mv "$PREFIX/bin/opencode2" "$release/opencode2"
  ln -s "$release/opencode2" "$PREFIX/bin/opencode2"
}

@test "installer migrates legacy release links without forcing npm" {
  legacy_release_link
  local old_target
  old_target="$(readlink "$PREFIX/bin/opencode2")"
  export NPM_REQUIRE_FREE_BIN=1
  install_with_npm 11.11.0
  [ -x "$old_target" ]
  [ ! -L "$PREFIX/bin/opencode2" ]
}

@test "failed npm migration restores the previous executable link" {
  legacy_release_link
  local old_target
  old_target="$(readlink "$PREFIX/bin/opencode2")"
  export NPM_CLI_FAIL=1
  install_with_npm 11.11.0 1
  [ "$(readlink "$PREFIX/bin/opencode2")" = "$old_target" ]
  [ -x "$PREFIX/bin/opencode2" ]
  [[ "$output" == *"restored the previous release link"* ]]
}

@test "failed runtime migration restores the link after npm creates a new binary" {
  legacy_release_link
  local old_target
  old_target="$(readlink "$PREFIX/bin/opencode2")"
  export NPM_RUNTIME_FAIL=1
  install_with_npm 11.11.0 1
  [ "$(readlink "$PREFIX/bin/opencode2")" = "$old_target" ]
  [ -x "$PREFIX/bin/opencode2" ]
  [[ "$output" == *"restored the previous release link"* ]]
}

# legacy_trees: what the pre-npm installer left in the prefix, named like its
# releases (<version>-<epoch>.<pid>), plus a directory it never created.
LEGACY_ID=2.0.7-1790000000.123

legacy_trees() {
  mkdir -p "$PREFIX/releases/$LEGACY_ID/bin" "$PREFIX/releases/.stage.abc" \
    "$PREFIX/releases/keep-me" \
    "$PREFIX/plugin-runtime/releases/$LEGACY_ID/node_modules/@opencode/plugin" \
    "$PREFIX/plugin-runtime/releases/previous-$LEGACY_ID/@opencode/plugin"
  : >"$PREFIX/releases/$LEGACY_ID/bin/opencode2"
}

@test "a successful install removes only the legacy release trees" {
  legacy_trees
  install_with_npm 11.11.0
  [ ! -e "$PREFIX/releases/$LEGACY_ID" ]
  [ ! -e "$PREFIX/releases/.stage.abc" ]
  [ ! -e "$PREFIX/plugin-runtime" ]
  [ -d "$PREFIX/releases/keep-me" ]
  [ -x "$PREFIX/bin/opencode2" ]
}

@test "a failed install keeps the legacy release trees" {
  legacy_trees
  NPM_CLI_FAIL=1 install_with_npm 11.11.0 1
  [ -d "$PREFIX/releases/$LEGACY_ID" ]
  [ -d "$PREFIX/plugin-runtime/releases/$LEGACY_ID" ]
  [ -d "$PREFIX/plugin-runtime/releases/previous-$LEGACY_ID" ]
}

@test "a migrating install keeps the release it left until the next one succeeds" {
  mkdir -p "$PREFIX/releases/$LEGACY_ID/bin"
  mv "$PREFIX/bin/opencode2" "$PREFIX/releases/$LEGACY_ID/bin/opencode2"
  ln -s "$PREFIX/releases/$LEGACY_ID/bin/opencode2" "$PREFIX/bin/opencode2"
  NPM_REQUIRE_FREE_BIN=1 install_with_npm 11.11.0
  [ -x "$PREFIX/releases/$LEGACY_ID/bin/opencode2" ]

  install_with_npm 11.11.0
  [ ! -e "$PREFIX/releases" ]
}

@test "an install that replaces a runtime link keeps the old runtime tree" {
  legacy_trees
  mkdir -p "$HOME/.config/opencode"
  ln -s "$PREFIX/plugin-runtime/releases/$LEGACY_ID/node_modules" "$HOME/.config/opencode/node_modules"
  install_with_npm 11.11.0
  [ ! -L "$HOME/.config/opencode/node_modules" ]
  [ -d "$PREFIX/plugin-runtime/releases/$LEGACY_ID/node_modules" ]
}

# --- Agent temp directory --------------------------------------------------------
# The wrapper points TMPDIR at <agent workspace>/tmp, because OpenCode derives its
# own temp dir from os.tmpdir(), and prunes old entries there in the background.
# setup() gives every test a disposable workspace ($HOME/agents) and a disposable
# "system" temp dir ($TMPDIR).

tmp_env() { # <output> <name>: the tmpdir= or buntmp= line the stub echoed
  printf '%s\n' "$1" | sed -n "s/^$2=//p"
}

mode_of() {
  stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"
}

# wait_gone <path>...: poll until every path is gone (the prune is detached).
wait_gone() {
  local _ path pending
  for _ in $(seq 1 50); do
    pending=false
    for path in "$@"; do
      if [ -e "$path" ] || [ -L "$path" ]; then pending=true; fi
    done
    [ "$pending" = false ] && return 0
    sleep 0.1
  done
  return 1
}

age() { # age <path>...: set an mtime well past the default 7 days, without following links
  touch -h -t 202001010000 "$@"
}

@test "agent tmp: interactive launches use a private tmp in the agent workspace" {
  local systmp="$TMPDIR"
  run env TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$HOME/agents/tmp" ]
  # Bun's native-library cache stays in the original temp dir.
  [ "$(tmp_env "$output" buntmp)" = "$systmp" ]
  [ -d "$HOME/agents/tmp" ]
  [ "$(mode_of "$HOME/agents/tmp")" = 700 ]
  [[ "$output" != *'opencode2:'* ]]
  [[ "$output" == *'arg=--standalone'* ]]
}

@test "agent tmp: servers, runs, and updates inherit it; version and help probes do not" {
  local mode
  for mode in serve "run hello" update "--server http://127.0.0.1:4096" --standalone; do
    # shellcheck disable=SC2086
    run env TEST_TMP_ENV=true "$WRAPPER" $mode
    [ "$status" -eq 0 ]
    [ "$(tmp_env "$output" tmpdir)" = "$HOME/agents/tmp" ]
  done
  for mode in --version -v --help -h; do
    rmdir "$HOME/agents/tmp" 2>/dev/null || true
    run env TEST_TMP_ENV=true "$WRAPPER" "$mode"
    [ "$status" -eq 0 ]
    [ "$(tmp_env "$output" tmpdir)" = "$TMPDIR" ]
    [ ! -e "$HOME/agents/tmp" ]
  done
}

@test "agent tmp: an unset DOTFILES_AGENTS_DIR falls back to \$HOME/agents" {
  run env -u DOTFILES_AGENTS_DIR TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$HOME/agents/tmp" ]

  mkdir -p "$HOME/custom-agents"
  run env DOTFILES_AGENTS_DIR="$HOME/custom-agents/" TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$HOME/custom-agents/tmp" ]
}

@test "agent tmp: a missing or relative workspace leaves TMPDIR alone and says why" {
  run env DOTFILES_AGENTS_DIR="$HOME/missing" TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$TMPDIR" ]
  [ "$(tmp_env "$output" buntmp)" = unset ]
  [[ "$output" == *"agent workspace $HOME/missing is missing"* ]]
  # The wrapper never creates the workspace root; apply does.
  [ ! -e "$HOME/missing" ]

  run env DOTFILES_AGENTS_DIR=agents TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$TMPDIR" ]
  [[ "$output" == *'not an absolute path'* ]]
}

@test "agent tmp: a symlinked or non-directory tmp is refused" {
  mkdir -p "$HOME/elsewhere"
  ln -s "$HOME/elsewhere" "$HOME/agents/tmp"
  run env TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$TMPDIR" ]
  [[ "$output" == *'is not a directory you own and can write'* ]]

  rm "$HOME/agents/tmp"
  : >"$HOME/agents/tmp"
  run env TEST_TMP_ENV=true "$WRAPPER"
  [ "$(tmp_env "$output" tmpdir)" = "$TMPDIR" ]
  [ -f "$HOME/agents/tmp" ]
}

@test "agent tmp: override.zsh can still choose another TMPDIR" {
  mkdir -p "$HOME/.config/opencode" "$HOME/own-tmp"
  printf 'export TMPDIR=%q\n' "$HOME/own-tmp" >"$HOME/.config/opencode/override.zsh"
  run env TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$HOME/own-tmp" ]
}

@test "agent tmp: the prune removes only old entries inside tmp" {
  local tmp="$HOME/agents/tmp" outside="$HOME/agents/scripts"
  mkdir -m 700 "$tmp"
  mkdir -p "$outside" "$tmp/opencode" "$tmp/old-empty" "$tmp/busy" "$tmp/old-full"
  : >"$outside/keep.sh"
  : >"$tmp/old.txt"
  : >"$tmp/new.txt"
  : >"$tmp/busy/new.txt"
  : >"$tmp/old-full/old.txt"
  : >"$tmp/old-full/new.txt"
  ln -s "$outside/keep.sh" "$tmp/old-link"
  ln -s "$outside" "$tmp/old-dir-link"
  age "$outside/keep.sh" "$outside" "$tmp/old.txt" "$tmp/old-full/old.txt" \
    "$tmp/old-link" "$tmp/old-dir-link" "$tmp/opencode" "$tmp/old-empty" "$tmp/old-full"

  run "$WRAPPER"
  [ "$status" -eq 0 ]
  wait_gone "$tmp/old.txt" "$tmp/old-full/old.txt" "$tmp/old-link" "$tmp/old-dir-link" "$tmp/old-empty"

  # Recent files, directories with recent contents, and OpenCode's own directory stay.
  [ -f "$tmp/new.txt" ]
  [ -f "$tmp/busy/new.txt" ]
  [ -f "$tmp/old-full/new.txt" ]
  [ -d "$tmp/opencode" ]
  # Links were removed as links; their old targets outside tmp are untouched.
  [ -f "$outside/keep.sh" ]
  [ -d "$outside" ]
  [ -d "$tmp" ]
}

@test "agent tmp: the prune age is configurable and 0 turns it off" {
  local tmp="$HOME/agents/tmp" two_days
  mkdir -m 700 "$tmp"
  : >"$tmp/kept.txt"
  age "$tmp/kept.txt"
  run env OPENCODE2_TMP_MAX_AGE_DAYS=0 "$WRAPPER"
  [ "$status" -eq 0 ]
  sleep 1
  [ -f "$tmp/kept.txt" ]

  run env OPENCODE2_TMP_MAX_AGE_DAYS=soon TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [[ "$output" == *'must be a whole number of days'* ]]
  # A bad age skips the prune, not the redirect.
  [ "$(tmp_env "$output" tmpdir)" = "$tmp" ]
  sleep 1
  [ -f "$tmp/kept.txt" ]

  # A file two days old survives the default but not a one-day limit.
  two_days=$(date -v-2d +%Y%m%d%H%M 2>/dev/null || date -d '2 days ago' +%Y%m%d%H%M)
  : >"$tmp/two-days.txt"
  touch -t "$two_days" "$tmp/two-days.txt"
  run "$WRAPPER"
  sleep 1
  [ -f "$tmp/two-days.txt" ]
  run env OPENCODE2_TMP_MAX_AGE_DAYS=1 "$WRAPPER"
  wait_gone "$tmp/two-days.txt" "$tmp/kept.txt"
}

@test "agent tmp: a workspace at \$HOME is used but never pruned" {
  mkdir -m 700 "$HOME/tmp"
  : >"$HOME/tmp/mine.txt"
  age "$HOME/tmp/mine.txt"
  run env DOTFILES_AGENTS_DIR="$HOME" TEST_TMP_ENV=true "$WRAPPER"
  [ "$status" -eq 0 ]
  [ "$(tmp_env "$output" tmpdir)" = "$HOME/tmp" ]
  [[ "$output" == *'not pruning'* ]]
  sleep 1
  [ -f "$HOME/tmp/mine.txt" ]
}
