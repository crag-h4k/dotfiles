// tests/test_opencode_attention_tabs.mjs
import assert from "node:assert/strict"
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test, { after } from "node:test"
import { DEFAULTS, SINK_SETTLE_MS, createController, normalizeOptions } from "../home/dot_config/opencode/v2-plugins/attention-tabs/controller.mjs"
import { OSC_RESET, createSink, createTerminalSink, oscBackground, parsePalette, resolveCommand, watchMouse } from "../home/dot_config/opencode/v2-plugins/attention-tabs/sink.mjs"
import { alertGroup } from "../home/dot_config/opencode/v2-plugins/attention-tabs/alerts.mjs"
import { listKey } from "../home/dot_config/opencode/v2-plugins/attention-tabs/rank.mjs"

const PLUGIN = new URL("../home/dot_config/opencode/v2-plugins/attention-tabs/", import.meta.url)
const read = (name) => readFileSync(new URL(name, PLUGIN), "utf8")

const scratch = mkdtempSync(join(tmpdir(), "attention-tabs-"))
after(() => rmSync(scratch, { recursive: true, force: true }))

// ---- sink ---------------------------------------------------------------------------------

function spawnSpy() {
  const calls = []
  const spawn = (command, args, options) => {
    const call = { command, args, options, unref: 0, handlers: {} }
    calls.push(call)
    return { on: (name, handler) => { call.handlers[name] = handler }, unref: () => { call.unref += 1 } }
  }
  return { calls, spawn }
}

const TMUX_ENV = { TMUX: "/tmp/tmux-501/default,1,0", TMUX_PANE: "%7" }

test("the sink runs the notifier detached, ignoring its output, and never waits for it", () => {
  const { calls, spawn } = spawnSpy()
  const sink = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn, isExecutable: () => true })
  assert.equal(sink.apply({ key: "own:opencode", args: ["tint", "own", "opencode"] }), true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].command, "/opt/notify")
  assert.deepEqual(calls[0].args, ["tint", "own", "opencode"])
  assert.equal(calls[0].options.detached, true)
  assert.equal(calls[0].options.stdio, "ignore")
  assert.equal(calls[0].options.env.TMUX_PANE, "%7")
  assert.equal(calls[0].unref, 1)
  assert.equal(typeof calls[0].handlers.error, "function")
  assert.doesNotThrow(() => calls[0].handlers.error(new Error("spawn failed")))
})

test("the sink applies a state change once and never re-applies the same state", () => {
  const { calls, spawn } = spawnSpy()
  const sink = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn, isExecutable: () => true })
  const own = { key: "own:opencode_permission", args: ["tint", "own", "opencode_permission"] }
  assert.equal(sink.apply(own), true)
  assert.equal(sink.apply(own), false)
  assert.equal(sink.apply({ ...own }), false)
  assert.equal(sink.apply({ key: "elsewhere:opencode", args: ["tint", "elsewhere", "opencode"] }), true)
  assert.equal(sink.apply({ key: "clear", args: ["tint", "clear"] }), true)
  assert.equal(sink.apply({ key: "clear", args: ["tint", "clear"] }), false)
  assert.deepEqual(calls.map((call) => call.args.join(" ")), [
    "tint own opencode_permission",
    "tint elsewhere opencode",
    "tint clear",
  ])
})

test("the first state is always sent, even clear, so a tint an earlier process left is dropped", () => {
  const { calls, spawn } = spawnSpy()
  const sink = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn, isExecutable: () => true })
  assert.equal(sink.apply({ key: "clear", args: ["tint", "clear"] }), true)
  assert.deepEqual(calls.map((call) => call.args), [["tint", "clear"]])
  assert.equal(sink.apply({ key: "clear", args: ["tint", "clear"] }), false)
  assert.equal(calls.length, 1)
})

test("release drops the tint once, and only when a tint may exist", () => {
  const own = { key: "own:opencode", args: ["tint", "own", "opencode"] }
  const { calls, spawn } = spawnSpy()
  const sink = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn, isExecutable: () => true })
  assert.equal(sink.apply(own), true)
  assert.equal(sink.release(), true)
  assert.deepEqual(calls.at(-1).args, ["tint", "clear"])
  assert.equal(calls.at(-1).options.detached, true)
  assert.equal(calls.at(-1).options.stdio, "ignore")
  assert.equal(calls.at(-1).unref, 1)
  assert.equal(sink.release(), false, "already clear")
  assert.equal(calls.length, 2)
  assert.equal(sink.apply(own), true, "a later state applies again")
  assert.equal(calls.length, 3)

  // Nothing applied yet: the pane may still hold an earlier process's tint.
  const fresh = spawnSpy()
  const early = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn: fresh.spawn, isExecutable: () => true })
  assert.equal(early.release(), true)
  assert.deepEqual(fresh.calls.map((call) => call.args), [["tint", "clear"]])
})

test("release is a silent no-op without tmux or a command, and a failed spawn is retried", () => {
  const quiet = spawnSpy()
  const noTmux = createSink({ command: "/opt/notify", env: {}, spawn: quiet.spawn, isExecutable: () => true })
  assert.doesNotThrow(() => noTmux.release())
  assert.equal(noTmux.release(), false)
  assert.equal(quiet.calls.length, 0)

  let attempts = 0
  const spawn = () => { attempts += 1; throw new Error("EAGAIN") }
  const sink = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn, isExecutable: () => true })
  assert.equal(sink.release(), false)
  assert.equal(sink.release(), false)
  assert.equal(attempts, 2)
})

test("the sink is a silent no-op without tmux, a pane, or an executable command", () => {
  const state = { key: "own:opencode", args: ["tint", "own", "opencode"] }
  for (const [name, env, isExecutable] of [
    ["TMUX unset", { TMUX_PANE: "%7" }, () => true],
    ["TMUX_PANE unset", { TMUX: "/tmp/x,1,0" }, () => true],
    ["both empty", { TMUX: "", TMUX_PANE: "" }, () => true],
    ["command missing", TMUX_ENV, () => false],
  ]) {
    const { calls, spawn } = spawnSpy()
    const sink = createSink({ command: "/opt/notify", env, spawn, isExecutable })
    assert.equal(sink.available(), false, name)
    assert.doesNotThrow(() => sink.apply(state), name)
    assert.equal(sink.apply(state), false, name)
    assert.equal(calls.length, 0, name)
  }
  const { calls, spawn } = spawnSpy()
  const noCommand = createSink({ command: "", env: TMUX_ENV, spawn, isExecutable: () => true })
  assert.equal(noCommand.apply(state), false)
  assert.equal(calls.length, 0)
})

test("a state skipped while the sink was unavailable is applied once it becomes available", () => {
  const { calls, spawn } = spawnSpy()
  let present = false
  const sink = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn, isExecutable: () => present })
  const state = { key: "elsewhere:opencode_question", args: ["tint", "elsewhere", "opencode_question"] }
  assert.equal(sink.apply(state), false)
  present = true
  assert.equal(sink.apply(state), true)
  assert.equal(calls.length, 1)
})

test("a spawn that throws is contained and retried on the next change", () => {
  let attempts = 0
  const spawn = () => { attempts += 1; throw new Error("EAGAIN") }
  const sink = createSink({ command: "/opt/notify", env: TMUX_ENV, spawn, isExecutable: () => true })
  const state = { key: "own:opencode", args: ["tint", "own", "opencode"] }
  assert.equal(sink.apply(state), false)
  assert.equal(sink.apply(state), false)
  assert.equal(attempts, 2)
})

test("a leading tilde expands to the home directory and nothing else expands", () => {
  assert.equal(resolveCommand("~/.config/notify/opencode-events.sh", "/home/u"), "/home/u/.config/notify/opencode-events.sh")
  assert.equal(resolveCommand("/abs/notify", "/home/u"), "/abs/notify")
  assert.equal(resolveCommand("a~b", "/home/u"), "a~b")
  assert.equal(resolveCommand("", "/home/u"), undefined)
  assert.equal(resolveCommand(undefined, "/home/u"), undefined)
})

