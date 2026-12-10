#!/usr/bin/env bats
# tests/test_palette_init.bats
# Exercise the palette selection + validation in home/.chezmoi.toml.tmpl the way a real
# `chezmoi init` renders it: via `chezmoi execute-template --init` (the same engine
# init uses, and the pattern scripts/validate-templates.sh already relies on). A
# full `chezmoi init` cannot run headless here - its component promptStringOnce
# opens /dev/tty on first init with no persisted value - so execute-template --init
# is the deterministic, side-effect-free way to drive the same template logic.
# DOTFILES_INSTALL_MODE=configs always, so no path can reach a real package install.
#
# The picker itself needs a terminal, so its tests run the same template through
# tests/ctty_run.py (a controlling pty on any host) with a stub `gum` on PATH that
# records the rows it is given and answers like Gum does: with the color stripped.
# Typed-menu tests drop gum from PATH and answer through chezmoi's prompt simulation.

CHEZMOI_DIR="$(cd "${BATS_TEST_DIRNAME}/.." && pwd)"
CONFIG_TMPL="${CHEZMOI_DIR}/home/.chezmoi.toml.tmpl"
CATALOG="${CHEZMOI_DIR}/home/.chezmoidata/palettes.yaml"
CTTY="${BATS_TEST_DIRNAME}/ctty_run.py"
ESC=$'\033'
BLOCK=$(printf '\342\226\210')

setup() {
  command -v chezmoi >/dev/null 2>&1 || skip "chezmoi not installed"
  # A commit hook exports these; chezmoi init shells out to Git.
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY \
    GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR GIT_PREFIX \
    GIT_INDEX_VERSION GIT_CONFIG_PARAMETERS
  unset DOTFILES_NO_TUI DOTFILES_PALETTE DOTFILES_PACKAGE_UPDATE COLORTERM NO_COLOR
  SEED="${BATS_TEST_TMPDIR}/seed.toml"
  TEST_HOME="${BATS_TEST_TMPDIR}/home"
  STUBS="${BATS_TEST_TMPDIR}/stubs"
  TTY_LOG="${BATS_TEST_TMPDIR}/tty.log"
  mkdir -p "$TEST_HOME"
}

# render_palette <DOTFILES_PALETTE value> [seed palette in config]
# componentSelection is pre-seeded so the component promptStringOnce returns it
# instead of trying to open a TTY; DOTFILES_NO_TUI keeps the palette prompt off.
render_palette() {
  {
    # Include the colorscheme action (7); DOTFILES_PALETTE is intentionally
    # ignored unless that one-shot action is selected.
    printf '[data]\n    componentSelection = "1 2 3 7"\n'
    if [ -n "${2:-}" ]; then
      printf '    palette = "%s"\n' "$2"
    fi
  } > "$SEED"
  # --source is required: the config template includes the shared dotfiles-dir
  # template, which real init finds in the checked-out source.
  run env DOTFILES_NO_TUI=1 DOTFILES_INSTALL_MODE=configs DOTFILES_PALETTE="$1" \
    chezmoi execute-template --init --source "$CHEZMOI_DIR" --config "$SEED" < "$CONFIG_TMPL"
}

@test "palette: valid ID renders as-is" {
  render_palette "catppuccin-mocha"
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "catppuccin-mocha"'* ]]
}

@test "palette: friendly name with spaces/casing normalizes to the ID" {
  render_palette "Tokyo Night"
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "tokyo-night"'* ]]
}

@test "palette: mixed-case ID with underscores normalizes" {
  render_palette "Gruvbox_Dark"
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "gruvbox-dark"'* ]]
}

@test "palette: numbered selection resolves without typing an ID" {
  render_palette "14"
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "onedark"'* ]]
}

@test "palette: invalid input fails loudly (no silent fallback)" {
  render_palette "boguspalette"
  [ "$status" -ne 0 ]
  [[ "$output" == *"Unknown palette"* ]]
  [[ "$output" != *'palette = "dracula"'* ]]
}

@test "palette: no input with no persisted value falls back to dracula" {
  render_palette ""
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "dracula"'* ]]
}

@test "palette: no input falls back to the persisted value" {
  render_palette "" "gruvbox-dark"
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "gruvbox-dark"'* ]]
}

# --- the catalog ------------------------------------------------------------

