// tests/test_opencode_attention_rank.mjs
import assert from "node:assert/strict"
import test from "node:test"
import {
  RANK,
  activityMoves,
  familyState,
  listKey,
  moverOf,
  nextUrgent,
  ownerOf,
  sinkState,
  topOther,
  urgentOrder,
} from "../home/dot_config/opencode/v2-plugins/attention-tabs/rank.mjs"

const tab = (sessionID, rank = 0, since = 0, kind) => ({
  sessionID,
  rank,
  since,
  kind: kind ?? ({ 4: "permission", 3: "question", 2: "completion", 0: "none" })[rank],
})

// Apply a plan with the host's remove-then-insert move semantics.
function apply(order, plan) {
  const result = [...order]
  for (const { id, index } of plan) {
    result.splice(result.indexOf(id), 1)
    result.splice(index, 0, id)
  }
  return result
}

const ids = (entries) => entries.map((entry) => entry.sessionID)

test("the ladder puts permission and error above question above completion above idle", () => {
  assert.deepEqual(RANK, { permission: 4, error: 4, question: 3, completion: 2, none: 0 })
  const one = (extra) => familyState({ members: [{ permissions: 0, questions: 0, updated: 5 }], updated: 5, ...extra })
  assert.deepEqual(one({}), { kind: "none", rank: 0, since: 0 })
  assert.equal(one({ unread: "activity" }).rank, 2)
  assert.equal(one({ unread: "error" }).kind, "error")
  assert.equal(one({ unread: "error" }).rank, 4)
  assert.equal(
    familyState({ members: [{ permissions: 0, questions: 1, updated: 5 }], updated: 5 }).rank,
    3,
  )
  assert.equal(
    familyState({ members: [{ permissions: 1, questions: 0, updated: 5 }], updated: 5 }).kind,
    "permission",
  )
})

test("permission beats a question, an error, and a completion on the same tab", () => {
  const state = familyState({
    members: [{ permissions: 1, questions: 2, updated: 9 }],
    unread: "error",
    updated: 9,
  })
  assert.equal(state.kind, "permission")
  const question = familyState({ members: [{ permissions: 0, questions: 1, updated: 9 }], unread: "activity", updated: 9 })
  assert.equal(question.kind, "question")
})

test("a subagent's pending request lifts the whole tab and dates from that session", () => {
  const state = familyState({
    members: [
      { permissions: 0, questions: 0, updated: 100 },
      { permissions: 1, questions: 0, updated: 70 },
      { permissions: 1, questions: 0, updated: 90 },
    ],
    updated: 100,
  })
  assert.deepEqual(state, { kind: "permission", rank: 4, since: 70 })
})

test("completion and error date from the root session; idle and busy carry no date", () => {
  assert.equal(familyState({ members: [{ permissions: 0, questions: 0, updated: 3 }], unread: "activity", updated: 40 }).since, 40)
  assert.equal(familyState({ members: [{ permissions: 0, questions: 0, updated: 3 }], updated: 40 }).since, 0)
  assert.equal(familyState({ members: [], unread: "error", updated: undefined }).since, 0)
})

test("activity moves one tab to the right end and leaves the rest in the order you gave them", () => {
  const order = ["a", "b", "c", "d"]
  const plan = activityMoves(order, [["b", 50]])
  assert.deepEqual(plan, [{ id: "b", index: 3 }])
  assert.deepEqual(apply(order, plan), ["a", "c", "d", "b"])
})

test("a batch moves oldest activity first, so the newest ends furthest right", () => {
  const order = ["a", "b", "c", "d"]
  const plan = activityMoves(order, [["c", 90], ["a", 10], ["b", 50]])
  assert.deepEqual(apply(order, plan), ["d", "a", "b", "c"])
  // Equal times fall back to the session id, so every TUI orders a batch the same way.
  assert.deepEqual(apply(order, activityMoves(order, [["c", 5], ["b", 5]])), ["a", "d", "b", "c"])
})