test("a real stub command receives the exact argv through a real detached spawn", async () => {
  const log = join(scratch, "argv.log")
  const stub = join(scratch, "stub.sh")
  writeFileSync(stub, `#!/bin/sh\nprintf '%s|%s\\n' "$TMUX_PANE" "$*" >> "${log}"\n`)
  chmodSync(stub, 0o755)
  const sink = createSink({ command: stub, env: { ...process.env, ...TMUX_ENV } })
  assert.equal(sink.available(), true)
  assert.equal(sink.apply({ key: "elsewhere:opencode_question", args: ["tint", "elsewhere", "opencode_question"] }), true)
  assert.equal(sink.apply({ key: "clear", args: ["tint", "clear"] }), true)
  // Detached children are not awaited by the sink, so poll for their output.
  for (let i = 0; i < 400 && !(existsSync(log) && readFileSync(log, "utf8").split("\n").length > 2); i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 25))
  }
  assert.deepEqual(readFileSync(log, "utf8").trim().split("\n").sort(), ["%7|tint clear", "%7|tint elsewhere opencode_question"])
})

test("a missing real command is not available and does not throw", () => {
  const sink = createSink({ command: join(scratch, "absent.sh"), env: { ...process.env, ...TMUX_ENV } })
  assert.equal(sink.available(), false)
  assert.equal(sink.apply({ key: "own:opencode", args: ["tint", "own", "opencode"] }), false)
})

// ---- options ------------------------------------------------------------------------------

test("activity order is on by default and the other defaults match the design", () => {
  assert.deepEqual(DEFAULTS, {
    order: "activity",
    jumpKey: "<leader>z",
    toast: true,
    banner: true,
    tmuxSink: true,
    terminalTint: true,
    notifierCommand: "~/.config/notify/opencode-events.sh",
    debounceMs: 300,
    activeTtlMs: 15000,
    debugLog: undefined,
  })
  assert.deepEqual(normalizeOptions(undefined), DEFAULTS)
  assert.deepEqual(normalizeOptions({}), DEFAULTS)
})

test("options keep valid values and fall back to defaults for invalid ones", () => {
  const options = normalizeOptions({
    order: "default",
    jumpKey: "<leader>g",
    toast: false,
    banner: false,
    tmuxSink: false,
    notifierCommand: "/x/notify",
    debounceMs: 50,
    activeTtlMs: 4000,
    debugLog: "/x/log",
  })
  assert.equal(options.order, "default")
  assert.equal(options.jumpKey, "<leader>g")
  assert.equal(options.toast, false)
  assert.equal(options.banner, false)
  assert.equal(options.tmuxSink, false)
  assert.equal(options.notifierCommand, "/x/notify")
  assert.equal(options.debounceMs, 50)
  assert.equal(options.activeTtlMs, 4000)
  const bad = normalizeOptions({ order: "manual", debounceMs: -5, activeTtlMs: "soon", jumpKey: 4, toast: "no", notifierCommand: 9 })
  assert.deepEqual(bad, DEFAULTS)
  assert.equal(normalizeOptions({ jumpKey: false }).jumpKey, false)
  assert.equal(normalizeOptions({ jumpKey: "none" }).jumpKey, false)
  assert.equal(normalizeOptions({ jumpKey: "" }).jumpKey, false)
  assert.equal(normalizeOptions({ activeTtlMs: 5 }).activeTtlMs, 1000)
})

// ---- plugin harness -----------------------------------------------------------------------

function fakeClock() {
  let time = 1_000_000
  let seq = 0
  const timers = new Map()
  const add = (fn, ms, every) => {
    seq += 1
    timers.set(seq, { at: time + ms, fn, every })
    return seq
  }
  return {
    now: () => time,
    timers: {
      setTimeout: (fn, ms) => add(fn, ms),
      clearTimeout: (id) => timers.delete(id),
      setInterval: (fn, ms) => add(fn, ms, ms),
      clearInterval: (id) => timers.delete(id),
    },
    advance(ms) {
      const end = time + ms
      for (;;) {
        const due = [...timers.entries()].filter(([, timer]) => timer.at <= end).sort((a, b) => a[1].at - b[1].at)[0]
        if (!due) break
        const [id, timer] = due
        time = timer.at
        if (timer.every) timer.at += timer.every
        else timers.delete(id)
        timer.fn()
      }
      time = end
    },
    size: () => timers.size,
  }
}

function harness({ options = {}, tabs = ["a", "b", "c", "d"], active = "a", route, instanceId = "me", realSink, terminal = null, owned = tabs, settled = false } = {}) {
  const clock = fakeClock()
  const calls = { moves: [], focus: [], toasts: [], sync: [], sink: [] }
  const listeners = new Map()
  const state = {
    tabs: tabs.map((sessionID) => ({
      sessionID,
      title: `title-${sessionID}`,
      active: sessionID === active,
      busy: false,
      attention: false,
      unread: undefined,
    })),
    sessions: Object.fromEntries(tabs.map((id) => [id, { id, time: { updated: 100 }, location: { directory: "/w" } }])),
    permissions: {},
    forms: {},
    route: route ?? { type: "session", sessionID: active },
    pending: [],
    // This TUI viewed every owned tab last, as it would have in a standalone run.
    store: { tuis: {}, owners: Object.fromEntries(owned.map((id) => [id, { tui: instanceId, at: 1 }])) },
    agent: "build",
  }
  const rootOf = (id) => {
    let current = id
    while (state.sessions[current]?.parentID) current = state.sessions[current].parentID
    return current
  }
  const familyOf = (id) => {
    const root = rootOf(id)
    return Object.keys(state.sessions).filter((candidate) => rootOf(candidate) === root)
  }
  const listOf = (map, id) => (map[id] ? Array.from({ length: map[id] }, (_, index) => ({ id: `${id}-${index}` })) : [])
  const context = {
    options,
    client: {
      session: {
        get: async ({ sessionID }) => ({ id: sessionID, agent: state.agent, parentID: state.sessions[sessionID]?.parentID }),
      },
    },
    data: {
      on: (type, handler) => {
        if (!listeners.has(type)) listeners.set(type, new Set())
        listeners.get(type).add(handler)
        return () => listeners.get(type).delete(handler)
      },
      session: {
        get: (id) => state.sessions[id],
        root: rootOf,
        family: familyOf,
        permission: {
          list: (id) => listOf(state.permissions, id),
          sync: async (id) => { calls.sync.push(["permission", id]) },
        },
        form: {
          list: (id) => listOf(state.forms, id),
          sync: async (id) => { calls.sync.push(["form", id]) },
        },
      },
    },
    ui: {
      tabs: {
        enabled: () => true,
        list: () => state.tabs.map((tab) => ({ ...tab })),
        move: (id, index) => {
          const from = state.tabs.findIndex((tab) => tab.sessionID === id)
          if (from < 0) return false
          const [tab] = state.tabs.splice(from, 1)
          state.tabs.splice(index, 0, tab)
          calls.moves.push({ id, index })
          return true
        },
        focus: (id) => {
          state.tabs.forEach((tab) => { tab.active = tab.sessionID === id })
          state.route = { type: "session", sessionID: id }
          calls.focus.push(id)
          return true
        },
      },
      toast: { show: (value) => { calls.toasts.push(value) } },
      router: { current: () => state.route },
    },
    keymap: {
      pending: () => state.pending,
      shortcuts: (id) => (id === "attention.jump" ? ["ctrl+x d"] : []),
    },
    storage: {
      store: (_key, { initial }) => {
        Object.assign(state.store, JSON.parse(JSON.stringify(initial)), state.store)
        return [state.store, async (mutation) => { mutation(state.store) }]
      },
    },
  }
  // The default sink is the real one with a recording spawn, so dedupe is the real dedupe.
  const recorder = {
    command: "/opt/notify",
    env: TMUX_ENV,
    isExecutable: () => true,
    spawn: (_command, args) => {
      calls.sink.push(args.join(":"))
      return { on() {}, unref() {} }
    },
  }
  const controller = createController(context, options, {
    now: clock.now,
    timers: clock.timers,
    instanceId,
    sinkDeps: realSink ?? recorder,
    terminal,
  })
  controller.start()
  // Past the settle window a tint is sent at once. Tests of the window leave this off.
  if (settled) clock.advance(SINK_SETTLE_MS)
  const emit = (type, data, created) =>
    [...(listeners.get(type) ?? [])].forEach((handler) => handler({ type, data, ...(created === undefined ? {} : { created }) }))
  return {
    clock,
    calls,
    state,
    context,
    controller,
    emit,
    listeners,
    order: () => state.tabs.map((tab) => tab.sessionID),
    set(id, patch) { Object.assign(state.tabs.find((tab) => tab.sessionID === id), patch) },
    command: (id) => controller.commands().find((command) => command.id === id),
    change() { controller.changed() },
  }
}