@test "palette: every catalog ID is a valid DOTFILES_PALETTE value" {
  command -v yq >/dev/null 2>&1 || skip "yq not installed"
  local id count=0
  for id in $(yq '.paletteOrder[]' "$CATALOG"); do
    render_palette "$id"
    [ "$status" -eq 0 ]
    [[ "$output" == *"palette = \"$id\""* ]]
    count=$((count + 1))
  done
  [ "$count" -eq 21 ]
}

@test "palette: the added schemes are selectable by number and keep their positions" {
  render_palette "16"
  [[ "$output" == *'palette = "tokyo-night-moon"'* ]]
  render_palette "21"
  [[ "$output" == *'palette = "material-palenight"'* ]]
  render_palette "22"
  [ "$status" -ne 0 ]
  [[ "$output" == *"Unknown palette"* ]]
}

@test "palette: the picker data in the config template matches the committed catalog" {
  command -v python3 >/dev/null 2>&1 || skip "python3 not available"
  run python3 - "$CHEZMOI_DIR" <<'PY'
import importlib.util
import os
import re
import sys

repo = sys.argv[1]


def load(name):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), os.path.join(repo, "scripts", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load("build-palettes")
order, palettes = load("build-opencode-theme").parse_catalog(
    os.path.join(repo, "home", ".chezmoidata", "palettes.yaml"))
entries = [{"id": i, "name": palettes[i]["name"], "colors": palettes[i]["colors"]} for i in order]
text = open(os.path.join(repo, "home", ".chezmoi.toml.tmpl"), encoding="utf-8").read()
region = re.search(r"\{\{- /\* " + build.BEGIN + r".*?" + build.END + r" \*/ -\}\}", text, re.DOTALL)
if region.group(0) != build.emit_palettedefs(entries):
    sys.exit("picker data in .chezmoi.toml.tmpl differs from palettes.yaml; run scripts/build-palettes.py")
print(len(entries))
PY
  [ "$status" -eq 0 ]
  [ "$output" = 21 ]
}

@test "palette: the generator drift gate passes when the schemes are checked out" {
  [ -n "$(ls -A "$CHEZMOI_DIR/vendor/tinted-schemes" 2>/dev/null)" ] || skip "vendor/tinted-schemes submodule not initialized"
  run python3 "$CHEZMOI_DIR/scripts/build-palettes.py" --check
  [ "$status" -eq 0 ]
  [[ "$output" == *"up to date"* ]]
}

# --- the picker rows --------------------------------------------------------

# rgb_of <palette id> <color key>: the "r;g;b" the catalog holds for that color.
rgb_of() {
  local hex
  hex=$(PAL="$1" KEY="$2" yq -r '.palettes[strenv(PAL)].colors[strenv(KEY)]' "$CATALOG")
  printf '%d;%d;%d' "0x${hex:1:2}" "0x${hex:3:2}" "0x${hex:5:2}"
}

# need_pty: the picker tests drive a pty from Python and read the catalog with yq.
need_pty() {
  command -v python3 >/dev/null 2>&1 || skip "python3 not available for the pty harness"
  command -v yq >/dev/null 2>&1 || skip "yq not installed"
  write_gum_stub
}

# write_gum_stub: a gum stand-in. Only `filter` does anything: it saves the rows it was
# given, one per line, in $STUBS/rows.<n> and answers like the real one,
#   GUM_STUB_ANSWER  prints that text as the choice (Gum 2.x strips the color from it)
#   GUM_STUB_RAW     prints the row for that palette ID as given, escapes included
#                    (what Gum 0.14 may do)
# and with neither set it is Esc: no output. Any other subcommand prints nothing, so
# the component and submenu pickers fall through to the seeded selections.
write_gum_stub() {
  mkdir -p "$STUBS"
  cat > "$STUBS/gum" <<'STUB'
#!/bin/sh
dir=${GUM_STUB_DIR:?GUM_STUB_DIR is required}
sub=$1
shift
[ "$sub" = filter ] || exit 0
n=$(($(cat "$dir/n.filter" 2>/dev/null || echo 0) + 1))
printf '%s' "$n" >"$dir/n.filter"
: >"$dir/rows.$n"
while [ $# -gt 0 ]; do
  case $1 in
    --header | --placeholder) shift ;;
    --*) ;;
    *) printf '%s\n' "$1" >>"$dir/rows.$n" ;;
  esac
  shift
done
if [ -n "${GUM_STUB_RAW-}" ]; then
  while IFS= read -r line; do
    case $line in *"($GUM_STUB_RAW)") printf '%s' "$line" ;; esac
  done <"$dir/rows.$n"
