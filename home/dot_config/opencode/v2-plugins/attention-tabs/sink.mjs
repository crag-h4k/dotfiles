// ~/.config/opencode/v2-plugins/attention-tabs/sink.mjs
// The optional sinks. Inside tmux the dotfiles notifier tints this pane and plays
// the group's sound. Outside tmux the terminal sink sets the terminal's own
// background with OSC 11, and OpenCode's native attention sound plays. Each is a
// silent no-op anywhere its terminal or the notifier is missing, so the rest of
// attention-tabs works unchanged.
import { spawn as nodeSpawn } from "node:child_process"
import { accessSync, constants, statSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"

export function resolveCommand(command, home) {
  if (typeof command !== "string" || command.trim() === "") return undefined
  if (command === "~") return home
  return command.startsWith("~/") ? join(home, command.slice(2)) : command
}

function executableFile(path) {
  try {
    if (!statSync(path).isFile()) return false
    accessSync(path, constants.X_OK)
    return true
  } catch {
    return false
  }
}

const inTmux = (env) => Boolean(env.TMUX && env.TMUX_PANE)

/**
 * command: notifier path, a leading ~ expands. env must hold TMUX and TMUX_PANE.
 * apply({ key, args }) runs `command ...args` once per change of key, and the
 * first state is always sent, even "clear": an earlier process in this pane may
 * have left a tint behind that nothing else would remove before the next keypress.
 * fire(group) runs the notifier's `fire` verb, which tints and plays the group's
 * sound behind the notifier's focus gate. release() drops the tint when the TUI
 * goes away. The child is detached with its output ignored and is never awaited:
 * awaiting the old notifier's child is what got it killed.
 */
export function createSink({
  command,
  env = process.env,
  spawn = nodeSpawn,
  isExecutable = executableFile,
  home = homedir(),
} = {}) {
  const path = resolveCommand(command, home)
  // Unknown until the first apply or release, so a leftover tint is never trusted.
  let last

  const available = () => Boolean(inTmux(env) && path && isExecutable(path))

  function run(args) {
    try {
      const child = spawn(path, args, { detached: true, stdio: "ignore", env })
      child.on?.("error", () => {})
      child.unref?.()
      return true
    } catch {
      return false
    }
  }

  return {
    available,
    apply(state) {
      if (!state || state.key === last || !available()) return false
      if (!run(state.args)) return false
      last = state.key
      return true
    },
    fire(group) {
      if (!group || !available()) return false
      return run(["fire", group])
    },
    release() {
      if (last === "clear" || !available()) return false
      if (!run(["tint", "clear"])) return false
      last = "clear"
      return true
    },
  }
}

/**
 * Calls onPress for every mouse press or release that reaches `root`, the
 * renderer's root renderable. Mouse events bubble from the clicked renderable up
 * to it, so this sees a click anywhere that no handler stopped. Scrolling and
 * movement do not count. It wraps the root's processMouseEvent instead of setting
 * a listener, so a listener the host already put on the root keeps working, and
 * it never stops or changes an event. Returns a function that detaches it.
 */
export function watchMouse(root, onPress) {
  const original = root?.processMouseEvent
  if (typeof original !== "function") return () => {}
  const own = Object.hasOwn(root, "processMouseEvent")
  let live = true
  const wrapped = function (event) {
    if (live && (event?.type === "down" || event?.type === "up")) {
      try {
        onPress()
      } catch {}
    }
    return original.call(this, event)
  }
  root.processMouseEvent = wrapped
  return () => {
    live = false
    // Something wrapped it after us: leave theirs alone, ours is now a pass-through.
    if (root.processMouseEvent !== wrapped) return
    if (own) root.processMouseEvent = original
    else delete root.processMouseEvent
  }
}

const HEX = /^#[0-9a-fA-F]{6}$/
export const OSC_RESET = "\x1b]111\x07"
export const oscBackground = (color) => `\x1b]11;${color}\x07`

/**
 * The colors in `notifier describe` output: each group's full background and its
 * dimmed elsewhere background. Anything that is not #rrggbb, such as "default",
 * is left out, so that state shows no tint. Undefined when nothing usable is there.
 */
export function parsePalette(text) {
  let data
  try {
    data = JSON.parse(text)
  } catch {
    return undefined
  }
  const own = {}
  const elsewhere = {}
  for (const [group, value] of Object.entries(data?.groups ?? {})) {
    if (HEX.test(value?.bg ?? "")) own[group] = value.bg
  }
  for (const [group, value] of Object.entries(data?.elsewhereBg ?? {})) {
    if (HEX.test(value ?? "")) elsewhere[group] = value
  }
  return Object.keys(own).length + Object.keys(elsewhere).length > 0 ? { own, elsewhere } : undefined
}

// Run `command describe` once at startup and resolve its stdout. It answers in
// about 70 ms and never touches tmux; a stuck run is killed.
function describeWith(spawn) {
  return (path) => new Promise((resolve, reject) => {
    let out = ""
    let child
    try {
      child = spawn(path, ["describe"], { stdio: ["ignore", "pipe", "ignore"] })
    } catch (error) {
      reject(error)
      return
    }
    const timer = setTimeout(() => child.kill?.(), 5000)
    child.stdout?.on("data", (chunk) => { out += chunk })
    child.on?.("error", (error) => { clearTimeout(timer); reject(error) })
    child.on?.("close", () => { clearTimeout(timer); resolve(out) })
  })
}

/**
 * Outside tmux there is no pane to tint, so this sink tints the terminal itself:
 * OSC 11 sets its default background and OSC 111 restores the configured one. It
 * shows through because the OpenCode theme draws a transparent background.
 *
 * It mirrors the tmux rules. apply() takes the same states as the tmux sink. Every
 * tint, an own one, an elsewhere one and a fired alert, clears on the next keypress
 * or mouse press (dismiss), whether or not the tab that caused it was answered. It
 * stays clear until the state changes to something else, so a dismissal is not
 * undone by the next update of the same state. fire() skips the tint while the
 * terminal reports focus, as the notifier's focus gate does; unknown focus keeps
 * the tint. Sound is not played
 * here: OpenCode's native attention sound owns it outside tmux. onReady runs
 * once the palette has loaded, so the caller can apply the current state.
 */
export function createTerminalSink({
  command,
  env = process.env,
  isTTY = Boolean(process.stdout?.isTTY),
  write = (text) => process.stdout.write(text),
  spawn = nodeSpawn,
  describe = describeWith(spawn),
  isExecutable = executableFile,
  home = homedir(),
  onReady = () => {},
} = {}) {
  const path = resolveCommand(command, home)
  const usable = !inTmux(env) && isTTY
  let palette
  let base = { key: "clear", scope: "clear" }
  let alert
  let dismissed
  let focused
  // undefined until something is written, so the first state is always sent.
  let shown

  if (usable && path && isExecutable(path)) {
    void describe(path)
      .then((text) => {
        palette = parsePalette(text)
        if (palette) onReady()
      })
      .catch(() => {})
  }

  const available = () => Boolean(usable && palette)

  function color() {
    if (alert) return palette.own[alert]
    if (dismissed === base.key) return undefined
    if (base.scope === "own") return palette.own[base.group]
    if (base.scope === "elsewhere") return palette.elsewhere[base.group]
    return undefined
  }

  function render() {
    if (!available()) return false
    const target = color() ?? null
    if (target === shown) return false
    try {
      write(target ? oscBackground(target) : OSC_RESET)
    } catch {
      return false
    }
    shown = target
    return true
  }

  return {
    available,
    apply(state) {
      if (!state) return false
      const [, scope = "clear", group] = Array.isArray(state.args) ? state.args : []
      if (state.key !== base.key) {
        base = { key: state.key, scope, group }
        dismissed = undefined
      }
      return render()
    },
    fire(group) {
      if (!group || !available() || focused === true) return false
      alert = group
      dismissed = undefined
      return render()
    },
    dismiss() {
      alert = undefined
      if (base.scope !== "clear") dismissed = base.key
      return render()
    },
    focus(value) {
      focused = typeof value === "boolean" ? value : undefined
    },
    release() {
      alert = undefined
      base = { key: "clear", scope: "clear" }
      if (!usable || shown === null) return false
      try {
        write(OSC_RESET)
      } catch {
        return false
      }
      shown = null
      return true
    },
  }
}
