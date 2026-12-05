// ~/.config/opencode/v2-plugins/attention-tabs/alerts.mjs
// Event-driven alerts: a finished turn, a blocked permission, a waiting question.
// These used to fire from a server plugin, which on a shared server holds one
// pane for every TUI. Here each TUI decides, and only the session's owner fires.
//
// Every event name was observed on a live V2 session. Do not add names from the
// SDK type union without observing them: it lists events this build never emits.
//
//   session.execution.succeeded  turn finished. Child sessions are not a
//                                completion of the root session.
//   permission.asked             a tool needs manual approval.
//   form.created                 the question tool, and auth forms, which block too.

export const ALERT_EVENTS = Object.freeze(["session.execution.succeeded", "permission.asked", "form.created"])

/** The notifier group for an event, or undefined when it should stay quiet. */
export async function alertGroup(event, { getSession }) {
  if (event?.type === "form.created") return "opencode_question"
  const sessionID = event?.data?.sessionID
  if (!sessionID) return undefined
  if (event.type === "session.execution.succeeded") {
    const session = await getSession({ sessionID })
    return session?.parentID ? undefined : "opencode"
  }
  if (event.type !== "permission.asked") return undefined
  const session = await getSession({ sessionID })
  // Auto's terminal handler in session-workflow owns alerts after an approval fails.
  if (session?.agent === "auto" && event.data.action !== "question") return undefined
  return "opencode_permission"
}

/**
 * handle(event) checks the event, then calls fire(group, sessionID) when this TUI
 * owns the session. The check is asynchronous, so an older result must never
 * replace a newer alert, an answered permission stays quiet, and new activity
 * in a session cancels its pending completion.
 */
export function createAlerts({ getSession, owns, fire, onError = () => {} }) {
  let sequence = 0
  let notified = 0
  let disposed = false
  const permissions = new Map()
  const completions = new Map()

  function handle(event) {
    if (disposed || !event) return
    if (event.type === "permission.replied") {
      permissions.delete(`${event.data?.sessionID}:${event.data?.requestID}`)
      return
    }
    if (!ALERT_EVENTS.includes(event.type)) return
    const current = ++sequence
    const sessionID = event.data?.sessionID ?? event.data?.form?.sessionID
    const completion = event.type === "session.execution.succeeded" ? { obsolete: false } : undefined
    const previous = completions.get(sessionID)
    if (previous) previous.obsolete = true
    if (completion) completions.set(sessionID, completion)
    const key = event.type === "permission.asked" ? `${event.data.sessionID}:${event.data.id}` : undefined
    if (key) permissions.set(key, current)

    const notify = (group) => {
      if (!group || disposed || current < notified) return
      if (key && permissions.get(key) !== current) return
      if (completion?.obsolete) return
      if (!owns(sessionID)) return
      notified = current
      fire(group, sessionID)
    }
    Promise.resolve()
      .then(() => alertGroup(event, { getSession }))
      .then(notify)
      .catch((error) => {
        if (!disposed) onError(error)
        // A lookup failure must not hide a blocked tool.
        if (event.type === "permission.asked") notify("opencode_permission")
      })
      .finally(() => {
        if (key && permissions.get(key) === current) permissions.delete(key)
        if (completion && completions.get(sessionID) === completion) completions.delete(sessionID)
      })
  }

  return {
    handle,
    dispose() {
      disposed = true
      permissions.clear()
      completions.clear()
    },
  }
}
