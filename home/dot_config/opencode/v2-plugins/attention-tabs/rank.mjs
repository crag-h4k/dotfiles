// ~/.config/opencode/v2-plugins/attention-tabs/rank.mjs
// Pure ranking, activity moves, and TUI election for attention-tabs. No host
// imports, so every TUI that reads the same shared state reaches the same answer.

// Urgency orders the jump, the banner, and the tint. It never moves a tab.
export const RANK = Object.freeze({ permission: 4, error: 4, question: 3, completion: 2, none: 0 })

export const KIND_LABEL = Object.freeze({
  permission: "Permission needed",
  error: "Error",
  question: "Question waiting",
  completion: "Finished",
})

// One notifier group per class; the notifier owns the colors and sounds.
const SINK_GROUP = Object.freeze({
  permission: "opencode_permission",
  error: "opencode_permission",
  question: "opencode_question",
  completion: "opencode",
})

const finite = (value) => (Number.isFinite(value) ? value : undefined)

function earliest(members) {
  const times = members.map((member) => finite(member.updated)).filter((time) => time !== undefined)
  return times.length > 0 ? Math.min(...times) : 0
}

/**
 * Classify one tab over its whole session family.
 * members: one entry per session in the family, { permissions, questions, updated }.
 * unread: the tab's own "activity" or "error" marker. updated: the root session's.
 * since dates the wait: the earliest session that is actually waiting, so the
 * value is the same in every TUI that reads the same server state.
 */
export function familyState({ members = [], unread, updated } = {}) {
  const permission = members.filter((member) => member.permissions > 0)
  const question = members.filter((member) => member.questions > 0)
  if (permission.length > 0) return { kind: "permission", rank: RANK.permission, since: earliest(permission) }
  if (unread === "error") return { kind: "error", rank: RANK.error, since: finite(updated) ?? 0 }
  if (question.length > 0) return { kind: "question", rank: RANK.question, since: earliest(question) }
  if (unread === "activity") return { kind: "completion", rank: RANK.completion, since: finite(updated) ?? 0 }
  return { kind: "none", rank: RANK.none, since: 0 }
}

/**
 * The moves that take each tab in a batch of activity to the right end, oldest
 * activity first, so the newest ends furthest right. batch holds [sessionID, at]
 * pairs; closed tabs are ignored. Batch tabs that already end the bar in that
 * order stay put, so replaying a batch on its own result moves nothing. Indexes
 * use the host's remove-then-insert semantics.
 */
