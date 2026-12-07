#!/usr/bin/env bats
# tests/test_ghostty_hotkey.bats
# The ghostty-hotkey login agent (macOS): starts Ghostty windowless at login and
# builds/runs the Carbon fallback for Cmd+` during Secure Input. The wrapper runs
# against stub open, xcode-select, and xcrun in a disposable home, so nothing
# launches Ghostty or compiles for real. The Swift type-check needs macOS with
# the Command Line Tools and is skipped elsewhere.

bats_require_minimum_version 1.5.0

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/.." && pwd)"
SOURCE_ROOT="$REPO_ROOT/home"
WRAPPER_SRC="$SOURCE_ROOT/dot_local/bin/executable_ghostty-hotkey"
SWIFT_SRC="$SOURCE_ROOT/dot_local/share/dotfiles/ghostty-hotkey/readonly_main.swift"
PLIST_SRC="$SOURCE_ROOT/Library/LaunchAgents/io.github.crag-h4k.dotfiles.ghostty-hotkey.plist.tmpl"

setup() {
  export HOME="$BATS_TEST_TMPDIR/home"
  export CALLS="$BATS_TEST_TMPDIR/calls"
  STUBS="$BATS_TEST_TMPDIR/stubs"
  mkdir -p "$STUBS" "$HOME/.local/share/dotfiles/ghostty-hotkey"
  : > "$CALLS"

  cat > "$STUBS/open" <<'SH'
#!/bin/sh
printf 'open %s\n' "$*" >> "$CALLS"
SH
  # Prints the selected developer folder, like the real one, whether or not it
  # still exists.
  export DEVELOPER_FOLDER="$BATS_TEST_TMPDIR/CommandLineTools"
  mkdir -p "$DEVELOPER_FOLDER"
  cat > "$STUBS/xcode-select" <<'SH'
#!/bin/sh
[ "${NO_CLT:-0}" = 1 ] && exit 2
echo "$DEVELOPER_FOLDER"
SH
  # Stands in for `xcrun swiftc -O -o OUT SRC`: the "build" prints the first
  # line of the source it was built from.
  cat > "$STUBS/xcrun" <<'SH'
#!/bin/sh
printf 'xcrun %s\n' "$*" >> "$CALLS"
[ "${XCRUN_FAIL:-0}" = 1 ] && exit 1
printf '#!/bin/sh\necho "built from %s"\n' "$(head -n 1 "$5")" > "$4"
chmod +x "$4"
SH
  chmod +x "$STUBS"/*
  export PATH="$STUBS:$PATH"

  CACHE="$HOME/Library/Caches/io.github.crag-h4k.dotfiles/ghostty-hotkey"
  write_source v1
}

write_source() {
  printf '// %s\n' "$1" > "$HOME/.local/share/dotfiles/ghostty-hotkey/main.swift"
}

run_wrapper() {
  command -v zsh >/dev/null 2>&1 || skip "zsh is not installed"
  run zsh "$WRAPPER_SRC"
}

builds() {
  grep -c '^xcrun swiftc -O -o ' "$CALLS" || true
}

@test "first run starts Ghostty windowless, builds once, and reuses the build" {
  run_wrapper
  [ "$status" -eq 0 ]
  [[ "$output" == *"built from // v1"* ]]
  grep -qxF 'open -g -b com.mitchellh.ghostty --args --initial-window=false' "$CALLS"
  [ "$(builds)" -eq 1 ]
  [ -f "$CACHE/source.sha256" ]

  run_wrapper
  [ "$status" -eq 0 ]
  [[ "$output" == *"built from // v1"* ]]
  [ "$(builds)" -eq 1 ]
}

@test "a source change rebuilds, and a failed rebuild keeps the previous build" {
  run_wrapper
  [ "$status" -eq 0 ]

  write_source v2
  run_wrapper
  [ "$status" -eq 0 ]
  [[ "$output" == *"built from // v2"* ]]
  [ "$(builds)" -eq 2 ]

  write_source v3
  XCRUN_FAIL=1 run_wrapper
  [ "$status" -eq 0 ]
  [[ "$output" == *"running the previous build"* ]]
  [[ "$output" == *"built from // v2"* ]]
  [ ! -e "$CACHE/ghostty-hotkey.new" ]
}

@test "a failed first build exits 0 so launchd does not restart it" {
  XCRUN_FAIL=1 run_wrapper
  [ "$status" -eq 0 ]
  [[ "$output" == *"build failed"* ]]
  [ ! -e "$CACHE/ghostty-hotkey" ]
}

@test "without the Command Line Tools it still starts Ghostty and never calls xcrun" {
  NO_CLT=1 run_wrapper
  [ "$status" -eq 0 ]
  [[ "$output" == *"no Command Line Tools"* ]]
  grep -q '^open ' "$CALLS"
  run ! grep -q '^xcrun ' "$CALLS"
}

@test "a selected developer folder that was deleted counts as no Command Line Tools" {
  # xcode-select -p keeps printing a removed selection and exits 0; calling
  # xcrun then would put the installer dialog up at every login.
  DEVELOPER_FOLDER="$BATS_TEST_TMPDIR/removed/CommandLineTools" run_wrapper
  [ "$status" -eq 0 ]
  [[ "$output" == *"no Command Line Tools"* ]]
  grep -q '^open ' "$CALLS"
  run ! grep -q '^xcrun ' "$CALLS"
}

@test "agent files follow the ghostty selection on macOS and the old open agent is removed" {
  local config="${BATS_TEST_TMPDIR}/chezmoi.toml" target
  printf '[data]\n' > "$config"

  for target in \
    Library/LaunchAgents/io.github.crag-h4k.dotfiles.ghostty-hotkey.plist \
    .local/bin/ghostty-hotkey \
    .local/share/dotfiles/ghostty-hotkey; do
    run chezmoi execute-template --source "$REPO_ROOT" --config "$config" \
      --override-data '{"chezmoi":{"os":"darwin"}}' < "$SOURCE_ROOT/.chezmoiignore"
    [ "$status" -eq 0 ]
    [[ "$output" != *$'\n'"$target"$'\n'* ]]

    run chezmoi execute-template --source "$REPO_ROOT" --config "$config" \
      --override-data '{"chezmoi":{"os":"linux"}}' < "$SOURCE_ROOT/.chezmoiignore"
    [ "$status" -eq 0 ]
    [[ "$output" == *$'\n'"$target"$'\n'* ]]

    run chezmoi execute-template --source "$REPO_ROOT" --config "$config" \
      --override-data '{"chezmoi":{"os":"darwin"},"components":{"terminal":{"ghostty":false}}}' \
      < "$SOURCE_ROOT/.chezmoiignore"
    [ "$status" -eq 0 ]
    [[ "$output" == *$'\n'"$target"$'\n'* ]]
  done

  # The hotkey agent starts Ghostty now; the old /usr/bin/open agent must go.
  [ ! -e "$SOURCE_ROOT/Library/LaunchAgents/io.github.crag-h4k.dotfiles.ghostty.plist" ]
  run chezmoi execute-template --source "$REPO_ROOT" --config "$config" \
    --override-data '{"chezmoi":{"os":"darwin"}}' < "$SOURCE_ROOT/.chezmoiremove"
  [ "$status" -eq 0 ]
  [[ "$output" == *$'\nLibrary/LaunchAgents/io.github.crag-h4k.dotfiles.ghostty.plist\n'* ]]
}

@test "agent plist runs the wrapper, restarts it only after a failure, and logs" {
  local config="${BATS_TEST_TMPDIR}/chezmoi.toml"
  printf '[data]\n' > "$config"
  run chezmoi execute-template --source "$REPO_ROOT" --config "$config" \
    --override-data '{"chezmoi":{"os":"darwin","homeDir":"/Users/example"}}' < "$PLIST_SRC"
  [ "$status" -eq 0 ]
  printf '%s\n' "$output" > "${BATS_TEST_TMPDIR}/hotkey.plist"
  if command -v plutil >/dev/null 2>&1; then
    run plutil -lint "${BATS_TEST_TMPDIR}/hotkey.plist"
    [ "$status" -eq 0 ]
  fi
  run python3 - "${BATS_TEST_TMPDIR}/hotkey.plist" <<'PY'
import plistlib
import sys

with open(sys.argv[1], "rb") as handle:
    agent = plistlib.load(handle)

# The wrapper itself is the program, so Login Items lists it as ghostty-hotkey.
assert agent["ProgramArguments"] == ["/Users/example/.local/bin/ghostty-hotkey"]
assert agent["RunAtLoad"] is True
# Exit 0 means nothing to run (no developer tools, chord taken); do not loop.
assert agent["KeepAlive"] == {"SuccessfulExit": False}
assert agent["LimitLoadToSessionType"] == "Aqua"
assert agent["StandardOutPath"] == "/Users/example/Library/Logs/ghostty-hotkey.log"
PY
  [ "$status" -eq 0 ]
  [ "$(head -n 1 "$WRAPPER_SRC")" = '#!/bin/zsh' ]
}

@test "the Carbon fallback registers the chord Ghostty binds globally on macOS" {
  local config="${BATS_TEST_TMPDIR}/chezmoi.toml"
  printf '[data]\n' > "$config"
  run chezmoi execute-template --source "$REPO_ROOT" --config "$config" \
    --override-data '{"chezmoi":{"os":"darwin"}}' < "$SOURCE_ROOT/dot_config/ghostty/config.tmpl"
  [ "$status" -eq 0 ]
  # Ghostty's tap stays the first handler; the helper only catches its misses.
  [[ "$output" == *$'\nkeybind = global:cmd+grave_accent=toggle_quick_terminal\n'* ]]
  grep -q 'let hotKeyCode = UInt32(kVK_ANSI_Grave)$' "$SWIFT_SRC"
  grep -q 'let hotKeyModifiers = UInt32(cmdKey)$' "$SWIFT_SRC"
}

@test "the Swift helper type-checks against the macOS SDK" {
  [ "$(uname -s)" = Darwin ] || skip "needs macOS"
  # Probe the developer directory first: a bare xcrun opens the installer dialog.
  /usr/bin/xcode-select -p >/dev/null 2>&1 || skip "no Command Line Tools"
  cp "$SWIFT_SRC" "$BATS_TEST_TMPDIR/main.swift"
  run /usr/bin/xcrun swiftc -typecheck "$BATS_TEST_TMPDIR/main.swift"
  [ "$status" -eq 0 ]
}
