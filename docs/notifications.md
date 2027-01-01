<!-- docs/notifications.md -->
# Notifications

## Table of Contents

- [Overview](#overview)
- [Configuration and rendering](#configuration-and-rendering)
- [Process notifications](#process-notifications)
- [Claude and Codex](#claude-and-codex)
- [OpenCode](#opencode)
- [Debugging](#debugging)
- [Dependencies](#dependencies)
- [Standalone install (no chezmoi)](#standalone-install-no-chezmoi)

## Overview

This subsystem marks a tmux pane when a long process finishes or an AI tool
needs attention. The visual cue is present for every tmux notification except
one OpenCode case, described under [OpenCode](#opencode). Sound is optional per
group, and an empty sound disables it.

There are no notification-center popups. Outside tmux, the process notifier and
the Claude and Codex hooks deliberately do nothing. OpenCode tints the terminal
background itself, and its own attention sound, which the `opencode2` wrapper
configures from this file, is the one outside-tmux sound.

## Configuration and rendering

All behavior lives in `~/.config/notify/notify.yaml`. It contains group colors
and sounds, volume and duration thresholds, the command map, ignored commands,
and debug settings.

Each group has `bg`, `accent`, and `sound` values. `volume` and `threshold` can
be set globally or overridden by a group.

Entries under `groups` fire after a matching binary finishes. Claude and Codex
live under `integrations`, so their binaries are automatically excluded from
command detection. Starting `claude` should not immediately notify you about
starting Claude.

Named palette colors are rendered from `home/.chezmoidata/palettes.yaml`. Raw
`#hex` colors and `default` pass through unchanged. Edit behavior in the notify
template; edit shared colors in the palette catalog.

`~/.config/notify/lib.sh` contains the shared POSIX shell code for reading the
config, tinting panes, and playing sounds. It finds mikefarah `yq` and the real
tmux binary even with a stripped `PATH`, bypassing the Oh My Zsh tmux wrapper
and ignoring the incompatible kislyuk `yq`.

The lookup prefers `~/.local/bin/yq`, where the Debian installer puts the
mikefarah binary.

`~/.tmux/conf.d/notify.conf` renders the status flag and pane tint. Pane flags
never inherit the window-tab flag, so notifying one pane in a split window does
not mark its neighbors. The window tab stays flagged until every flagged pane
in that window has cleared. Keyboard input or a mouse-button press clears the
targeted pane, including an OpenCode elsewhere tint on it; focus changes and
scrolling do not. Alt+right-click retains the tmux pane menu.

New shells re-read the YAML. Reload tmux rendering with:

```sh
tmux source-file ~/.tmux.conf
```

## Process notifications

`~/.zsh/custom/functions/notify-process.zsh` reads the command map, thresholds,
and ignore list once during shell startup.

Its `preexec` and `precmd` hooks notify after a named binary, such as `terraform`
or `brew`, exceeds its group's threshold. The catch-all `default` group handles
other long-running commands. A failed command uses the `error` group.

## Claude and Codex

Claude Code calls `notify-tmux.sh` for `Stop`, `Notification`, and
`PreToolUse:AskUserQuestion` events. The matcher-less `Notification` event
covers permission prompts and idle state. `PreToolUse:AskUserQuestion` covers
the question tool, which does not emit a notification event.

The chezmoi `modify_` template at
`home/dot_claude/modify_settings.json.tmpl` merges these hooks into
`~/.claude/settings.json` without clobbering model, effort, or plugin settings.
Claude does not load `~/.claude/settings.local.json`, and `.claude` settings do
not merge up the directory tree. The external `~/.claude.json` remains
untouched.

Codex uses the same hook through `~/.codex/config.toml`. Its
`modify_private_config.toml.tmpl`, gated by
`ai > codex_hooks`, registers it for `agent-turn-complete`.
Codex Computer Use writes a single-line `notify` array that runs
`SkyComputerUseClient turn-ended`. If `--previous-notify` contains the
managed `notify-tmux.sh` command, `chezmoi apply` keeps that wrapper in
place. Otherwise the merge sets `notify` to the tmux hook directly.

Codex does not send approval events to the external notify program. The merge
also enables its native `approval-requested` notification, but that alert is
currently ineffective under tmux. The upstream work is tracked in
[openai/codex#16855](https://github.com/openai/codex/issues/16855).

Restart Claude or Codex after changing their hook configuration.

## OpenCode

OpenCode has no hook mechanism, so its alerts come from the `attention-tabs`
terminal plugin, `~/.config/opencode/v2-plugins/attention-tabs`. It runs inside
the OpenCode TUI, in the pane you are using, and subscribes to the TUI's event
stream. Inside tmux it shells out to `~/.config/notify/opencode-events.sh`, which
takes a verb and a group name. Outside tmux it tints the terminal itself; see
[Outside tmux](#outside-tmux).

Unlike Claude and Codex, OpenCode splits attention into three groups, so the
pane color says what it is waiting for:

- `opencode` fires when the interactive session finishes, on
  `session.execution.succeeded`. Child-session completions do not flag its pane.
- `opencode_permission` fires when a tool is blocked on manual approval, on
  `permission.asked`. Auto's terminal session-workflow plugin owns its approval
  attempts and notifies only after an attempt fails and the request still needs
  an answer. Slow successful approvals stay silent. A failed request in another
  session does not flag the current pane.
- `opencode_question` fires when the agent asks a question and cannot continue
  until you answer, on `form.created`. Integration auth forms reuse the
  same event and also block, so they notify too.

An older asynchronous notification check cannot replace a newer attention cue, an
answered permission does not alert late, and new activity in a session cancels its
pending finish. Auto permission alerts require the managed session-workflow
terminal plugin to be loaded.

Every one of those names was confirmed by subscribing a probe plugin to a live
session. Do not add events from the SDK type union without observing them first.
The union advertises other event names that were not emitted by the tested V2
build. The question case uses the observed `form.created` event rather than an
unverified `question.*` name.

### Which pane alerts

Each TUI receives every session's events from its server. A standalone TUI owns
its server, so that changes nothing there. On the shared background service (the
default; `oc2sa` opts out), every connected TUI hears every session, so the
plugin decides which one alerts:

1. A TUI showing the session alerts for it.
2. Otherwise the TUI that showed it last alerts, if that TUI is still running.
3. Otherwise nobody does, until a TUI shows the session again.

Each TUI records what it shows in OpenCode's shared plugin storage, under the
same key that elects the one TUI allowed to move tabs. Records name the TUI
process, so a plugin reload keeps them; a TUI that exits stops counting within
`activeTtlMs` (15 s). The same rule filters the plugin's toasts and its
elsewhere tint, so another pane's permission does not tint or toast yours. A
session started by `opencode2 run` or in OpenChamber and never shown in a TUI
alerts nowhere in tmux.

Two mistakes here fail silently, and both are guarded:

- **The child gets reaped.** Attention events arrive at the moment OpenCode tears
  down the execution. A child left in OpenCode's process group dies with it, so
  an awaited `execFile` once took a `SIGTERM` before it ever reached tmux. The
  plugin spawns the shim with `detached: true` and calls `unref()` so it survives
  in its own process group. Do not collapse that back into an awaited call.
- **The pane id goes stale.** The pane comes from the TUI's own `$TMUX_PANE`, so
  it is right for the pane the TUI runs in. After a tmux server restart an old id
  can still be set; the shim validates it against the live tmux server and
  records stale-pane skips even when debug is off.

Turning off attention-tabs with a `-dotfiles.attention-tabs` control in
`cli.json` turns off OpenCode alerts too. Restart OpenCode after editing the
plugin.

### Focus gate

Before it flags a pane, the shim asks tmux, in the same call that checks for a
stale pane, whether a focused client is already looking at it. Every one of these
must hold:

- the pane is the active pane of its window;
- the window is the session's current window;
- the session's attached client has not reported focus-out. With several clients
  attached, any focused client counts;
- the server's `focus-events` option is on. Without it tmux never learns of a
  blur and treats every client as focused forever, which would hide the tint
  from someone who has switched to another app. `~/.tmux.conf` turns it on.

When they all hold, the shim skips the pane flag, the tint, and the window-tab
flag, and plays the group's sound. Which session needs you is left to OpenCode's
own tab indicators. A pane in a background split or another window, a client in
another app, and a detached session all keep the full tint.

The gate only removes visual output. A failed or unparsable lookup, or a tmux
too old to answer a field, falls back to the tint. It applies to all three
groups and only to `fire`; clearing is never gated. The Claude, Codex, and zsh
notifiers do not use it, and their behavior is unchanged.

One limit: tmux counts a client as focused from the moment it attaches until the
terminal reports a blur. A terminal that ignores tmux's focus request never
reports one, so the gate treats its active pane as watched. Ghostty reports
focus.

### Outside tmux

The shim does nothing when `$TMUX` or `$TMUX_PANE` is unset, except `describe`.
The plugin covers the visual itself: it sets the terminal's default background
with OSC 11 and puts it back with OSC 111. The OpenCode theme draws a transparent
background, so the terminal color shows through, the same way a tmux pane tint
does.

The terminal tint follows the tmux rules:

- An alert uses the group's `bg`; an elsewhere state uses its `elsewhereBg`. The
  colors come from one `describe` call at startup, so `notify.yaml` stays the
  only palette. A `bg` that is not `#rrggbb` shows no tint.
- A keypress or a mouse press in OpenCode clears every tint, an elsewhere one
  included, whether or not the tab that caused it was answered. The pane stays
  clear until the state changes: another tab starting to wait, or a tab that was
  answered waiting again, tints it again.
- A new alert is not tinted while the terminal reports focus, like the tmux focus
  gate. Unknown focus keeps the tint.
- Closing OpenCode restores the background. If it crashes first, run
  `printf '\e]111\a'`.

A mouse press or release clears it when the event bubbles up to the renderer's
root, which covers a click anywhere that no handler stopped. Scrolling and pointer
movement do not clear it, and the press still reaches whatever it was aimed at, so
selecting text and clicking buttons work as before. A control that stops the press
leaves the tint until the next keypress.

Set the attention-tabs option `terminalTint: false` in `cli.json` to turn it off.

Sound outside tmux still comes from OpenCode itself, so the plugin does not play
one there, or both would fire.

The `opencode2` wrapper turns on OpenCode's native `attention.sound` and gives it
the sounds from `notify.yaml`, by exporting a small `OPENCODE_CLI_CONFIG_CONTENT`.
It does this only for an interactive launch with `$TMUX` unset. The mapping is:

- `done` and `default` use `integrations.opencode.sound`;
- `subagent_done` is silent (`silence.mp3`), matching the tmux notifier, which
  ignores child sessions, so a DAG run does not chime once per sub-agent;
- `permission` and `error` use `integrations.opencode_permission.sound`;
- `question` uses `integrations.opencode_question.sound`.

Paths are absolute, under `~/.config/notify/sounds`, because OpenCode does not
expand `~`. OpenCode has one global volume, not one per event. It is the
`opencode` group's volume, else `settings.volume`, scaled from 0-100 to 0-1.
`attention.notifications` is never touched, so there are still no popups.

Native sound cannot be told to stay silent. A missing or empty path falls back to
a sound bundled with OpenCode. An empty `sound:` here therefore maps to
`sounds/silence.mp3`, a 0.2 s silent file shipped with the other sounds, and so
does a named file that does not exist, as the tmux notifier would stay quiet for
it. If `silence.mp3` itself is missing, the wrapper exports nothing.

The wrapper fails open and never overrides you. It exports nothing when `yq`, the
config, or the notify library is missing, and it leaves the variable alone when
`cli.override.json`, `override.zsh` or your own `OPENCODE_CLI_CONFIG_CONTENT`
already set it. `--version`, `--help` and the non-interactive subcommands skip the
lookup. It costs one `yq` call, about 70 ms, at launch.

### Own and elsewhere tints

The OpenCode TUI plugin draws its own indicators through four shim verbs. Like
every verb except `describe`, the tint verbs need `$TMUX` and `$TMUX_PANE` and skip
a stale pane. None of them plays a sound or applies the focus gate, because the
plugin decides when to call them.

- `tint own <group>` is the viewed tab's own alert: the group's full color on the
  pane and the window-tab pill, with `@notify` set. It leaves any stored
  elsewhere state alone.
- `tint elsewhere <group>` is a different tab that is waiting on a permission,
  question, or error. The plugin does not send it for a tab that only finished. It stores a
  dimmed color and the accent in `@notify_elsewhere_bg` and
  `@notify_elsewhere_accent`. If the pane has no own tint it also shows the dimmed
  color and sets the pill. It never sets `@notify`. An own tint on screen wins. A
  keypress or click in the pane drops it.
- `tint clear` drops both kinds of state, restores the default pane color and
  clears the pill unless another pane in the window still needs it.
- `describe` prints one line of JSON and works with or without tmux: each OpenCode
  group's resolved `bg`, `accent`, `sound` and `volume`, the `elsewhere` `dim` and
  `base`, and an `elsewhereBg` per group. It prints `{}` when the config cannot
  be read.

Groups are `opencode` (turn done), `opencode_permission` (permission or error) and
`opencode_question`. The dimmed color is the group `bg` blended toward the palette
`background` by `settings.elsewhere_dim`, which defaults to 0.5. Zero is the full
group color and one is the background. A `bg` that is not `#rrggbb`, such as
`default`, passes through undimmed. The blend is integer shell arithmetic, so it
gives the same result in macOS `/bin/bash` 3.2, bash, dash and zsh.

The keypress and click bindings clear a pane when `@notify` or
`@notify_elsewhere_bg` is set, through `clear-pane.sh`, which drops both. Engaging
the pane is the dismissal, so an elsewhere tint goes even though the tab that
caused it has not been answered. The plugin is not told, so it sends nothing
for an unchanged state. The state it tracks names every tab that is waiting, so a
new waiting tab tints the pane again, but the same waiting tab does not. The `clear` verb is different: it clears only the own tint and
puts an elsewhere tint back as the pane color with its pill, because the plugin
sends it when a new prompt starts, not when you engage the pane. Claude, Codex,
and the zsh notifier never set an elsewhere option, so their clearing behaves
exactly as before.

The plugin owns these visuals and the `fire` alerts, so the two never compete
for the same pane.

## Debugging

Debug logging is off by default. Set `settings.debug: true` in the YAML or
export `NOTIFY_DEBUG=1`.

Events are written to `settings.log`, which defaults to
`~/.config/notify/notify.log`. The log caps itself at roughly 1 MB. A
sound-only fire, whether outside tmux or gated by focus, logs a `sound-only`
line instead of a `fire pane=` line.

## Dependencies

The configuration uses [`yq`](https://github.com/mikefarah/yq) v4 from
mikefarah. It is installed whenever Zsh, tmux, Claude hooks, or Codex hooks need
the notification subsystem.

On macOS, the installer runs `brew install yq`. On Debian, it installs the
mikefarah binary under `~/.local/bin`.

Do not run `apt install yq` on Debian. That package is a different program with
incompatible syntax.

### Standalone install (no chezmoi)

To install only this subsystem on a machine without the full dotfiles, run:

```sh
scripts/install-notify.sh          # --force to overwrite an existing notify.yaml
```

The script copies the notify files, sounds, tmux renderer, and Claude hooks. It
installs mikefarah `yq` and wires `~/.zshrc`, `~/.tmux.conf`, and
`~/.claude/settings.json`.

If Codex is installed, the script also adds its hook and merges `notify` and
`tui.notifications` into `~/.codex/config.toml`, preserving mode 600.

The installer is idempotent. If `yq` is missing, it asks before installing it;
set `DOTFILES_ASSUME_YES=1` for an unattended run. Declining stops the install
instead of leaving a notification setup that cannot read its colors.

Do not run the standalone installer after `chezmoi apply`. That would load the
Zsh notifier twice, so the script refuses unless you pass `--force`.

Manual equivalent, if you prefer not to run the script:

1. `mkdir -p ~/.config/notify/sounds ~/.tmux/conf.d ~/.claude/hooks`
2. Render `home/dot_config/notify/notify.yaml.tmpl` as `notify.yaml`. Copy
   `lib.sh`, the clear helper, and sounds from `home/dot_config/notify/` into the
   matching notify directories. Copy `notify-process.zsh` from
   `home/dot_zsh/custom/functions/`. Copy `notify.conf` from
   `home/dot_tmux/conf.d/`, and copy the two notification hooks from
   `home/dot_claude/hooks/`. Remove the `executable_` prefix at their targets
   and mark the three helper scripts executable.
3. Install mikefarah `yq`: `brew install yq` (macOS) or fetch the `yq_linux_<arch>` binary to
   `~/.local/bin` (Debian; do **not** `apt install yq` - that is a different tool).
4. Add to `~/.zshrc`: `[ -f ~/.config/notify/notify-process.zsh ] && source ~/.config/notify/notify-process.zsh`
5. Add to `~/.tmux.conf`: `source-file ~/.tmux/conf.d/notify.conf` (this overrides
   `window-status-format` / `pane-border-format` - reconcile with your status bar).
6. Register the Claude hooks. The safest path is to let
   `scripts/install-notify.sh` render and run
   `home/dot_claude/modify_settings.json.tmpl`; it preserves existing settings.
   If doing this by hand, render that template with
   `data.components.ai.claude_hooks = true`, then run the generated modifier
   against `~/.claude/settings.json`.
7. Reload: `tmux source-file ~/.tmux.conf`, open a new shell, restart Claude Code.