export function activityMoves(order, batch) {
  const open = new Set(order)
  const tail = [...batch]
    .filter(([id]) => open.has(id))
    .sort((a, b) => (Number(a[1]) || 0) - (Number(b[1]) || 0) || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
    .map(([id]) => id)
  let keep = tail.length
  for (; keep > 0; keep -= 1) {
    const moving = new Set(tail.slice(keep))
    const rest = order.filter((id) => !moving.has(id))
    if (tail.slice(0, keep).every((id, index) => rest[rest.length - keep + index] === id)) break
  }
  const bar = [...order]
  return tail.slice(keep).map((id) => {
    bar.splice(bar.indexOf(id), 1)
    bar.push(id)
    return { id, index: bar.length - 1 }
  })
}

/** A short, order-independent name for a set of tabs. TUIs that share one tab list publish the same key. */
export function listKey(ids) {
  let hash = 0x811c9dc5
  for (const char of [...ids].sort().join("\n")) {
    hash ^= char.charCodeAt(0)
    hash = Math.imul(hash, 0x01000193) >>> 0
  }
  return hash.toString(36)
}

/** Tabs that need you, most urgent first: highest rank, then longest-waiting. */
export function urgentOrder(entries) {
  return entries
    .map((entry, index) => ({ entry, index }))
    .filter(({ entry }) => entry.rank > 0)
    .sort((a, b) =>
      b.entry.rank - a.entry.rank ||
      (Number(a.entry.since) || 0) - (Number(b.entry.since) || 0) ||
      b.index - a.index,
    )
    .map(({ entry }) => entry)
}

/** The next urgent tab after the one in view, wrapping around; the tab in view is skipped. */
export function nextUrgent(entries, activeID) {
  const urgent = urgentOrder(entries)
  const at = urgent.findIndex((entry) => entry.sessionID === activeID)
  const ordered = at < 0 ? urgent : [...urgent.slice(at + 1), ...urgent.slice(0, at)]
  return ordered[0]
}

/** The top-ranked urgent tab other than the given one. */
export function topOther(entries, currentID) {
  return urgentOrder(entries).find((entry) => entry.sessionID !== currentID)
}

const clear = () => ({ key: "clear", args: ["tint", "clear"] })

/**
 * What a sink should show: the tab in view wins, then the strongest other tab
 * that is waiting on you, then nothing. A finished tab elsewhere is not waiting,
 * and with many tabs one is nearly always unread, so counting it would leave
 * every pane tinted with nothing to answer. The key names the state so the
 * caller can apply changes only. The caller passes only the tabs it owns.
 *
 * An elsewhere key also names every tab that is waiting, not only the strongest
 * one's group. A keypress or click in the pane clears the tint without telling
 * the plugin, and the caller sends nothing for an unchanged key, so a key made of
 * the group alone would leave the pane quiet when a second tab, or the same tab a
 * second time, starts waiting.
 */
export function sinkState(entries, activeID) {
  const own = entries.find((entry) => entry.sessionID === activeID)
  const from = (scope, kind, name = "") => ({
    key: `${scope}:${SINK_GROUP[kind]}${name}`,
    args: ["tint", scope, SINK_GROUP[kind]],
  })
  if (own && own.rank > 0) return from("own", own.kind)
  const waiting = entries.filter((entry) => entry.sessionID !== activeID && entry.kind !== "completion" && entry.rank > 0)
  const other = topOther(waiting, activeID)
  if (!other) return clear()
  const names = waiting.map((entry) => `${entry.sessionID}=${entry.kind}`).sort().join(",")
  return from("elsewhere", other.kind, `:${names}`)
}

const live = (entry, now, ttlMs) =>
  Boolean(entry) && typeof entry === "object" && typeof entry.at === "number" && now - entry.at < ttlMs

// A TUI process can host several controllers over its life (setup runs twice at
// start, and a reload replaces it), so ownership names the process, not the
// controller. Entries without an owner field name themselves.
export const ownerFor = (id, entry) => (typeof entry?.owner === "string" ? entry.owner : id)

/**
 * The TUI that alerts for a session root. On a shared server every TUI receives
 * every session's events, so the rest must stay quiet: a TUI viewing the root
 * answers for it, else the live TUI that viewed it last, else none. self is this
 * TUI's owner id and selfTab its own view, which is newer than anything it has
 * published. Two TUIs viewing one root both answer; for anyone else the latest
 * heartbeat wins, so every TUI picks the same one.
 */
export function ownerOf(store, root, { now, ttlMs, self, selfTab }) {
  if (!root) return undefined
  if (selfTab === root) return self
  const tuis = store && typeof store === "object" && store.tuis && typeof store.tuis === "object" ? store.tuis : {}
  let viewer
  const alive = new Set()
  for (const [id, entry] of Object.entries(tuis)) {
    if (!live(entry, now, ttlMs)) continue
    const owner = ownerFor(id, entry)
    alive.add(owner)
    if (owner === self || entry.tab !== root) continue
    if (!viewer || entry.at > viewer.at || (entry.at === viewer.at && owner < viewer.owner)) viewer = { owner, at: entry.at }
  }
  if (viewer) return viewer.owner
  const last = store?.owners?.[root]?.tui
  if (typeof last !== "string") return undefined
  if (last === self) return self
  return alive.has(last) ? last : undefined
}

/**
 * The one TUI that moves tabs. TUIs on a server that show the same tab list
 * (scope "global", or "cwd" in one directory) share it, and every one of them
 * hears every event, so two movers would replay each other's moves. Among the
 * live TUIs that publish this list key, the lowest controller id wins, so every
 * TUI picks the same one. Entries older than ttlMs drop out, so a crashed mover
 * hands over.
 */
export function moverOf(store, { now, ttlMs, self, list }) {
  const tuis = store && typeof store === "object" && store.tuis && typeof store.tuis === "object" ? store.tuis : {}
  let mover = self
  for (const [id, entry] of Object.entries(tuis)) {
    if (id === self || !live(entry, now, ttlMs) || entry.list !== list) continue
    if (id < mover) mover = id
  }
  return mover
}