elif [ -n "${GUM_STUB_ANSWER-}" ]; then
  printf '%s' "$GUM_STUB_ANSWER"
fi
STUB
  chmod +x "$STUBS/gum"
}

# seed_pick [palette]: the theme action (7) selected, so the picker opens; the saved
# palette, when given, is the current theme.
seed_pick() {
  {
    printf '[data]\n    componentSelection = "1 2 3 7"\n'
    if [ -n "${1:-}" ]; then printf '    palette = "%s"\n' "$1"; fi
  } > "$SEED"
}

# render_pick [VAR=value...]: render the init template with a controlling pty and tty
# stdin, so the Gum picker opens, with the stub gum first on PATH. The terminal is a
# truecolor-less xterm-256color unless a VAR says otherwise; what was written to the
# terminal lands in $TTY_LOG.
render_pick() {
  rm -f "$STUBS"/n.filter "$STUBS"/rows.*
  run env HOME="$TEST_HOME" PATH="$STUBS:/usr/bin:/bin" DOTFILES_INSTALL_MODE=configs \
    TERM=xterm-256color GUM_STUB_DIR="$STUBS" CTTY_LOG="$TTY_LOG" CTTY_TIMEOUT=30 "$@" \
    python3 "$CTTY" --stdin-tty "$(command -v chezmoi)" execute-template --init --file \
    --source "$CHEZMOI_DIR" --config "$SEED" "$CONFIG_TMPL" </dev/null
}

# render_typed <answer number or empty> <current palette name> [VAR=value...]: no gum on
# PATH, so the typed menu prints its list and asks the short prompt, answered here
# through chezmoi's prompt simulation (which needs the prompt text to match exactly).
render_typed() {
  local answer="$1" name="$2" typed_path="$BATS_TEST_TMPDIR/no-gum"
  shift 2
  mkdir -p "$typed_path"
  ln -sf /bin/sh "$typed_path/sh"
  ln -sf "$(command -v python3)" "$typed_path/python3"
  run env HOME="$TEST_HOME" PATH="$typed_path" DOTFILES_INSTALL_MODE=configs \
    TERM=xterm-256color CTTY_LOG="$TTY_LOG" CTTY_TIMEOUT=30 "$@" \
    python3 "$CTTY" --stdin-tty "$(command -v chezmoi)" execute-template --init --file \
    -p "Enter a number; press Enter to keep ${name}=${answer}" \
    --source "$CHEZMOI_DIR" --config "$SEED" "$CONFIG_TMPL" </dev/null
}

# row_of <palette id>...: the row Gum was given for each palette, found by its trailing "(id)".
row_of() {
  local id
  for id in "$@"; do
    awk -v want="($id)" 'substr($0, length($0) - length(want) + 1) == want' "$STUBS/rows.1"
  done
}

@test "picker rows: truecolor draws each theme on its own background, then the plain id" {
  need_pty
  seed_pick
  render_pick COLORTERM=truecolor
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "dracula"'* ]]
  [ "$(wc -l < "$STUBS/rows.1" | tr -d ' ')" -eq 21 ]

  local row fg bg red purple
  row=$(row_of dracula)
  fg=$(rgb_of dracula foreground)
  bg=$(rgb_of dracula background)
  red=$(rgb_of dracula red)
  purple=$(rgb_of dracula purple)
  # The name in its foreground on its background, padded to the longest name.
  [[ "$row" == "${ESC}[38;2;${fg};48;2;${bg}m Dracula "*" "* ]]
  [[ "$row" == *"${ESC}[38;2;${red}m${BLOCK}${BLOCK}${ESC}[38;2;"* ]]
  [[ "$row" == *"${ESC}[38;2;${purple}m${BLOCK}${BLOCK} ${ESC}[0m (dracula)" ]]
  # Seven accents, two blocks each.
  [ "$(printf '%s' "$row" | sed "s/${BLOCK}${BLOCK}/X/g" | tr -cd X | wc -c | tr -d ' ')" -eq 7 ]
  # Every row ends in the plain id with nothing after it.
  [ "$(row_of dracula monokai gruvbox-dark | wc -l | tr -d ' ')" -eq 3 ]
  [[ "$(row_of gruvbox-dark)" != *"(gruvbox-dark-hard)" ]]
}

@test "picker rows: 24bit counts as truecolor" {
  need_pty
  seed_pick
  render_pick COLORTERM=24bit
  [ "$status" -eq 0 ]
  [[ "$(row_of monokai)" == "${ESC}[38;2;"* ]]
}