const SORT = { order: "activity" }
const DEFAULT_ORDER = { order: "default" }
const finish = (h, sessionID, created) => h.emit("session.execution.succeeded", { sessionID }, created)

test("order \"default\" leaves OpenCode's tab order alone: activity moves no tab", () => {
  const h = harness({ options: DEFAULT_ORDER })
  finish(h, "b")
  h.emit("permission.asked", { id: "p", sessionID: "c", action: "x", resources: [] })
  h.clock.advance(5000)
  assert.deepEqual(h.calls.moves, [])
  assert.deepEqual(h.order(), ["a", "b", "c", "d"])
})

test("by default a finished turn moves its tab to the right end after the debounce, not before", () => {
  const h = harness()
  finish(h, "b")
  h.clock.advance(299)
  assert.deepEqual(h.calls.moves, [])
  h.clock.advance(1)
  assert.deepEqual(h.calls.moves, [{ id: "b", index: 3 }])
  assert.deepEqual(h.order(), ["a", "c", "d", "b"])
})

test("a prompt, a permission, a question, a failure, and your interrupt each count as activity", () => {
  for (const [type, data] of [
    ["session.execution.started", { sessionID: "b" }],
    ["permission.asked", { id: "p", sessionID: "b", action: "bash", resources: [] }],
    ["form.created", { form: { id: "f", sessionID: "b", title: "Pick one" } }],
    ["session.execution.failed", { sessionID: "b", error: {} }],
    ["session.execution.interrupted", { sessionID: "b", reason: "user" }],
  ]) {
    const h = harness({ options: SORT })
    h.emit(type, data)
    h.clock.advance(300)
    assert.deepEqual(h.order(), ["a", "c", "d", "b"], type)
  }
})

test("viewing a tab, its unread marker, and its busy flag never move it", () => {
  const h = harness({ options: SORT })
  h.set("c", { unread: "activity", busy: true })
  h.state.permissions.b = 1
  h.change()
  h.controller.focus("d")
  h.emit("session.viewed", { sessionID: "d", idle: 1 })
  h.change()
  h.clock.advance(5000)
  assert.deepEqual(h.calls.moves, [])
})

test("a shutdown or an idle eviction is not activity", () => {
  const h = harness({ options: SORT })
  h.emit("session.execution.interrupted", { sessionID: "b", reason: "shutdown" })
  h.emit("session.execution.interrupted", { sessionID: "c", reason: "inactivity" })
  h.clock.advance(5000)
  assert.deepEqual(h.calls.moves, [])
})

test("a subagent's permission or question moves its parent's tab; its own turns do not", () => {
  const h = harness({ options: SORT })
  h.state.sessions.child = { id: "child", parentID: "b", time: { updated: 70 }, location: { directory: "/w" } }
  finish(h, "child")
  h.emit("session.execution.started", { sessionID: "child" })
  h.clock.advance(300)
  assert.deepEqual(h.calls.moves, [])
  h.emit("permission.asked", { id: "p", sessionID: "child", action: "x", resources: [] })
  h.clock.advance(300)
  assert.deepEqual(h.order(), ["a", "c", "d", "b"])
})

test("a burst moves each tab once, a debounce after the last event, newest furthest right", () => {
  const h = harness({ options: SORT })
  finish(h, "c", 20)
  h.clock.advance(200)
  h.emit("session.execution.started", { sessionID: "b" }, 10)
  h.clock.advance(200)
  assert.deepEqual(h.calls.moves, [])
  h.clock.advance(100)
  assert.deepEqual(h.order(), ["a", "d", "b", "c"], "ordered by the server's event time")
  const before = h.calls.moves.length
  h.clock.advance(5000)
  assert.equal(h.calls.moves.length, before)
})

test("the tab in view moves right away and keeps focus", () => {
  const h = harness({ options: SORT, active: "b" })
  h.emit("session.execution.started", { sessionID: "b" })
  h.clock.advance(300)
  assert.deepEqual(h.order(), ["a", "c", "d", "b"])
  assert.deepEqual(h.calls.focus, [])
  assert.equal(h.state.tabs.find((tab) => tab.active).sessionID, "b")
})

test("a tab already at the end, or with no open tab, does not move", () => {
  const h = harness({ options: SORT })
  finish(h, "d")
  finish(h, "not-open")
  h.clock.advance(300)
  assert.deepEqual(h.calls.moves, [])
})

test("the debounce option sets the wait", () => {
  const h = harness({ options: { debounceMs: 50 } })
  finish(h, "b")
  h.clock.advance(49)
  assert.deepEqual(h.calls.moves, [])
  h.clock.advance(1)
  assert.equal(h.calls.moves.length, 1)
})

test("sorting waits while a leader chord is pending and resumes after it", () => {
  const h = harness({ options: SORT })
  h.state.pending = [{ key: "ctrl+x" }]
  finish(h, "b")
  h.clock.advance(1500)
  assert.deepEqual(h.calls.moves, [])
  h.state.pending = []
  h.clock.advance(300)
  assert.equal(h.calls.moves.length, 1)
})

test("attention.sort.pause drops activity while paused, and nothing replays on resume", () => {
  const h = harness({ options: SORT })
  const pause = h.command("attention.sort.pause")
  assert.ok(pause)
  finish(h, "c")
  pause.run()
  assert.equal(h.controller.isPaused(), true)
  finish(h, "b")
  h.clock.advance(2000)
  assert.deepEqual(h.calls.moves, [])
  pause.run()
  assert.equal(h.controller.isPaused(), false)
  h.clock.advance(2000)
  assert.deepEqual(h.calls.moves, [])
  finish(h, "b")
  h.clock.advance(300)
  assert.deepEqual(h.calls.moves, [{ id: "b", index: 3 }])
  assert.equal(h.calls.toasts.length, 2)
})

test("pausing says so when the order option is \"default\"", () => {
  const h = harness({ options: DEFAULT_ORDER })
  h.command("attention.sort.pause").run()
  assert.equal(h.controller.isPaused(), false)
  assert.match(h.calls.toasts.at(-1).message, /order option/)
})

// one mover per shared tab list

const LIST = listKey(["a", "b", "c", "d"])

test("another live TUI on the same tab list with a lower id moves the tabs, so this one does not", () => {
  const h = harness({ options: { activeTtlMs: 15000 } })
  h.state.store.tuis["0-other"] = { tab: "c", list: LIST, at: h.clock.now() }
  finish(h, "b")
  h.clock.advance(300)
  assert.deepEqual(h.calls.moves, [], "the other TUI moves this list")
  // The other TUI stops its heartbeat; once its entry ages out this one takes over.
  h.clock.advance(16000)
  finish(h, "b")
  h.clock.advance(300)
  assert.deepEqual(h.calls.moves, [{ id: "b", index: 3 }])
})

