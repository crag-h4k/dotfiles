# Terminal notifier

Read `docs/notifications.md` and `docs/sounds.md` from the repo root. This is a
shared subsystem used by process detection, tmux, and AI attention hooks.

- Behavior lives in notify.yaml; palette colors come from the shared catalog.
  Preserve named semantic colors, raw hex/default support, group thresholds,
  volume controls, and an empty sound as silent. Avoid consumer-specific copies.
- Keep the library array-free POSIX shell. Zsh command detection stays in the
  Zsh hook. Locate the real tmux binary under a stripped PATH, bypassing the
  Oh My Zsh wrapper, and require the compatible mikefarah yq implementation.
- Visual attention is present in tmux; sound is configurable. Outside tmux the
  process notifier and the Claude and Codex hooks deliberately do nothing, and
  the shim answers only `describe`. OpenCode's attention-tabs plugin tints the
  terminal itself there with OSC 11, using `describe` colors. The one
  outside-tmux sound is OpenCode's own `attention.sound`, which the `opencode2`
  wrapper builds from notify.yaml (`notify_attention_config` in the library). It
  never turns on `attention.notifications`, so there are still no popups, and the
  plugin must not play sound there or both would fire. Native sound has no way to
  say "none": a missing or empty path falls back to a bundled sound, so an empty
  `sound:` maps to `sounds/silence.mp3`. Keep that file.
- Inside tmux the OpenCode shim's `fire` withholds the visual flag only when tmux
  positively reports a focused client on the pane's active pane and current
  window, with `focus-events` on; the sound still plays, and any doubt keeps the
  tint. Claude, Codex, and zsh never use that gate. Preserve terminal-native
  behavior without adding notification-center popups or another network service.
- The OpenCode attention-tabs TUI plugin drives everything through shim verbs:
  `fire`, `tint own`, `tint elsewhere`, `tint clear` and `describe`. It runs in
  the TUI's own pane and alerts only for sessions that TUI owns, so a shared
  OpenCode server alerts one pane, not all of them; there is no server-side
  OpenCode notifier. An elsewhere
  tint (another tab is waiting on a permission, question, or error) lives in `@notify_elsewhere_bg` and
  `@notify_elsewhere_accent` and never sets `@notify`. The keypress and click
  bindings fire when either option is set and run `clear-pane.sh`, which calls
  `notify_tint_clear` and drops both: the pane clears on engagement even though
  the tab that caused the tint was not answered. An own tint supersedes it, and
  `notify_clear` alone, which the `clear` verb uses, clears only the own tint and
  puts the elsewhere one back. Claude, Codex, and zsh never set either option, so
  their clear is unchanged. Do not make a tint verb play sound or apply the focus
  gate: the plugin decides.
- AI binaries belong to their integration hooks and are excluded from process
  detection. Permission/questions, completion, and user input must keep their
  intended event semantics across Claude, Codex, and OpenCode.
- Clear flagged panes on the existing focus, keyboard, click, drag, and scroll
  paths. Preserve right-click menus, drag-to-copy, and wheel scrolling through
  Ghostty over SSH into tmux. Do not disable bindings to mask a regression.
- Keep a single owner for each indicator and notification event. Preserve
  statusline integration and source order; avoid competing writes to the same
  tmux option or duplicate sounds from multiple bridges.

Test event mapping, stripped PATH lookup, silent groups, process outcomes, and
the affected tmux input bindings. For the focus gate, cover the fail-open table
with a tmux stub and cover real client focus with a pty-attached client on a
separate socket (`tests/tmux_client.py`, which can also type a key to exercise
the real clear binding). Test the hex blend in every installed shell, including
macOS `/bin/bash` 3.2 and dash. Use a separate tmux server/socket. Never kill a
live server or install packages to run an ordinary notifier test.