@test "picker rows: without COLORTERM the rows use the precomputed xterm-256 indexes" {
  need_pty
  seed_pick
  render_pick
  [ "$status" -eq 0 ]
  local row
  row=$(row_of dracula)
  # Dracula #282a36 on #f8f8f2: the gray ramp's 236 and the cube's 255; red #ff5555 is 203.
  [[ "$row" == "${ESC}[38;5;255;48;5;236m Dracula "* ]]
  [[ "$row" == *"${ESC}[38;5;203m${BLOCK}${BLOCK}"* ]]
  [[ "$row" == *" ${ESC}[0m (dracula)" ]]
  [[ "$row" != *"38;2;"* ]]
  [[ "$row" != *"48;2;"* ]]
}

@test "picker rows: Gum under screen or tmux gets 256-color rows even when COLORTERM says truecolor" {
  need_pty
  seed_pick
  render_pick COLORTERM=truecolor TERM=tmux-256color
  [ "$status" -eq 0 ]
  [[ "$(row_of dracula)" == "${ESC}[38;5;255;48;5;236m Dracula "* ]]
  render_pick COLORTERM=truecolor TERM=screen-256color
  [[ "$(row_of dracula)" == "${ESC}[38;5;255;48;5;236m Dracula "* ]]
}

@test "picker rows: NO_COLOR or TERM=dumb leave plain text with no escapes" {
  need_pty
  seed_pick
  render_pick COLORTERM=truecolor NO_COLOR=1
  [ "$status" -eq 0 ]
  [ "$(row_of dracula)" = "Dracula (dracula)" ]
  [ "$(sed -n 2p "$STUBS/rows.1")" = "Catppuccin Mocha (catppuccin-mocha)" ]
  [ "$(grep -c "$ESC" "$STUBS/rows.1" || true)" -eq 0 ]
  render_pick COLORTERM=truecolor TERM=dumb
  [ "$(row_of monokai)" = "Monokai (monokai)" ]
  [ "$(grep -c "$ESC" "$STUBS/rows.1" || true)" -eq 0 ]
}

@test "picker rows: the current theme is listed first so Enter keeps it" {
  need_pty
  seed_pick gruvbox-dark
  render_pick COLORTERM=truecolor
  [ "$status" -eq 0 ]
  [[ "$(sed -n 1p "$STUBS/rows.1")" == *" (gruvbox-dark)" ]]
  [[ "$(sed -n 2p "$STUBS/rows.1")" == *" (dracula)" ]]
  [ "$(wc -l < "$STUBS/rows.1" | tr -d ' ')" -eq 21 ]
  # The other 20 keep catalog order, none repeated.
  [ "$(sed 's/.*(\(.*\))$/\1/' "$STUBS/rows.1" | sort | uniq | wc -l | tr -d ' ')" -eq 21 ]
}

# --- the Gum choice maps back by its id -------------------------------------

@test "picker choice: Gum's color-stripped answer selects the palette by its trailing id" {
  need_pty
  seed_pick
  # Gum 2.x returns the row without color; the swatch blocks stay as text.
  render_pick GUM_STUB_ANSWER=" Monokai               ${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}${BLOCK}  (monokai)"
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "monokai"'* ]]
  render_pick GUM_STUB_ANSWER="   Material Palenight  (material-palenight)
"
  [[ "$output" == *'palette = "material-palenight"'* ]]
}

@test "picker choice: gruvbox-dark and gruvbox-dark-hard are not confused" {
  need_pty
  seed_pick
  render_pick GUM_STUB_ANSWER="  Gruvbox Dark  ${BLOCK}${BLOCK}  (gruvbox-dark)"
  [[ "$output" == *'palette = "gruvbox-dark"'* ]]
  render_pick GUM_STUB_ANSWER="  Gruvbox Dark Hard  ${BLOCK}${BLOCK}  (gruvbox-dark-hard)"
  [[ "$output" == *'palette = "gruvbox-dark-hard"'* ]]
  render_pick GUM_STUB_ANSWER="  Rose Pine Moon  (rose-pine-moon)"
  [[ "$output" == *'palette = "rose-pine-moon"'* ]]
  render_pick GUM_STUB_ANSWER="  Rose Pine  (rose-pine)"
  [[ "$output" == *'palette = "rose-pine"'* ]]
  render_pick GUM_STUB_ANSWER="  Tokyo Night  (tokyo-night)"
  [[ "$output" == *'palette = "tokyo-night"'* ]]
}

