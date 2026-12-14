// ~/.config/opencode/v2-plugins/attention-tabs/controller.mjs
// The attention-tabs core: ranks tabs, moves tabs on activity, toasts, jumps,
// the shared active set, session ownership, alerts, and the optional tmux and terminal
// sinks. It has no JSX and no Solid, so the plugin harness test drives it with a
// fake context. tui.tsx supplies the reactivity: it calls signature() inside a
// memo and changed() from an effect.
import { appendFileSync } from "node:fs"
import { hostname } from "node:os"
import { ALERT_EVENTS, createAlerts } from "./alerts.mjs"
import {
  KIND_LABEL,
  activityMoves,
  familyState,
  listKey,
  moverOf,
  nextUrgent,
  ownerFor,
  ownerOf,
  sinkState,
  topOther,
} from "./rank.mjs"
import { createSink, createTerminalSink } from "./sink.mjs"

// order: "activity" moves a tab to the right end on activity; "default" leaves
// OpenCode's own order alone.
export const ORDERS = Object.freeze(["activity", "default"])

export const DEFAULTS = Object.freeze({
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

const STORE_KEY = "attention-tabs.active"
const JUMP = "attention.jump"
const PAUSE = "attention.sort.pause"
const TOAST_MS = 8000
// Last-viewer records kept in the shared store, newest first.
const OWNERS_MAX = 200
// A controller that replaces another (a reload) starts within milliseconds of the old
// one's release, and the notifier takes about 100 ms per call, so a tint sent in that
// window can be erased by the old clear. Measured: lost up to 13 of 36 at 0 ms, never
// at 300 ms. A clear is safe to send at once, so only a tint waits.
export const SINK_SETTLE_MS = 400
const TITLE_MAX = 40
const VARIANT = { permission: "warning", question: "info" }

const flag = (value, fallback) => (typeof value === "boolean" ? value : fallback)
const text = (value, fallback) => (typeof value === "string" && value.trim() !== "" ? value : fallback)

export function normalizeOptions(raw) {
  const options = raw && typeof raw === "object" ? raw : {}
  let jumpKey = DEFAULTS.jumpKey
  if (options.jumpKey === false || options.jumpKey === "" || options.jumpKey === "none") jumpKey = false
  else if (typeof options.jumpKey === "string") jumpKey = options.jumpKey
  return {
    order: ORDERS.includes(options.order) ? options.order : DEFAULTS.order,
    jumpKey,
    toast: flag(options.toast, DEFAULTS.toast),
    banner: flag(options.banner, DEFAULTS.banner),
    tmuxSink: flag(options.tmuxSink, DEFAULTS.tmuxSink),
    terminalTint: flag(options.terminalTint, DEFAULTS.terminalTint),
    notifierCommand: text(options.notifierCommand, DEFAULTS.notifierCommand),
    debounceMs: Number.isFinite(options.debounceMs) && options.debounceMs >= 0 ? options.debounceMs : DEFAULTS.debounceMs,
    activeTtlMs: Number.isFinite(options.activeTtlMs) && options.activeTtlMs > 0
      ? Math.max(1000, options.activeTtlMs)
      : DEFAULTS.activeTtlMs,
    debugLog: text(options.debugLog, undefined),
  }
}

const brief = (entries) => entries.map((entry) => `${entry.sessionID.slice(-6)}:${entry.rank}`)
const clip = (value, max) => (value.length > max ? `${value.slice(0, max - 1)}…` : value)

export function createController(ctx, rawOptions, deps = {}) {
  const options = normalizeOptions(rawOptions)
  const sorting = options.order === "activity"
  const now = deps.now ?? (() => Date.now())
  const timers = deps.timers ?? { setTimeout, clearTimeout, setInterval, clearInterval }
  const untrack = deps.untrack ?? ((fn) => fn())
  const instanceId = deps.instanceId ?? `${process.pid}.${Math.random().toString(36).slice(2, 8)}`
  // Ownership outlives a controller: a reload in the same TUI process keeps it.
  const ownerId = deps.ownerId ?? (deps.instanceId ? deps.instanceId : `${hostname()}:${process.pid}`)
  const sink = !options.tmuxSink
    ? null
    : "sink" in deps
      ? deps.sink
      : createSink({ command: options.notifierCommand, ...deps.sinkDeps })
  // Built before the functions it calls back into; onReady runs only after the
  // palette loads, well after setup returns.
  const terminal = !options.terminalTint
    ? null
    : "terminal" in deps
      ? deps.terminal
      : createTerminalSink({
        command: options.notifierCommand,
        onReady: () => { if (!disposed) untrack(() => applySink(snapshot())) },
        ...deps.terminalDeps,
      })
  const sinks = [sink, terminal].filter(Boolean)

  const heartbeatMs = Math.max(250, Math.floor(options.activeTtlMs / 3))
  const pruneMs = options.activeTtlMs * 4
  const unsubscribe = []
  const synced = new Set()
  // Tabs waiting to move to the right end, with the server time of their latest activity.
  const pending = new Map()
  let sortTimer
  let heartbeat
  let settleTimer
  const settleUntil = now() + SINK_SETTLE_MS
  let paused = false
  let disposed = false
  let published = { tab: undefined, list: undefined, at: 0 }
  let alerts

  const debug = (event, detail = {}) => {
    if (!options.debugLog) return
    try {
      appendFileSync(options.debugLog, `${JSON.stringify({ t: now(), id: instanceId, event, ...detail })}\n`)
    } catch {}
  }

  // Shared with every TUI through durable storage; each TUI owns only its own entry.
  const shared = (() => {
    try {
      if (typeof ctx.storage?.store !== "function") return undefined
      const [state, update] = ctx.storage.store(STORE_KEY, { initial: { tuis: {} } })
      return { state, update }
    } catch {
      return undefined
    }
  })()

  function snapshot() {
    const tabs = ctx.ui.tabs.list()
    const entries = tabs.map((tab) => {
      const family = new Set([tab.sessionID, ...(ctx.data.session.family(tab.sessionID) ?? [])])
      const members = [...family].map((id) => {
        const session = ctx.data.session.get(id)
        return {
          permissions: ctx.data.session.permission.list(id)?.length ?? 0,
          questions: ctx.data.session.form.list(id, session?.location)?.length ?? 0,
          updated: session?.time?.updated,
        }
      })
      const state = familyState({
        members,
        unread: tab.unread,
        updated: ctx.data.session.get(tab.sessionID)?.time?.updated,
      })
      return { sessionID: tab.sessionID, title: tab.title, ...state }
    })
    return { entries, activeID: tabs.find((tab) => tab.active)?.sessionID }
  }

  // Order independent, so the plugin's own moves never retrigger the effect.
  function signature() {
    const { entries, activeID } = snapshot()
    return JSON.stringify([
      activeID ?? null,
      entries.map((entry) => [entry.sessionID, entry.rank, entry.kind, entry.since]).sort((a, b) => (a[0] < b[0] ? -1 : 1)),
    ])
  }

  function currentList() {
    return listKey(ctx.ui.tabs.list().map((tab) => tab.sessionID))
  }

  // Without shared storage there is nobody to agree with, so this TUI moves its own tabs.
  function isMover() {
    if (!shared) return true
    return moverOf(shared.state, { now: now(), ttlMs: options.activeTtlMs, self: instanceId, list: currentList() }) === instanceId
  }

  function publishActive(activeID, force = false) {
    if (!shared) return
    const at = now()
    const list = currentList()
    if (!force && activeID === published.tab && list === published.list && at - published.at < heartbeatMs) return
    published = { tab: activeID, list, at }
    void shared
      .update((draft) => {
        if (!draft.tuis || typeof draft.tuis !== "object") draft.tuis = {}
        if (!draft.owners || typeof draft.owners !== "object") draft.owners = {}
        draft.tuis[instanceId] = { tab: activeID ?? null, list, at, owner: ownerId }
        // The heartbeat refreshes this too, so the latest viewer keeps the record.
        if (activeID) draft.owners[activeID] = { tui: ownerId, at }
        for (const [id, entry] of Object.entries(draft.tuis)) {
          if (id !== instanceId && !(typeof entry?.at === "number" && at - entry.at < pruneMs)) delete draft.tuis[id]
        }
        // Drop records whose TUI is gone, and keep only the newest.
        const present = new Set(Object.entries(draft.tuis).map(([id, entry]) => ownerFor(id, entry)))
        const kept = new Set(Object.entries(draft.owners)
          .filter(([, entry]) => present.has(entry?.tui))
          .sort((a, b) => (Number(b[1].at) || 0) - (Number(a[1].at) || 0))
          .slice(0, OWNERS_MAX)
          .map(([root]) => root))
        for (const root of Object.keys(draft.owners)) if (!kept.has(root)) delete draft.owners[root]
      })
      .catch(() => debug("publish-failed"))
  }

  // On a shared server every TUI hears every session; only the owner alerts.
  // Without shared storage there is nothing to compare, so every session counts.
  function owns(sessionID) {
    if (!shared) return true
    const root = ctx.data.session.root(sessionID) ?? sessionID
    return ownerOf(shared.state, root, {
      now: now(),
      ttlMs: options.activeTtlMs,
      self: ownerId,
      selfTab: currentRoot(),
    }) === ownerId
  }

  function syncSession(id) {
    const location = ctx.data.session.get(id)?.location
    return Promise.all([ctx.data.session.permission.sync(id), ctx.data.session.form.sync(id, location)])
  }

  // Fetch the request lists for one session, then recompute: a tab can only rank
  // on data the client has. The calls start synchronously.
  function refresh(id) {
    let pending
    try {
      pending = syncSession(id)
    } catch (error) {
      pending = Promise.reject(error)
    }
    void pending.catch(() => debug("sync-failed", { id })).then(() => changed())
  }

  function syncNewTabs(entries) {
    for (const entry of entries) {
      if (synced.has(entry.sessionID)) continue
      synced.add(entry.sessionID)
      const family = new Set([entry.sessionID, ...(ctx.data.session.family(entry.sessionID) ?? [])])
      for (const id of family) refresh(id)
    }
  }

  function currentRoot() {
    const route = ctx.ui.router.current()
    return route?.type === "session" ? ctx.data.session.root(route.sessionID) : undefined
  }

  function notify(sessionID, kind, message) {
    if (!options.toast || disposed) return
    const root = ctx.data.session.root(sessionID)
    // The host adds its clickable Open action only for a different root.
    if (!root || root === currentRoot()) return
    if (!owns(sessionID)) return
    debug("toast", { root, kind })
    ctx.ui.toast.show({ sessionID: root, message, variant: VARIANT[kind], duration: TOAST_MS })
  }

  function applySink({ entries, activeID }) {
    if (sinks.length === 0) return
    // Another TUI's session is that TUI's to show; the tab in view is always ours.
    const state = sinkState(entries.filter((entry) => entry.sessionID === activeID || owns(entry.sessionID)), activeID)
    const wait = settleUntil - now()
    if (state.key !== "clear" && wait > 0) {
      if (settleTimer === undefined) {
        settleTimer = timers.setTimeout(() => {
          settleTimer = undefined
          if (!disposed) untrack(() => applySink(snapshot()))
        }, wait)
      }
      return
    }
    if (sinks.map((target) => target.apply(state)).some(Boolean)) debug("sink", { key: state.key })
  }

  function scheduleSort() {
    if (!sorting || disposed) return
    if (sortTimer !== undefined) timers.clearTimeout(sortTimer)
    sortTimer = timers.setTimeout(runSort, options.debounceMs)
  }

  function leaderPending() {
    return typeof ctx.keymap?.pending === "function" && ctx.keymap.pending().length > 0
  }

  function runSort() {
    sortTimer = undefined
    if (disposed || !sorting) return
    if (paused) {
      pending.clear()
      return
    }
    if (leaderPending()) {
      sortTimer = timers.setTimeout(runSort, options.debounceMs)
      return
    }
    sortNow()
  }

  // Activity on a tab: a turn started or ended, or it or a subagent is waiting on
  // a permission or a question. Viewing a tab is not activity. The event's server
  // time orders a batch, so every TUI would order it the same way.
  function promote(sessionID, event) {
    if (!sorting || paused || disposed || !sessionID) return
    const id = ctx.data.session.root(sessionID) ?? sessionID
    if (!untrack(() => ctx.ui.tabs.list()).some((tab) => tab.sessionID === id)) return
    const at = Number.isFinite(event?.created) ? event.created : now()
    pending.set(id, Math.max(pending.get(id) ?? 0, at))
    scheduleSort()
  }

  function sortNow() {
    const batch = [...pending]
    pending.clear()
    if (batch.length === 0) return []
    const executed = []
    untrack(() => {
      if (!isMover()) {
        debug("sort-skipped", { batch: batch.map(([id]) => id.slice(-6)) })
        return
      }
      const order = ctx.ui.tabs.list().map((tab) => tab.sessionID)
      const plan = activityMoves(order, batch)
      if (options.debugLog && plan.length > 0) debug("sort", { order: order.map((id) => id.slice(-6)), plan })
      for (const move of plan) {
        if (ctx.ui.tabs.move(move.id, move.index) === false) break
        executed.push(move)
      }
    })
    if (executed.length > 0) debug("move", { moves: executed })
    return executed
  }

  // Called from an effect whenever signature() changes, and from events.
  function changed() {
    if (disposed) return
    untrack(() => {
      const snap = snapshot()
      if (options.debugLog) debug("changed", { order: brief(snap.entries), active: snap.activeID ?? null })
      publishActive(snap.activeID)
      applySink(snap)
      syncNewTabs(snap.entries)
    })
  }

  function bannerTarget(sessionID) {
    if (!options.banner) return undefined
    const { entries } = snapshot()
    // Completion still ranks for jump and tint, but should not leave a banner behind.
    const top = topOther(entries.filter((entry) => entry.kind !== "completion"), ctx.data.session.root(sessionID))
    if (!top) return undefined
    const keys = ctx.keymap?.shortcuts?.(JUMP) ?? []
    const hint = keys[0] ? ` (click or ${keys[0]})` : " (click)"
    const title = clip(top.title || top.sessionID, TITLE_MAX)
    return { sessionID: top.sessionID, kind: top.kind, title, label: `${KIND_LABEL[top.kind]}: ${title}${hint}` }
  }

  function focus(sessionID) {
    return ctx.ui.tabs.focus(sessionID)
  }

  function jump() {
    const { entries, activeID } = untrack(snapshot)
    const next = nextUrgent(entries, activeID)
    if (!next) return undefined
    debug("jump", { to: next.sessionID })
    focus(next.sessionID)
    return next.sessionID
  }

  function togglePause() {
    if (!sorting) {
      ctx.ui.toast.show({ message: 'Tabs keep OpenCode\'s order. Set the order option to "activity" to sort them.', variant: "info" })
      return
    }
    paused = !paused
    if (paused) pending.clear()
    ctx.ui.toast.show({ message: paused ? "Activity tab order paused" : "Activity tab order resumed", variant: "info" })
  }

  function commands() {
    return [
      {
        id: JUMP,
        title: "Jump to the tab that needs attention",
        description: "Focus the most urgent other tab; repeat to step through the rest.",
        group: "Tabs",
        palette: true,
        slash: { name: "attention-jump" },
        bind: options.jumpKey,
        enabled: () => ctx.ui.tabs.enabled(),
        run: () => { jump() },
      },
      {
        id: PAUSE,
        title: "Pause or resume activity tab order",
        group: "Tabs",
        palette: true,
        slash: { name: "attention-sort" },
        bind: false,
        enabled: () => ctx.ui.tabs.enabled(),
        run: () => { togglePause() },
      },
    ]
  }

  function start() {
    const on = (type, handler) => {
      unsubscribe.push(ctx.data.on(type, (event) => { if (!disposed) handler(event) }))
    }
    on("permission.asked", (event) => {
      const { sessionID, action } = event.data
      refresh(sessionID)
      promote(sessionID, event)
      notify(sessionID, "permission", `${KIND_LABEL.permission}${action ? `: ${action}` : ""}`)
    })
    on("permission.replied", (event) => refresh(event.data.sessionID))
    on("form.created", (event) => {
      const { sessionID, title } = event.data.form
      refresh(sessionID)
      promote(sessionID, event)
      notify(sessionID, "question", `${KIND_LABEL.question}${title ? `: ${clip(title, 80)}` : ""}`)
    })
    on("form.replied", (event) => refresh(event.data.sessionID))
    on("form.cancelled", (event) => refresh(event.data.sessionID))
    // One start and one end per busy period. Only a root session has a tab, so a
    // subagent's own turns never move one. A shutdown or idle eviction is not activity.
    const isRoot = (sessionID) => ctx.data.session.root(sessionID) === sessionID
    on("session.execution.started", (event) => { if (isRoot(event.data.sessionID)) promote(event.data.sessionID, event) })
    on("session.execution.succeeded", (event) => {
      if (isRoot(event.data.sessionID)) promote(event.data.sessionID, event)
      changed()
    })
    on("session.execution.failed", (event) => { if (isRoot(event.data.sessionID)) promote(event.data.sessionID, event) })
    on("session.execution.interrupted", (event) => {
      if (event.data.reason === "user" && isRoot(event.data.sessionID)) promote(event.data.sessionID, event)
    })
    on("session.viewed", () => changed())
    // Alerts get their own listeners; the event's type is passed along because
    // the handler is shared.
    alerts = createAlerts({
      getSession: (input) => ctx.client.session.get(input),
      owns,
      fire: (group, sessionID) => {
        debug("fire", { group, root: ctx.data.session.root(sessionID) ?? sessionID })
        for (const target of sinks) target.fire?.(group)
      },
      onError: (error) => debug("alert-failed", { error: String(error) }),
    })
    for (const type of [...ALERT_EVENTS, "permission.replied"]) on(type, (event) => alerts.handle({ ...event, type }))
    // The heartbeat keeps this TUI's active-tab entry alive, so ownership and the
    // mover election stay current.
    heartbeat = timers.setInterval(() => {
      if (disposed) return
      const activeID = untrack(() => ctx.ui.tabs.list().find((tab) => tab.active)?.sessionID)
      publishActive(activeID, true)
      if (options.debugLog) {
        const raw = untrack(() => ctx.ui.tabs.list().map((tab) =>
          `${tab.sessionID.slice(-6)}:${tab.busy ? "busy" : ""}${tab.attention ? "+attn" : ""}${tab.unread ? `+${tab.unread}` : ""}`))
        const entries = Object.entries(shared?.state?.tuis ?? {}).map(([id, entry]) => `${id}=${entry?.tab ? String(entry.tab).slice(-6) : "none"}@${entry?.at}`)
        debug("tick", { active: activeID ?? null, mover: untrack(isMover), tabs: raw, shared: entries })
      }
    }, heartbeatMs)
    debug("start", { options: { ...options }, sink: sinkAvailable() })
  }

  function sinkAvailable() {
    return sinks.some((target) => (typeof target.available === "function" ? target.available() : true))
  }

  function dispose() {
    if (disposed) return
    disposed = true
    for (const stop of unsubscribe.splice(0)) stop()
    alerts?.dispose()
    if (sortTimer !== undefined) timers.clearTimeout(sortTimer)
    if (heartbeat !== undefined) timers.clearInterval(heartbeat)
    if (settleTimer !== undefined) timers.clearTimeout(settleTimer)
    sortTimer = heartbeat = settleTimer = undefined
    pending.clear()
    // Nothing keeps watching the pane after this, so drop whatever tint this TUI
    // left on it rather than leave it for the next keypress.
    for (const target of sinks) target.release?.()
    if (shared) {
      // Owner records stay: a reload in this process keeps them, and once the
      // process is gone its records name no live TUI, so nobody alerts for them.
      void shared
        .update((draft) => { if (draft.tuis) delete draft.tuis[instanceId] })
        .catch(() => {})
    }
    debug("dispose")
  }

  return {
    options,
    start,
    dispose,
    snapshot,
    signature,
    changed,
    sortNow,
    bannerTarget,
    focus,
    jump,
    commands,
    togglePause,
    owns,
    isPaused: () => paused,
    sinkAvailable,
    // Terminal sink input from tui.tsx: a keypress clears an alert tint, and the
    // terminal's focus reports drive its focus gate.
    dismiss: () => terminal?.dismiss?.(),
    terminalFocus: (value) => terminal?.focus?.(value),
  }
}