test("a TUI showing a different tab list, or a higher id, does not stop this one", () => {
  const h = harness({ options: SORT })
  h.state.store.tuis["0-elsewhere"] = { tab: "x", list: listKey(["x", "y"]), at: h.clock.now() }
  h.state.store.tuis["z-other"] = { tab: "c", list: LIST, at: h.clock.now() }
  finish(h, "b")
  h.clock.advance(300)
  assert.deepEqual(h.calls.moves, [{ id: "b", index: 3 }])
})

test("each TUI publishes its active tab, tab list, and heartbeat, and removes its entry on cleanup", () => {
  const h = harness({ options: { activeTtlMs: 15000 } })
  h.change()
  assert.deepEqual(h.state.store.tuis.me, { tab: "a", list: LIST, at: h.clock.now(), owner: "me" })
  const first = h.state.store.tuis.me.at
  h.clock.advance(6000)
  assert.ok(h.state.store.tuis.me.at > first, "heartbeat refreshed the entry")
  h.controller.focus("c")
  h.change()
  assert.equal(h.state.store.tuis.me.tab, "c")
  h.state.tabs.push({ sessionID: "e", title: "title-e", active: false, busy: false, attention: false })
  h.change()
  assert.equal(h.state.store.tuis.me.list, listKey(["a", "b", "c", "d", "e"]), "a new tab republishes the list at once")
  h.controller.dispose()
  assert.equal(h.state.store.tuis.me, undefined)
})

test("long-dead entries from other TUIs are pruned by the next write", () => {
  const h = harness({ options: { activeTtlMs: 1000 } })
  h.state.store.tuis.ghost = { tab: "c", at: h.clock.now() - 100000 }
  h.state.store.tuis.fresh = { tab: "d", at: h.clock.now() }
  h.change()
  h.clock.advance(1000)
  assert.equal(h.state.store.tuis.ghost, undefined)
})

// toast

test("another tab's permission or question raises a clickable toast for that tab's root", () => {
  const h = harness()
  h.emit("permission.asked", { id: "p1", sessionID: "c", action: "bash", resources: ["ls"] })
  assert.equal(h.calls.toasts.length, 1)
  assert.equal(h.calls.toasts[0].sessionID, "c")
  assert.equal(h.calls.toasts[0].variant, "warning")
  assert.match(h.calls.toasts[0].message, /Permission needed/)
  assert.match(h.calls.toasts[0].message, /bash/)
  h.emit("form.created", { form: { id: "f1", sessionID: "d", title: "Which database?", fields: [] } })
  assert.equal(h.calls.toasts.length, 2)
  assert.equal(h.calls.toasts[1].sessionID, "d")
  assert.equal(h.calls.toasts[1].variant, "info")
  assert.match(h.calls.toasts[1].message, /Which database\?/)
})

test("a request in the tab you are on, or in its subagent, raises no toast", () => {
  const h = harness()
  h.state.sessions.child = { id: "child", parentID: "a", time: { updated: 1 }, location: {} }
  h.emit("permission.asked", { id: "p1", sessionID: "a", action: "edit", resources: [] })
  h.emit("permission.asked", { id: "p2", sessionID: "child", action: "edit", resources: [] })
  h.emit("form.created", { form: { id: "f1", sessionID: "child", title: "x", fields: [] } })
  assert.deepEqual(h.calls.toasts, [])
})

test("a subagent of another tab toasts that tab's root", () => {
  const h = harness()
  h.state.sessions.child = { id: "child", parentID: "c", time: { updated: 1 }, location: {} }
  h.emit("permission.asked", { id: "p1", sessionID: "child", action: "edit", resources: [] })
  assert.equal(h.calls.toasts[0].sessionID, "c")
})

test("from the home screen every request toasts", () => {
  const h = harness({ route: { type: "home" } })
  h.emit("permission.asked", { id: "p1", sessionID: "a", action: "edit", resources: [] })
  assert.equal(h.calls.toasts.length, 1)
})

test("the toast option turns toasts off", () => {
  const h = harness({ options: { toast: false } })
  h.emit("permission.asked", { id: "p1", sessionID: "c", action: "edit", resources: [] })
  assert.deepEqual(h.calls.toasts, [])
})

test("a request refreshes that session's lists so its tab can rank", () => {
  const h = harness()
  h.emit("permission.asked", { id: "p1", sessionID: "c", action: "edit", resources: [] })
  h.emit("form.created", { form: { id: "f1", sessionID: "d", title: "x", fields: [] } })
  assert.ok(h.calls.sync.some(([kind, id]) => kind === "permission" && id === "c"))
  assert.ok(h.calls.sync.some(([kind, id]) => kind === "form" && id === "d"))
})

// banner

test("the banner appears only while another tab needs you, and names the class and tab", () => {
  const h = harness()
  assert.equal(h.controller.bannerTarget("a"), undefined)
  h.state.permissions.c = 1
  const banner = h.controller.bannerTarget("a")
  assert.equal(banner.sessionID, "c")
  assert.equal(banner.kind, "permission")
  assert.match(banner.label, /^Permission needed: title-c/)
  assert.match(banner.label, /ctrl\+x d/)
  assert.equal(h.controller.bannerTarget("c"), undefined, "the tab itself is not 'another tab'")
})

test("the banner skips unread completion but still shows another pending request", () => {
  const h = harness()
  h.set("b", { unread: "activity" })
  assert.equal(h.controller.bannerTarget("a"), undefined)

  h.state.forms.c = 1
  const banner = h.controller.bannerTarget("a")
  assert.equal(banner.sessionID, "c")
  assert.equal(banner.kind, "question")
})

test("the banner offers the top-ranked tab, and only the banner option shows it", () => {
  const h = harness()
  h.state.forms.b = 1
  h.state.permissions.d = 1
  assert.equal(h.controller.bannerTarget("a").sessionID, "d")
  assert.equal(h.controller.bannerTarget("d").sessionID, "b")
  const off = harness({ options: { banner: false } })
  off.state.permissions.c = 1
  assert.equal(off.controller.bannerTarget("a"), undefined)
})

test("clicking the banner focuses the tab it names", () => {
  const h = harness()
  h.state.permissions.c = 1
  h.controller.focus(h.controller.bannerTarget("a").sessionID)
  assert.deepEqual(h.calls.focus, ["c"])
})

// jump

test("attention.jump is a palette command with a slash name and the jumpKey binding", () => {
  const h = harness()
  const jump = h.command("attention.jump")
  assert.equal(jump.palette, true)
  assert.equal(jump.bind, "<leader>z")
  assert.ok(jump.slash.name)
  assert.ok(jump.title)
  assert.equal(h.command("attention.sort.pause").bind, false)
  const custom = harness({ options: { jumpKey: "<leader>g" } })
  assert.equal(custom.command("attention.jump").bind, "<leader>g")
  const unbound = harness({ options: { jumpKey: false } })
  assert.equal(unbound.command("attention.jump").bind, false)
})

test("attention.jump focuses the top-ranked tab and repeats through the urgent set in rank order", () => {
  const h = harness({ tabs: ["a", "b", "c", "d", "e"] })
  h.state.sessions.b.time.updated = 10
  h.state.sessions.c.time.updated = 20
  h.state.sessions.d.time.updated = 30
  h.set("b", { unread: "activity" })
  h.state.forms.c = 1
  h.state.permissions.d = 1
  const jump = h.command("attention.jump")
  jump.run()
  jump.run()
  jump.run()
  jump.run()
  assert.deepEqual(h.calls.focus, ["d", "c", "b", "d"])
})