@test "picker choice: a raw row with its escapes still maps back" {
  need_pty
  seed_pick
  local id
  for id in monokai kanagawa-dragon gruvbox-dark-hard; do
    render_pick COLORTERM=truecolor GUM_STUB_RAW="$id"
    [ "$status" -eq 0 ]
    [[ "$output" == *"palette = \"$id\""* ]]
  done
}

@test "picker choice: Esc, an empty answer, or an unknown row keeps the current theme" {
  need_pty
  seed_pick nord
  render_pick
  [[ "$output" == *'palette = "nord"'* ]]
  render_pick GUM_STUB_ANSWER="  Nothing Like This  (no-such-theme)"
  [[ "$output" == *'palette = "nord"'* ]]
}

@test "picker choice: DOTFILES_PALETTE skips the picker, as does an unchecked theme action" {
  need_pty
  seed_pick
  render_pick DOTFILES_PALETTE=monokai GUM_STUB_ANSWER="  Dracula  (dracula)"
  [[ "$output" == *'palette = "monokai"'* ]]
  [ ! -e "$STUBS/n.filter" ]
  printf '[data]\n    componentSelection = "1 2 3"\n    palette = "nord"\n' > "$SEED"
  render_pick GUM_STUB_ANSWER="  Dracula  (dracula)"
  [[ "$output" == *'palette = "nord"'* ]]
  [ ! -e "$STUBS/n.filter" ]
}

# --- the typed menu ---------------------------------------------------------

@test "typed menu: prints a numbered swatch list to the terminal and asks a short prompt" {
  need_pty
  seed_pick
  render_typed 2 Dracula COLORTERM=truecolor
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "catppuccin-mocha"'* ]]
  local list
  list=$(tr -d '\r' < "$TTY_LOG")
  [[ "$list" == "Color themes:"* ]]
  [ "$(printf '%s\n' "$list" | grep -c '^ *[0-9][0-9]*) ')" -eq 21 ]
  local bg fg
  bg=$(rgb_of dracula background)
  fg=$(rgb_of dracula foreground)
  [[ "$list" == *"  1) ${ESC}[38;2;${fg};48;2;${bg}m Dracula "* ]]
  [[ "$list" == *" ${ESC}[0m (dracula)"$'\n'* ]]
  [[ "$list" == *" 21) ${ESC}[38;2;"* ]]
  [[ "$list" == *"(material-palenight)"* ]]
}

@test "typed menu: a number selects the palette at that position" {
  need_pty
  seed_pick
  local pair
  for pair in 1:dracula 5:gruvbox-dark 6:gruvbox-dark-hard 8:tokyo-night 16:tokyo-night-moon \
    17:kanagawa-dragon 18:ayu-mirage 19:github-dark 20:monokai 21:material-palenight; do
    render_typed "${pair%%:*}" Dracula
    [ "$status" -eq 0 ]
    [[ "$output" == *"palette = \"${pair#*:}\""* ]]
  done
}

@test "typed menu: Enter keeps the current theme and the prompt names it" {
  need_pty
  seed_pick onedark
  render_typed "" "One Dark"
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "onedark"'* ]]
}

@test "typed menu: the 256-color and plain lists follow the same rules as the Gum rows" {
  need_pty
  seed_pick
  render_typed 3 Dracula
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "catppuccin-macchiato"'* ]]
  [[ "$(cat "$TTY_LOG")" == *"  1) ${ESC}[38;5;255;48;5;236m Dracula "* ]]
  [[ "$(cat "$TTY_LOG")" != *"38;2;"* ]]
  render_typed 3 Dracula NO_COLOR=1
  [ "$status" -eq 0 ]
  [[ "$output" == *'palette = "catppuccin-macchiato"'* ]]
  [ "$(grep -c "$ESC" "$TTY_LOG" || true)" -eq 0 ]
  [ "$(tr -d '\r' < "$TTY_LOG" | sed -n 2p)" = "  1) Dracula" ]
  [ "$(tr -d '\r' < "$TTY_LOG" | sed -n 22p)" = " 21) Material Palenight" ]
}

@test "typed menu: an out-of-range number or unknown name fails loudly" {
  need_pty
  seed_pick
  render_typed 99 Dracula
  [ "$status" -ne 0 ]
  [[ "$output" == *"Unknown palette"* ]]
  render_typed boguspalette Dracula
  [ "$status" -ne 0 ]
  [[ "$output" == *"Unknown palette"* ]]
}