test("a tab already at the end, a closed tab, and an empty batch move nothing", () => {
  assert.deepEqual(activityMoves(["a", "b"], [["b", 9]]), [])
  assert.deepEqual(activityMoves(["a", "b"], [["gone", 9]]), [])
  assert.deepEqual(activityMoves(["a", "b"], []), [])
  assert.deepEqual(activityMoves([], [["a", 1]]), [])
})

test("batch tabs that already end the bar in order stay put; only the rest move", () => {
  const order = ["a", "b", "c", "d"]
  // c and d already end the bar oldest first, so only b moves.
  assert.deepEqual(activityMoves(order, [["c", 1], ["d", 2], ["b", 3]]), [{ id: "b", index: 3 }])
  // c is newer than d, so c alone moves past d.
  assert.deepEqual(activityMoves(order, [["d", 1], ["c", 2]]), [{ id: "c", index: 3 }])
  assert.deepEqual(apply(order, activityMoves(order, [["d", 1], ["c", 2]])), ["a", "b", "d", "c"])
})

test("every batch ends the bar in time order, with at most one move per tab, and a replay moves nothing", () => {
  let seed = 7
  const random = () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296
  for (let round = 0; round < 300; round += 1) {
    const order = Array.from({ length: 1 + Math.floor(random() * 9) }, (_, index) => `t${index}`)
    const batch = order.filter(() => random() < 0.4).map((id) => [id, Math.floor(random() * 4) * 10])
    const plan = activityMoves(order, batch)
    const result = apply(order, plan)
    const expected = batch
      .toSorted((a, b) => a[1] - b[1] || (a[0] < b[0] ? -1 : 1))
      .map(([id]) => id)
    assert.deepEqual(result.slice(order.length - expected.length), expected, `round ${round}`)
    assert.deepEqual(result.slice(0, order.length - expected.length), order.filter((id) => !expected.includes(id)), `others kept their order in round ${round}`)
    assert.ok(plan.length <= batch.length, `too many moves in round ${round}`)
    assert.deepEqual(activityMoves(result, batch), [], `replay moved in round ${round}`)
  }
})

test("a list key names the set of tabs, not their order", () => {
  assert.equal(listKey(["a", "b", "c"]), listKey(["c", "a", "b"]))
  assert.notEqual(listKey(["a", "b"]), listKey(["a", "b", "c"]))
  assert.notEqual(listKey(["ab"]), listKey(["a", "b"]))
  assert.equal(typeof listKey([]), "string")
})

test("jump order is rank first, then longest-waiting first", () => {
  const entries = [tab("a"), tab("c", 2, 5), tab("q", 3, 9), tab("p1", 4, 50), tab("p2", 4, 20)]
  assert.deepEqual(ids(urgentOrder(entries)), ["p2", "p1", "q", "c"])
})

test("jump repeats through the urgent set and skips the tab you are on", () => {
  const entries = [tab("a"), tab("c", 2, 5), tab("q", 3, 9), tab("p", 4, 20)]
  assert.equal(nextUrgent(entries, "a").sessionID, "p")
  assert.equal(nextUrgent(entries, "p").sessionID, "q")
  assert.equal(nextUrgent(entries, "q").sessionID, "c")
  assert.equal(nextUrgent(entries, "c").sessionID, "p")
  assert.equal(nextUrgent(entries, undefined).sessionID, "p")
  assert.equal(nextUrgent([tab("a"), tab("b")], "a"), undefined)
  assert.equal(nextUrgent([tab("a"), tab("p", 4, 1)], "p"), undefined)
})

test("the banner names the top-ranked tab other than the one in view", () => {
  const entries = [tab("a"), tab("q", 3, 9), tab("p", 4, 20)]
  assert.equal(topOther(entries, "a").sessionID, "p")
  assert.equal(topOther(entries, "p").sessionID, "q")
  assert.equal(topOther([tab("a"), tab("b")], "a"), undefined)
})