test("attention.jump does nothing when no other tab needs you", () => {
  const h = harness()
  h.command("attention.jump").run()
  assert.deepEqual(h.calls.focus, [])
  h.state.permissions.a = 1
  h.command("attention.jump").run()
  assert.deepEqual(h.calls.focus, [])
})

// tmux sink wiring

test("the sink follows the derived state and applies only changes", () => {
  const h = harness({ settled: true })
  h.change()
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:clear"], "the first state is sent once, even clear")
  h.state.forms.c = 1
  h.change()
  h.change()
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:clear", "tint:elsewhere:opencode_question"])
  h.set("c", { active: true })
  h.set("a", { active: false })
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:clear", "tint:elsewhere:opencode_question", "tint:own:opencode_question"])
  h.state.forms.c = 0
  h.change()
  assert.deepEqual(h.calls.sink.at(-1), "tint:clear")
})

test("a second tab that starts waiting tints the pane again after the first tint was cleared by a keypress", () => {
  const h = harness({ settled: true })
  h.state.forms.c = 1
  h.change()
  // A keypress or click in the pane clears the tint outside the plugin, which is not told.
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:elsewhere:opencode_question"], "an unchanged state is not resent")
  h.state.forms.b = 1
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:elsewhere:opencode_question", "tint:elsewhere:opencode_question"])
  h.state.forms.b = 0
  h.state.forms.c = 0
  h.change()
  h.state.forms.c = 1
  h.change()
  assert.deepEqual(h.calls.sink.slice(-2), ["tint:clear", "tint:elsewhere:opencode_question"])
})

test("another tab that only finished leaves the pane untinted, and the tab still ranks", () => {
  const h = harness({ settled: true })
  h.set("c", { unread: "activity" })
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:clear"])
  assert.equal(h.controller.snapshot().entries.find((entry) => entry.sessionID === "c").kind, "completion")
  h.state.forms.b = 1
  h.change()
  assert.deepEqual(h.calls.sink.at(-1), "tint:elsewhere:opencode_question")
})

test("cleanup drops the tint this TUI left on the pane, and a quiet pane is cleared too", () => {
  const h = harness({ settled: true })
  h.state.permissions.c = 1
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:elsewhere:opencode_permission"])
  h.controller.dispose()
  assert.deepEqual(h.calls.sink, ["tint:elsewhere:opencode_permission", "tint:clear"])
  h.controller.dispose()
  assert.equal(h.calls.sink.length, 2, "a second dispose does nothing")

  const quiet = harness()
  quiet.change()
  quiet.controller.dispose()
  assert.deepEqual(quiet.calls.sink, ["tint:clear"], "already clear: nothing more to send")

  const early = harness()
  early.controller.dispose()
  assert.deepEqual(early.calls.sink, ["tint:clear"], "no state applied yet: the pane may hold an old tint")
})

test("a tint waits out the settle window, so a replaced controller's release cannot erase it", () => {
  const h = harness()
  h.state.permissions.c = 1
  h.change()
  assert.deepEqual(h.calls.sink, [], "held, not sent")
  h.clock.advance(SINK_SETTLE_MS - 1)
  assert.deepEqual(h.calls.sink, [], "still inside the window")
  h.clock.advance(1)
  assert.deepEqual(h.calls.sink, ["tint:elsewhere:opencode_permission"], "sent once the window ends")
  h.clock.advance(60000)
  assert.equal(h.calls.sink.length, 1, "and only once")
})

test("a clear is sent at once, even inside the settle window", () => {
  const h = harness()
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:clear"])
})

test("changes inside the settle window arm one timer, and the latest state wins", () => {
  const h = harness()
  const before = h.clock.size()
  h.state.permissions.c = 1
  h.change()
  h.state.forms.b = 1
  h.change()
  h.change()
  assert.equal(h.clock.size(), before + 1, "one settle timer, however many changes")
  h.clock.advance(SINK_SETTLE_MS)
  assert.deepEqual(h.calls.sink, ["tint:elsewhere:opencode_permission"], "the strongest state when the window ends")
})

test("a state that clears inside the settle window sends the clear and never the held tint", () => {
  const h = harness()
  h.state.permissions.c = 1
  h.change()
  h.state.permissions.c = 0
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:clear"])
  h.clock.advance(SINK_SETTLE_MS * 2)
  assert.deepEqual(h.calls.sink, ["tint:clear"])
})

test("cleanup inside the settle window cancels the held tint and leaves no timer", () => {
  const h = harness()
  h.state.permissions.c = 1
  h.change()
  h.controller.dispose()
  assert.equal(h.clock.size(), 0, "no timer survives cleanup")
  h.clock.advance(SINK_SETTLE_MS * 2)
  assert.deepEqual(h.calls.sink, ["tint:clear"], "only the release, never the held tint")
})

test("a controller that replaces another holds its tint until the old release has had time to finish", () => {
  // The old controller releases its tint and the new one starts a few ms later with the
  // same pending request. The new tint must not be sent until the settle window ends.
  const old = harness({ settled: true })
  old.state.permissions.c = 1
  old.change()
  old.controller.dispose()
  assert.deepEqual(old.calls.sink, ["tint:elsewhere:opencode_permission", "tint:clear"])
  const fresh = harness()
  fresh.state.permissions.c = 1
  fresh.change()
  assert.deepEqual(fresh.calls.sink, [], "the new controller waits")
  fresh.clock.advance(SINK_SETTLE_MS)
  assert.deepEqual(fresh.calls.sink, ["tint:elsewhere:opencode_permission"])
})

test("a controller without a sink or without release still cleans up", () => {
  const h = harness()
  const bare = createController(h.context, {}, { now: h.clock.now, timers: h.clock.timers, instanceId: "bare", sink: { apply: () => false }, terminal: null })
  bare.start()
  assert.doesNotThrow(() => bare.dispose())
  const none = createController(h.context, {}, { now: h.clock.now, timers: h.clock.timers, instanceId: "none", sink: null, terminal: null })
  none.start()
  assert.doesNotThrow(() => none.dispose())
})

test("the tab in view wins the tint over another tab's class", () => {
  const h = harness({ settled: true })
  h.state.permissions.c = 1
  h.state.forms.a = 1
  h.change()
  assert.deepEqual(h.calls.sink, ["tint:own:opencode_question"])
})

test("a recompute from the heartbeat never re-applies an unchanged state", () => {
  const h = harness({ settled: true })
  h.state.permissions.c = 1
  h.change()
  h.clock.advance(60000)
  assert.deepEqual(h.calls.sink, ["tint:elsewhere:opencode_permission"])
})

test("with tmux and a command, the controller runs the notifier through the sink", () => {
  const { calls, spawn } = spawnSpy()
  const h = harness({ realSink: { command: "/opt/notify", spawn, env: TMUX_ENV, isExecutable: () => true }, settled: true })
  assert.equal(h.controller.sinkAvailable(), true)
  h.state.permissions.c = 1
  h.change()
  h.change()
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0].args, ["tint", "elsewhere", "opencode_permission"])
  assert.equal(calls[0].options.detached, true)
})

test("tmuxSink false builds no sink and never spawns", () => {
  const { calls, spawn } = spawnSpy()
  const h = harness({
    options: { tmuxSink: false },
    realSink: { command: "/opt/notify", spawn, env: TMUX_ENV, isExecutable: () => true },
  })
  assert.equal(h.controller.sinkAvailable(), false)
  h.state.permissions.c = 1
  h.change()
  assert.equal(calls.length, 0)
})

test("without tmux the plugin still sorts, toasts, and jumps", () => {
  const { calls, spawn } = spawnSpy()
  const h = harness({
    options: SORT,
    realSink: { command: "/opt/notify", spawn, env: {}, isExecutable: () => true },
  })
  assert.equal(h.controller.sinkAvailable(), false)
  h.state.permissions.b = 1
  h.emit("permission.asked", { id: "p", sessionID: "b", action: "x", resources: [] })
  h.clock.advance(300)
  assert.equal(calls.length, 0)
  assert.deepEqual(h.order(), ["a", "c", "d", "b"])
  assert.equal(h.calls.toasts.length, 1)
  h.command("attention.jump").run()
  assert.deepEqual(h.calls.focus, ["b"])
})

