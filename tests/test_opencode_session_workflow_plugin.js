const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")

function loadPlugin(ts, sourcePath, workflow, notifications = []) {
  const compiled = ts.transpileModule(fs.readFileSync(sourcePath, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
    fileName: sourcePath,
    reportDiagnostics: true,
  })
  assert.equal(compiled.diagnostics?.length ?? 0, 0)

  const module = { exports: {} }
  const requirePlugin = (id) => {
    if (id === "@opencode/plugin/tui") return { Plugin: { define: (definition) => definition } }
    if (id === "@opentui/solid/jsx-runtime") return { jsx: () => null, jsxs: () => null }
    if (id === "./workflow.mjs") return workflow
    if (id === "../../plugin/notify-shim.mjs") return { fire: (group) => notifications.push(group) }
    throw new Error(`unexpected import: ${id}`)
  }
  vm.runInNewContext(compiled.outputText, {
    module, exports: module.exports, require: requirePlugin,
  }, { filename: sourcePath })
  return module.exports.default
}

async function verifyWorkflowAgents(ts, sourcePath) {
  const compiled = ts.transpileModule(fs.readFileSync(sourcePath, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  })
  const module = { exports: {} }
  vm.runInNewContext(compiled.outputText, {
    module,
    exports: module.exports,
    require: (id) => {
      if (id === "@opencode/plugin") return {
        Plugin: { define: (definition) => definition },
        Agent: { Name: { make: (name) => name } },
      }
      throw new Error(`unexpected import: ${id}`)
    },
  })
  const agents = { auto: {}, yolo: {} }
  const sessions = {
    amber: { agent: "yolo" },
    control: { agent: "build" },
    scout: { agent: "general", parentID: "amber" },
    deep: { agent: "explore", parentID: "scout" },
    guarded: { agent: "general", parentID: "control" },
    orphan: { agent: "general", parentID: "missing" },
    loop: { agent: "general", parentID: "loop" },
    broken: { agent: "general", parentID: "boom" },
  }
  const inherits = new Set(["amber", "scout", "deep"])
  let onContext
  let evaluate
  await module.exports.default.setup({
    agent: { transform: (callback) => callback({ update: (id, change) => change(agents[id]) }) },
    session: {
      hook: (name, callback) => { assert.equal(name, "context"); onContext = callback },
      get: ({ sessionID }) => {
        if (sessionID === "boom") throw new Error("lookup failed")
        return sessions[sessionID]
      },
    },
    permission: { hook: (name, callback) => { assert.equal(name, "evaluate"); evaluate = callback } },
  })
  assert.equal(agents.auto.name, "Auto")
  assert.equal(agents.yolo.name, "YOLO")
  for (const agent of ["build", "plan", "auto", "yolo", "general"]) {
    for (const effect of ["ask", "deny", "allow"]) {
      const check = { agent, sessionID: "amber", action: "shell", resources: ["getconf LONG_BIT"], effect }
      await evaluate(check)
      assert.equal(check.effect, agent === "yolo" && effect === "ask" ? "allow" : effect)
    }
  }
  for (const sessionID of Object.keys(sessions)) {
    const check = { sessionID, action: "edit", resources: ["example.txt"], effect: "ask" }
    await evaluate(check)
    assert.equal(check.effect, inherits.has(sessionID) ? "allow" : "ask")
  }
  for (const effect of ["deny", "allow"]) {
    const check = { agent: "general", sessionID: "scout", action: "shell", resources: ["ls"], effect }
    await evaluate(check)
    assert.equal(check.effect, effect)
  }
  const child = { agent: "devsecops-cloud-engineer", sessionID: "scout", action: "edit", resources: ["a.txt"], effect: "ask" }
  await evaluate(child)
  assert.equal(child.effect, "allow")
  for (const agent of ["build", "plan", "auto", "yolo", "build"]) {
    const system = [{ type: "text", text: "Provider instructions" }]
    onContext({ agent, system })
    assert.equal(system[0].text, "Provider instructions")
    assert.equal(system.length, agent === "yolo" ? 2 : 1)
    if (agent === "yolo") assert.match(system[1].text, /active primary agent.*YOLO/)
  }
}