test("sink state: the tab in view wins, otherwise the strongest other tab, otherwise clear", () => {
  const permission = [tab("a", 4, 1), tab("b", 3, 2)]
  assert.deepEqual(sinkState(permission, "a"), { key: "own:opencode_permission", args: ["tint", "own", "opencode_permission"] })
  assert.deepEqual(sinkState(permission, "b"), { key: "own:opencode_question", args: ["tint", "own", "opencode_question"] })
  const elsewhere = [tab("a"), tab("b", 3, 2), tab("c", 2, 3)]
  assert.deepEqual(sinkState(elsewhere, "a"), { key: "elsewhere:opencode_question:b=question", args: ["tint", "elsewhere", "opencode_question"] })
  assert.deepEqual(sinkState([tab("a", 2, 1)], "a"), { key: "own:opencode", args: ["tint", "own", "opencode"] })
  assert.deepEqual(sinkState([tab("a", 4, 1, "error")], "a").args, ["tint", "own", "opencode_permission"])
  assert.deepEqual(sinkState([tab("a"), tab("b")], "a"), { key: "clear", args: ["tint", "clear"] })
  assert.deepEqual(sinkState([], undefined), { key: "clear", args: ["tint", "clear"] })
  assert.deepEqual(sinkState([tab("p", 4, 1)], undefined), { key: "elsewhere:opencode_permission:p=permission", args: ["tint", "elsewhere", "opencode_permission"] })
})

test("sink state: a finished tab elsewhere never tints the pane, a blocked one still does", () => {
  const clear = { key: "clear", args: ["tint", "clear"] }
  assert.deepEqual(sinkState([tab("a"), tab("c", 2, 3)], "a"), clear)
  assert.deepEqual(sinkState([tab("c", 2, 3)], undefined), clear)
  assert.deepEqual(sinkState([tab("a"), tab("c", 2, 3), tab("d", 2, 4)], "a"), clear)
  assert.deepEqual(
    sinkState([tab("a"), tab("c", 2, 3), tab("q", 3, 9)], "a"),
    { key: "elsewhere:opencode_question:q=question", args: ["tint", "elsewhere", "opencode_question"] },
  )
  // The tab in view keeps its own completion tint; a keypress clears that one.
  assert.deepEqual(sinkState([tab("a", 2, 1), tab("c", 2, 3)], "a"), { key: "own:opencode", args: ["tint", "own", "opencode"] })
})

test("sink state: an elsewhere key changes when another tab starts waiting, so a cleared pane tints again", () => {
  const one = sinkState([tab("a"), tab("p", 4, 1)], "a")
  const two = sinkState([tab("a"), tab("p", 4, 1), tab("q", 4, 5)], "a")
  assert.notEqual(two.key, one.key)
  assert.deepEqual(two.args, one.args, "same group, so only the key tells them apart")
  assert.equal(sinkState([tab("a"), tab("p", 4, 1), tab("q", 3, 5)], "a").args[2], "opencode_permission")
  assert.notEqual(
    sinkState([tab("a"), tab("p", 4, 1), tab("q", 3, 5)], "a").key,
    sinkState([tab("a"), tab("p", 4, 1)], "a").key,
  )
})

test("sink state: an elsewhere key ignores tab order, wait times, finished tabs and the tab in view", () => {
  const base = sinkState([tab("a"), tab("p", 4, 1), tab("q", 3, 5)], "a").key
  assert.equal(sinkState([tab("q", 3, 99), tab("a"), tab("p", 4, 7)], "a").key, base)
  assert.equal(sinkState([tab("a"), tab("p", 4, 1), tab("q", 3, 5), tab("c", 2, 3)], "a").key, base)
  assert.equal(sinkState([tab("z"), tab("p", 4, 1), tab("q", 3, 5)], "z").key, base)
})