// lifecycle

test("cleanup removes every listener, timer, and stored entry, and setup can run again", () => {
  const h = harness({ options: SORT })
  h.change()
  h.state.permissions.b = 1
  h.change()
  assert.ok([...h.listeners.values()].some((set) => set.size > 0))
  h.controller.dispose()
  for (const [type, set] of h.listeners) assert.equal(set.size, 0, `listener left on ${type}`)
  assert.equal(h.clock.size(), 0, "a timer survived cleanup")
  assert.equal(h.state.store.tuis.me, undefined)
  h.emit("permission.asked", { id: "p", sessionID: "c", action: "x", resources: [] })
  assert.deepEqual(h.calls.toasts, [])
  h.clock.advance(60000)
  assert.deepEqual(h.calls.moves, [])
})

test("setup, cleanup, setup leaves one live set of listeners and one toast per request", () => {
  const h = harness()
  const counts = () => [...h.listeners.values()].reduce((sum, set) => sum + set.size, 0)
  const live = counts()
  assert.ok(live > 0)
  h.controller.dispose()
  assert.equal(counts(), 0)
  const again = createController(h.context, {}, { now: h.clock.now, timers: h.clock.timers, instanceId: "second", ownerId: "me", sink: null, terminal: null })
  again.start()
  assert.equal(counts(), live)
  h.emit("permission.asked", { id: "p", sessionID: "c", action: "x", resources: [] })
  assert.equal(h.calls.toasts.length, 1)
  again.dispose()
  assert.equal(counts(), 0)
})

test("a second live controller toasts too, which is why cleanup must remove the first", () => {
  const h = harness()
  const other = createController(h.context, {}, { now: h.clock.now, timers: h.clock.timers, instanceId: "again", ownerId: "me", sink: null, terminal: null })
  other.start()
  h.emit("permission.asked", { id: "p", sessionID: "c", action: "x", resources: [] })
  assert.equal(h.calls.toasts.length, 2)
  other.dispose()
  h.emit("permission.asked", { id: "p2", sessionID: "c", action: "x", resources: [] })
  assert.equal(h.calls.toasts.length, 3)
})

test("the signature ignores tab order and busy flapping so the plugin's own moves do not retrigger it", () => {
  const h = harness({ options: SORT })
  const before = h.controller.signature()
  h.set("b", { busy: true })
  assert.equal(h.controller.signature(), before)
  h.state.tabs.reverse()
  assert.equal(h.controller.signature(), before)
  h.state.permissions.b = 1
  assert.notEqual(h.controller.signature(), before)
  const withPermission = h.controller.signature()
  h.set("a", { active: false })
  h.set("c", { active: true })
  assert.notEqual(h.controller.signature(), withPermission)
})

test("a tab seen for the first time has its request lists fetched, including its subagents", () => {
  const h = harness()
  h.state.sessions.child = { id: "child", parentID: "b", time: { updated: 1 }, location: { directory: "/w" } }
  h.change()
  assert.ok(h.calls.sync.some(([kind, id]) => kind === "permission" && id === "child"))
  assert.ok(h.calls.sync.some(([kind, id]) => kind === "form" && id === "b"))
  const count = h.calls.sync.length
  h.change()
  assert.equal(h.calls.sync.length, count, "each tab is synced once")
})

// source guards