async function verifySessionWorkflowPlugin(ts, sourcePath, workflow) {
  const notifications = []
  const plugin = loadPlugin(ts, sourcePath, workflow, notifications)
  assert.equal(plugin.id, "dotfiles.session-workflow.tui")

  const sessions = new Map([
    ["recent", { id: "recent", agent: "build" }],
    ["unread", { id: "unread", agent: "build" }],
    ["child", { id: "child", agent: "general" }],
  ])
  const roots = new Map([["child", "recent"]])
  let route = { type: "session", sessionID: "recent" }
  let commands
  const handlers = {}
  const replies = []
  const lookups = []
  const context = {
    data: {
      on: (type, handler) => { handlers[type] = handler; return () => {} },
      session: { invalidate: () => {}, root: (id) => roots.get(id) ?? id },
    },
    client: {
      session: {
        get: async ({ sessionID }) => { lookups.push(sessionID); return sessions.get(sessionID) },
        switchAgent: async ({ sessionID, agent }) => { sessions.get(sessionID).agent = agent },
      },
      permission: {
        reply: async (reply) => { replies.push(reply) },
        list: async () => [{ id: "request" }],
      },
    },
    keymap: { layer: (factory) => { commands = factory().commands } },
    ui: {
      toast: { show: () => {} },
      router: { current: () => route },
      slot: (claim) => { if (claim.append === "app") claim.render({}); return () => {} },
    },
  }
  const dispose = plugin.setup(context)
  const run = (id) => commands.find((command) => command.id === id).run()

  route = { type: "home" }
  assert.equal(run("dotfiles.mode.cycle"), false)
  assert.equal(lookups.length, 0)
  route = { type: "plugin", name: "test" }
  assert.equal(run("dotfiles.mode.cycle"), false)
  assert.equal(lookups.length, 0)
  route = { type: "session", sessionID: "recent" }

  await run("dotfiles.mode.cycle")
  assert.equal(sessions.get("recent").agent, "plan")
  await run("dotfiles.mode.cycle")
  assert.equal(sessions.get("recent").agent, "auto")
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "request", action: "edit" } })
  for (let n = 0; n < 20 && !replies.length; n++) await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(replies.map((reply) => ({ ...reply })), [{ sessionID: "recent", requestID: "request", decision: "once" }])
  handlers["permission.asked"]({ data: { sessionID: "child", id: "sub", action: "edit" } })
  for (let n = 0; n < 20 && replies.length < 2; n++) await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(replies.at(-1) && { ...replies.at(-1) }, { sessionID: "child", requestID: "sub", decision: "once" })
  handlers["permission.asked"]({ data: { sessionID: "child", id: "subform", action: "question" } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(replies.length, 2, "a subagent question form is never auto answered")
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "form", action: "question" } })
  handlers["permission.asked"]({ data: { sessionID: "unread", id: "other", action: "edit" } })
  sessions.get("recent").agent = "plan"
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "plan", action: "edit" } })
  handlers["permission.asked"]({ data: { sessionID: "child", id: "subplan", action: "edit" } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(replies.length, 2, "a subagent under a non-Auto root is not auto approved")
  sessions.get("recent").agent = "auto"
  await run("dotfiles.mode.cycle")
  assert.equal(sessions.get("recent").agent, "yolo")
  assert.equal(sessions.get("unread").agent, "build")
  await run("dotfiles.mode.cycle")
  assert.equal(sessions.get("recent").agent, "build")
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "manual", action: "edit" } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(replies.length, 2)

  sessions.get("recent").agent = "auto"
  let finishApproval
  let replyStarted = false
  context.client.permission.reply = () => {
    replyStarted = true
    return new Promise((resolve) => { finishApproval = resolve })
  }
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "request", action: "edit" } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(replyStarted, true)
  assert.deepEqual(notifications, [], "an unresolved Auto approval must not notify")
  // Complete well after the old grace period to reproduce the original race.
  await new Promise((resolve) => setTimeout(resolve, 400))
  assert.deepEqual(notifications, [], "slow successful approval must remain silent")
  finishApproval()
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(notifications, [])

  context.client.permission.reply = async () => { throw Error("approval failed") }
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "request", action: "edit" } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(notifications, ["opencode_permission"], "failed approval needs manual attention")

  context.client.permission.list = async () => []
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "request", action: "edit" } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(notifications.length, 1, "another client's approval must suppress a stale failure alert")

  context.client.permission.list = async () => [{ id: "request" }]
  sessions.get("unread").agent = "auto"
  handlers["permission.asked"]({ data: { sessionID: "unread", id: "request", action: "edit" } })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(notifications.length, 1, "another session must not flag this pane")

  const delayedFailure = async () => {
    let resolve
    context.client.permission.list = () => new Promise((done) => { resolve = done })
    handlers["permission.asked"]({ data: { sessionID: "recent", id: "request", action: "edit" } })
    await new Promise((done) => setImmediate(done))
    return resolve
  }
  let resolveFailure = await delayedFailure()
  handlers["permission.replied"]({ data: { sessionID: "recent", requestID: "request" } })
  resolveFailure([{ id: "request" }])
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(notifications.length, 1, "a matching reply cancels an in-flight stale list response")

  resolveFailure = await delayedFailure()
  handlers["form.created"]({ data: { form: { sessionID: "recent" } } })
  resolveFailure([{ id: "request" }])
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(notifications.length, 1, "a newer question must not be overwritten by an older failure check")

  resolveFailure = await delayedFailure()
  handlers["permission.replied"]({ data: { sessionID: "unread", requestID: "request" } })
  handlers["form.created"]({ data: { form: { sessionID: "unread" } } })
  resolveFailure([{ id: "request" }])
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(notifications.length, 2, "unrelated replies and forms must not suppress a pending failure")

  let finishPendingCheck
  context.client.permission.list = () => new Promise((resolve) => { finishPendingCheck = resolve })
  handlers["permission.asked"]({ data: { sessionID: "recent", id: "request", action: "edit" } })
  await new Promise((resolve) => setImmediate(resolve))
  dispose()
  finishPendingCheck([{ id: "request" }])
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(notifications.length, 2, "plugin disposal cancels delayed failure alerts")
}

module.exports = { verifyWorkflowAgents, verifySessionWorkflowPlugin }