test("one live TUI per shared tab list moves tabs: the lowest id, the same in every TUI", () => {
  const store = {
    tuis: {
      b: { tab: "x", at: 990, list: "L" },
      a: { tab: "y", at: 995, list: "L" },
      0: { tab: "z", at: 100, list: "L" },
      elsewhere: { tab: "w", at: 999, list: "M" },
      legacy: { tab: "v", at: 999 },
      junk: "not an entry",
    },
  }
  const mover = (self, extra = {}) => moverOf(store, { now: 1000, ttlMs: 100, self, list: "L", ...extra })
  assert.equal(mover("b"), "a")
  assert.equal(mover("a"), "a")
  assert.equal(mover("c"), "a")
  // A stale entry has handed over, even with the lowest id; another list's TUI moves its own list.
  assert.equal(mover("z", { ttlMs: 1 }), "z")
  assert.equal(moverOf(store, { now: 1000, ttlMs: 100, self: "z", list: "M" }), "elsewhere")
  assert.equal(moverOf(undefined, { now: 1, ttlMs: 5, self: "me", list: "L" }), "me")
  assert.equal(moverOf({ tuis: undefined }, { now: 1, ttlMs: 5, self: "me", list: "L" }), "me")
})

// ---- ownership ----------------------------------------------------------------------------

const own = (store, root, extra = {}) => ownerOf(store, root, { now: 1000, ttlMs: 100, self: "me", ...extra })

test("the TUI viewing a session owns it, before any record says otherwise", () => {
  const store = { tuis: { other: { tab: "s", at: 999, owner: "other" } }, owners: { s: { tui: "other", at: 999 } } }
  assert.equal(own(store, "s", { selfTab: "s" }), "me")
  assert.equal(own(store, "s"), "other")
})

test("with nobody viewing it, the live TUI that viewed it last owns it", () => {
  const store = {
    tuis: { other: { tab: "t", at: 990, owner: "other" } },
    owners: { s: { tui: "other", at: 900 }, mine: { tui: "me", at: 800 } },
  }
  assert.equal(own(store, "s"), "other")
  assert.equal(own(store, "mine"), "me", "this TUI is alive by definition")
})

test("a last viewer that is gone owns nothing, so nobody alerts", () => {
  const stale = { tuis: { other: { tab: "t", at: 100, owner: "other" } }, owners: { s: { tui: "other", at: 100 } } }
  assert.equal(own(stale, "s"), undefined)
  const removed = { tuis: {}, owners: { s: { tui: "other", at: 900 } } }
  assert.equal(own(removed, "s"), undefined)
  assert.equal(own({ tuis: {} }, "never-viewed"), undefined)
})

test("a stale viewer does not own the session; the record decides", () => {
  const store = {
    tuis: { old: { tab: "s", at: 100, owner: "old" }, other: { tab: "t", at: 990, owner: "other" } },
    owners: { s: { tui: "other", at: 950 } },
  }
  assert.equal(own(store, "s"), "other")
})

test("ownership names the process, so a reloaded controller keeps it", () => {
  const store = {
    tuis: { "ctl-2": { tab: "t", at: 990, owner: "host:42" } },
    owners: { s: { tui: "host:42", at: 900 } },
  }
  assert.equal(own(store, "s"), "host:42")
  assert.equal(own(store, "s", { self: "host:42" }), "host:42")
  assert.equal(own({ tuis: { "ctl-2": { tab: "s", at: 990, owner: "host:42" } } }, "s"), "host:42")
})

test("among several other viewers the latest heartbeat wins, ties by owner id, the same in every TUI", () => {
  const store = {
    tuis: {
      x: { tab: "s", at: 980, owner: "x" },
      y: { tab: "s", at: 990, owner: "y" },
      z: { tab: "s", at: 990, owner: "w" },
    },
  }
  assert.equal(own(store, "s"), "w")
  assert.equal(own(store, "s", { self: "x" }), "w")
})

test("entries without an owner field name themselves, and junk is ignored", () => {
  const store = { tuis: { legacy: { tab: "s", at: 990 }, junk: "nope" }, owners: { t: "nope" } }
  assert.equal(own(store, "s"), "legacy")
  assert.equal(own(store, "t"), undefined)
  assert.equal(own(undefined, "s"), undefined)
  assert.equal(own(store, undefined, { selfTab: undefined }), undefined)
})
