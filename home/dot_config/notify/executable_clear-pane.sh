#!/bin/sh
# ~/.config/notify/clear-pane.sh
# Clear one tmux pane through the shared notification library. This is what a
# keypress or click in the pane runs, so it drops every tint on the pane, the
# OpenCode elsewhere tint included: engaging a pane dismisses it whether or not
# the tab that caused the tint was answered. For Claude, Codex and zsh, which never
# set an elsewhere tint, that is the same as notify_clear.

set -eu

pane=${1:-}
[ -n "$pane" ] || exit 0
# Optional reason (logged only) so debug output shows which tmux binding cleared
# the pane. Defaults to a generic mouse/binding tag; the key binding passes "key".
reason=${2:-tmux-input}

# shellcheck source=/dev/null
. "$HOME/.config/notify/lib.sh"
notify_tint_clear "$pane" "$reason"