test("the entry registers one app slot for effects, one banner slot, and one command layer", () => {
  const source = read("tui.tsx")
  assert.match(source, /id: "dotfiles\.attention-tabs"/)
  assert.match(source, /append: "app"/)
  assert.match(source, /append: "session\.composer\.top"/)
  assert.match(source, /keymap\.layer\(/)
  assert.match(source, /onMouseUp/)
  assert.match(source, /ctl\.dispose\(\)/)
  assert.doesNotMatch(source, /\u2014/)
})

test("nothing awaits a child process and no helper process is run synchronously", () => {
  for (const name of ["sink.mjs", "controller.mjs", "rank.mjs", "alerts.mjs", "tui.tsx"]) {
    const source = read(name)
    assert.doesNotMatch(source, /execFile|execSync|spawnSync|\bexec\(/, name)
    assert.doesNotMatch(source, /\u2014/, name)
  }
  const sink = read("sink.mjs")
  assert.match(sink, /detached: true/)
  assert.match(sink, /stdio: "ignore"/)
  assert.match(sink, /child\.unref\?*\.?\(\)/)
})

test("the ranking module imports nothing from the host", () => {
  assert.doesNotMatch(read("rank.mjs"), /^import /m)
})

test("the entry feeds terminal keypresses and focus to the controller and removes the listeners", () => {
  const source = read("tui.tsx")
  assert.match(source, /keyInput\?\.on\?\.\("keypress", onKey\)/)
  assert.match(source, /keyInput\?\.off\?\.\("keypress", onKey\)/)
  assert.match(source, /on\?\.\("focus", onFocus\)/)
  assert.match(source, /off\?\.\("blur", onBlur\)/)
})

test("the entry dismisses on a mouse press anywhere and detaches on dispose", () => {
  const source = read("tui.tsx")
  assert.match(source, /watchMouse\(renderer\.root, onKey\)/)
  assert.match(source, /stopMouse\(\)/)
})

function fakeRoot(extra = {}) {
  const handled = []
  const root = {
    ...extra,
    processMouseEvent(event) { handled.push(event.type) },
  }
  return { root, handled }
}

test("watchMouse calls back for presses and releases, not for movement or scrolling, and passes every event on", () => {
  const { root, handled } = fakeRoot()
  let calls = 0
  watchMouse(root, () => { calls += 1 })
  for (const type of ["down", "up", "move", "drag", "scroll", "over"]) root.processMouseEvent({ type })
  assert.equal(calls, 2)
  assert.deepEqual(handled, ["down", "up", "move", "drag", "scroll", "over"])
})

test("watchMouse keeps the root's own handling and restores it when detached", () => {
  const { root, handled } = fakeRoot()
  const original = root.processMouseEvent
  const detach = watchMouse(root, () => {})
  assert.notEqual(root.processMouseEvent, original)
  detach()
  assert.equal(root.processMouseEvent, original)
  root.processMouseEvent({ type: "down" })
  assert.deepEqual(handled, ["down"])
})

test("watchMouse on an inherited method falls back to the prototype when detached", () => {
  const handled = []
  class Root { processMouseEvent(event) { handled.push(event.type) } }
  const root = new Root()
  const detach = watchMouse(root, () => {})
  assert.equal(Object.hasOwn(root, "processMouseEvent"), true)
  detach()
  assert.equal(Object.hasOwn(root, "processMouseEvent"), false)
  root.processMouseEvent({ type: "down" })
  assert.deepEqual(handled, ["down"])
})

test("watchMouse goes quiet but leaves a later wrapper in place", () => {
  const { root, handled } = fakeRoot()
  let calls = 0
  const detach = watchMouse(root, () => { calls += 1 })
  const ours = root.processMouseEvent
  const theirs = function (event) { return ours.call(this, event) }
  root.processMouseEvent = theirs
  detach()
  assert.equal(root.processMouseEvent, theirs)
  root.processMouseEvent({ type: "down" })
  assert.equal(calls, 0)
  assert.deepEqual(handled, ["down"])
})

test("watchMouse survives a throwing callback and a root with no mouse handling", () => {
  const { root, handled } = fakeRoot()
  watchMouse(root, () => { throw new Error("boom") })
  assert.doesNotThrow(() => root.processMouseEvent({ type: "up" }))
  assert.deepEqual(handled, ["up"])
  for (const bad of [undefined, null, {}, { processMouseEvent: 1 }]) {
    assert.equal(typeof watchMouse(bad, () => {}), "function")
  }
})

// ---- alerts -------------------------------------------------------------------------------

const settle = async (rounds = 4) => {
  for (let i = 0; i < rounds; i += 1) await new Promise((resolve) => setImmediate(resolve))
}
const fires = (h) => h.calls.sink.filter((call) => call.startsWith("fire:"))

test("the event groups match the notifier groups", async () => {
  const lookup = (agent, parentID) => ({ getSession: async () => ({ agent, parentID }) })
  const event = (type, data) => ({ type, data })
  assert.equal(await alertGroup(event("session.execution.succeeded", { sessionID: "s" }), lookup("build")), "opencode")
  assert.equal(await alertGroup(event("session.execution.succeeded", { sessionID: "c" }), lookup("build", "s")), undefined)
  assert.equal(await alertGroup(event("permission.asked", { sessionID: "s", id: "p" }), lookup("build")), "opencode_permission")
  assert.equal(await alertGroup(event("permission.asked", { sessionID: "s", id: "p" }), lookup("auto")), undefined)
  assert.equal(await alertGroup(event("permission.asked", { sessionID: "s", id: "p", action: "question" }), lookup("auto")), "opencode_permission")
  assert.equal(await alertGroup(event("form.created", { form: { sessionID: "s" } }), lookup("auto")), "opencode_question")
  assert.equal(await alertGroup(event("session.viewed", { sessionID: "s" }), lookup("build")), undefined)
  assert.equal(await alertGroup(event("permission.asked", {}), lookup("build")), undefined)
})

test("an owned session fires its group through the tmux notifier", async () => {
  const h = harness()
  h.emit("session.execution.succeeded", { sessionID: "a" })
  h.emit("permission.asked", { id: "p1", sessionID: "b", action: "edit", resources: [] })
  h.emit("form.created", { form: { id: "f1", sessionID: "c", title: "x", fields: [] } })
  await settle()
  assert.deepEqual(fires(h), ["fire:opencode", "fire:opencode_permission", "fire:opencode_question"])
})

test("child finishes and Auto approvals stay quiet", async () => {
  const h = harness()
  h.state.sessions.child = { id: "child", parentID: "a", time: { updated: 1 }, location: {} }
  h.emit("session.execution.succeeded", { sessionID: "child" })
  h.state.agent = "auto"
  h.emit("permission.asked", { id: "p1", sessionID: "a", action: "edit", resources: [] })
  await settle()
  assert.deepEqual(fires(h), [])
})

test("an older finish never replaces a newer question", async () => {
  const h = harness()
  let release
  const slow = new Promise((resolve) => { release = resolve })
  const get = h.context.client.session.get
  h.context.client.session.get = (input) => (input.sessionID === "a" ? slow : get(input))
  h.emit("session.execution.succeeded", { sessionID: "a" })
  h.emit("form.created", { form: { id: "f1", sessionID: "b", title: "x", fields: [] } })
  await settle()
  release({ agent: "build" })
  await settle()
  assert.deepEqual(fires(h), ["fire:opencode_question"])
})

test("an answered permission raises no late alert, and new work cancels a pending finish", async () => {
  const h = harness()
  let release
  const slow = new Promise((resolve) => { release = resolve })
  h.context.client.session.get = () => slow
  h.emit("permission.asked", { id: "p1", sessionID: "a", action: "edit", resources: [] })
  h.emit("permission.replied", { sessionID: "a", requestID: "p1" })
  h.emit("session.execution.succeeded", { sessionID: "b" })
  h.emit("form.created", { form: { id: "f1", sessionID: "b", title: "x", fields: [] } })
  release({ agent: "build" })
  await settle()
  assert.deepEqual(fires(h), ["fire:opencode_question"])
})

test("a failed session lookup still raises a blocked permission", async () => {
  const h = harness()
  h.context.client.session.get = async () => { throw new Error("offline") }
  h.emit("permission.asked", { id: "p1", sessionID: "a", action: "edit", resources: [] })
  h.emit("session.execution.succeeded", { sessionID: "b" })
  await settle()
  assert.deepEqual(fires(h), ["fire:opencode_permission"])
})

test("a session another live TUI is viewing alerts there, not here: no fire, toast, or tint", async () => {
  const h = harness({ settled: true })
  h.state.store.tuis.other = { tab: "c", at: h.clock.now(), owner: "other" }
  h.state.permissions.c = 1
  h.emit("permission.asked", { id: "p1", sessionID: "c", action: "edit", resources: [] })
  h.emit("session.execution.succeeded", { sessionID: "c" })
  h.change()
  await settle()
  assert.deepEqual(fires(h), [])
  assert.deepEqual(h.calls.toasts, [])
  assert.deepEqual(h.calls.sink, ["tint:clear"], "no elsewhere tint for the other TUI's session")
})

test("the last viewer keeps alerting for a background session, and another viewer takes over", async () => {
  const h = harness({ settled: true })
  h.state.store.tuis.other = { tab: "d", at: h.clock.now(), owner: "other" }
  h.state.store.owners.c = { tui: "other", at: h.clock.now() }
  h.emit("session.execution.succeeded", { sessionID: "c" })
  await settle()
  assert.deepEqual(fires(h), [], "the other TUI viewed it last")
  h.state.store.owners.c = { tui: "me", at: h.clock.now() }
  h.emit("session.execution.succeeded", { sessionID: "c" })
  await settle()
  assert.deepEqual(fires(h), ["fire:opencode"])
})

test("a session whose last viewer is gone alerts nowhere until it is viewed again", async () => {
  const h = harness({ owned: ["a"] })
  h.state.store.owners.c = { tui: "gone", at: 1 }
  h.emit("permission.asked", { id: "p1", sessionID: "c", action: "edit", resources: [] })
  await settle()
  assert.deepEqual(fires(h), [])
  h.controller.focus("c")
  h.emit("permission.asked", { id: "p2", sessionID: "c", action: "edit", resources: [] })
  await settle()
  assert.deepEqual(fires(h), ["fire:opencode_permission"], "the TUI viewing it owns it")
})

test("viewing a tab records this TUI as its last viewer under the process owner id", () => {
  const h = harness({ owned: [] })
  h.change()
  assert.deepEqual(h.state.store.owners.a, { tui: "me", at: h.clock.now() })
  h.controller.focus("b")
  h.change()
  assert.equal(h.state.store.owners.b.tui, "me")
  h.state.store.owners.ghost = { tui: "nobody", at: 5 }
  h.clock.advance(6000)
  assert.equal(h.state.store.owners.ghost, undefined, "records of TUIs that are gone are pruned")
  h.controller.dispose()
  assert.equal(h.state.store.owners.b.tui, "me", "records survive a reload in the same process")
})

test("without shared storage every session alerts, as a standalone TUI always did", async () => {
  const h = harness({ owned: [] })
  const bare = createController({ ...h.context, storage: undefined }, {}, {
    now: h.clock.now, timers: h.clock.timers, instanceId: "solo", terminal: null,
    sinkDeps: { command: "/opt/notify", env: TMUX_ENV, isExecutable: () => true, spawn: (_c, args) => { h.calls.sink.push(args.join(":")); return { on() {}, unref() {} } } },
  })
  bare.start()
  h.emit("form.created", { form: { id: "f1", sessionID: "d", title: "x", fields: [] } })
  await settle()
  assert.deepEqual(fires(h), ["fire:opencode_question"])
  bare.dispose()
})

test("cleanup stops alerts that are still being checked", async () => {
  const h = harness()
  let release
  h.context.client.session.get = () => new Promise((resolve) => { release = resolve })
  h.emit("session.execution.succeeded", { sessionID: "a" })
  await settle(1)
  h.controller.dispose()
  release({ agent: "build" })
  await settle()
  assert.deepEqual(fires(h), [])
})

// ---- terminal sink ------------------------------------------------------------------------

const PALETTE = JSON.stringify({
  groups: {
    opencode: { bg: "#433c59", accent: "#c4a7e7" },
    opencode_permission: { bg: "#4d4143", accent: "#f6c177" },
    opencode_question: { bg: "default", accent: "#ea9a97" },
  },
  elsewhereBg: { opencode: "#332f48", opencode_permission: "#38313d", opencode_question: "nope" },
})

async function terminalSink(overrides = {}) {
  const writes = []
  const described = []
  let ready = 0
  const sink = createTerminalSink({
    command: "/opt/notify",
    env: {},
    isTTY: true,
    isExecutable: () => true,
    write: (text) => { writes.push(text) },
    describe: async (path) => { described.push(path); return PALETTE },
    onReady: () => { ready += 1 },
    ...overrides,
  })
  await settle()
  return { sink, writes, described, ready: () => ready }
}

const own = (group) => ({ key: `own:${group}`, args: ["tint", "own", group] })
const elsewhere = (group) => ({ key: `elsewhere:${group}`, args: ["tint", "elsewhere", group] })
const CLEAR = { key: "clear", args: ["tint", "clear"] }

test("the palette keeps only #rrggbb backgrounds", () => {
  assert.deepEqual(parsePalette(PALETTE), {
    own: { opencode: "#433c59", opencode_permission: "#4d4143" },
    elsewhere: { opencode: "#332f48", opencode_permission: "#38313d" },
  })
  assert.equal(parsePalette("{}"), undefined)
  assert.equal(parsePalette("not json"), undefined)
})

test("the terminal sink loads the palette once and tells the controller", async () => {
  const t = await terminalSink()
  assert.deepEqual(t.described, ["/opt/notify"])
  assert.equal(t.ready(), 1)
  assert.equal(t.sink.available(), true)
})

test("inside tmux, without a TTY, or without the notifier, the terminal sink does nothing", async () => {
  for (const [name, overrides] of [
    ["tmux", { env: TMUX_ENV }],
    ["no TTY", { isTTY: false }],
    ["no notifier", { isExecutable: () => false }],
  ]) {
    const t = await terminalSink(overrides)
    assert.deepEqual(t.described, [], name)
    assert.equal(t.sink.available(), false, name)
    assert.equal(t.sink.apply(own("opencode")), false, name)
    assert.equal(t.sink.fire("opencode"), false, name)
    assert.deepEqual(t.writes, [], name)
  }
  const bad = await terminalSink({ describe: async () => "{}" })
  assert.equal(bad.ready(), 0)
  assert.equal(bad.sink.available(), false)
  const failed = await terminalSink({ describe: async () => { throw new Error("ENOENT") } })
  assert.equal(failed.sink.available(), false)
})

test("states map to OSC 11 colors, apply only changes, and the first clear is sent", async () => {
  const t = await terminalSink()
  t.sink.apply(CLEAR)
  t.sink.apply(CLEAR)
  t.sink.apply(elsewhere("opencode_permission"))
  t.sink.apply(own("opencode_permission"))
  t.sink.apply(own("opencode_permission"))
  t.sink.apply(own("opencode_question"))
  assert.deepEqual(t.writes, [OSC_RESET, oscBackground("#38313d"), oscBackground("#4d4143"), OSC_RESET])
  assert.equal(oscBackground("#4d4143"), "\x1b]11;#4d4143\x07")
  assert.equal(OSC_RESET, "\x1b]111\x07")
})

test("a fired alert and the elsewhere tint under it both clear on a keypress", async () => {
  const t = await terminalSink()
  t.sink.apply(elsewhere("opencode"))
  t.sink.fire("opencode_permission")
  t.sink.dismiss()
  t.sink.dismiss()
  assert.deepEqual(t.writes, [oscBackground("#332f48"), oscBackground("#4d4143"), OSC_RESET])
})

test("a keypress clears the own tint until the state changes, as the tmux binding does", async () => {
  const t = await terminalSink()
  t.sink.apply(own("opencode"))
  t.sink.dismiss()
  t.sink.apply(own("opencode"))
  t.sink.apply(own("opencode_permission"))
  assert.deepEqual(t.writes, [oscBackground("#433c59"), OSC_RESET, oscBackground("#4d4143")])
})

test("a keypress clears an elsewhere tint whether or not its tab was answered", async () => {
  const t = await terminalSink()
  t.sink.apply(elsewhere("opencode_permission"))
  t.sink.dismiss()
  t.sink.apply(elsewhere("opencode_permission"))
  t.sink.dismiss()
  assert.deepEqual(t.writes, [oscBackground("#38313d"), OSC_RESET])
  t.sink.apply(elsewhere("opencode"))
  assert.deepEqual(t.writes.slice(2), [oscBackground("#332f48")])
})

test("a state that comes back after something else tints again even if an earlier one was dismissed", async () => {
  const t = await terminalSink()
  t.sink.apply(own("opencode"))
  t.sink.dismiss()
  t.sink.apply(CLEAR)
  t.sink.apply(own("opencode"))
  t.sink.dismiss()
  t.sink.apply(elsewhere("opencode_permission"))
  t.sink.apply(own("opencode"))
  assert.deepEqual(t.writes, [
    oscBackground("#433c59"), OSC_RESET, oscBackground("#433c59"), OSC_RESET,
    oscBackground("#38313d"), oscBackground("#433c59"),
  ])
})

test("a keypress with nothing tinted writes nothing", async () => {
  const t = await terminalSink()
  t.sink.apply(CLEAR)
  t.sink.dismiss()
  assert.deepEqual(t.writes, [OSC_RESET])
})

test("a focused terminal gets no alert tint; unknown or blurred focus keeps it", async () => {
  const t = await terminalSink()
  t.sink.focus(true)
  assert.equal(t.sink.fire("opencode"), false)
  t.sink.focus(false)
  assert.equal(t.sink.fire("opencode"), true)
  t.sink.dismiss()
  t.sink.focus(undefined)
  assert.equal(t.sink.fire("opencode"), true)
  assert.deepEqual(t.writes, [oscBackground("#433c59"), OSC_RESET, oscBackground("#433c59")])
})

test("release restores the terminal background once, and a write failure is contained", async () => {
  const t = await terminalSink()
  t.sink.apply(own("opencode"))
  assert.equal(t.sink.release(), true)
  assert.equal(t.sink.release(), false)
  assert.deepEqual(t.writes, [oscBackground("#433c59"), OSC_RESET])
  const early = await terminalSink()
  assert.equal(early.sink.release(), true, "nothing written yet: an earlier tint may remain")
  const broken = await terminalSink({ write: () => { throw new Error("EPIPE") } })
  assert.equal(broken.sink.apply(own("opencode")), false)
  assert.equal(broken.sink.release(), false)
})

test("outside tmux the controller fires and tints through the terminal sink and clears on dismiss", async () => {
  const t = await terminalSink()
  const h = harness({ terminal: t.sink, settled: true, realSink: { command: "/opt/notify", env: {}, isExecutable: () => true, spawn: () => { throw new Error("no tmux") } } })
  h.change()
  h.emit("session.execution.succeeded", { sessionID: "b" })
  await settle()
  h.controller.dismiss()
  h.controller.terminalFocus(true)
  h.emit("session.execution.succeeded", { sessionID: "b" })
  await settle()
  assert.deepEqual(t.writes, [OSC_RESET, oscBackground("#433c59"), OSC_RESET])
  h.controller.dispose()
  assert.deepEqual(t.writes.at(-1), OSC_RESET)
})

test("terminalTint false builds no terminal sink", () => {
  const h = harness({ options: { terminalTint: false } })
  assert.doesNotThrow(() => h.controller.dismiss())
  assert.doesNotThrow(() => h.controller.terminalFocus(true))
})
