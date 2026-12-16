import { Agent, Plugin } from "@opencode/plugin"

type SessionLike = { agent?: string; parentID?: string } | undefined

export default Plugin.define({
  id: "dotfiles.session-workflow",
  async setup(context) {
    await context.agent.transform((editor) => {
      editor.update("auto", (agent) => { agent.name = Agent.Name.make("Auto") })
      editor.update("yolo", (agent) => { agent.name = Agent.Name.make("YOLO") })
    })
    const lookup = async (sessionID: string): Promise<SessionLike> => {
      try {
        return await context.session.get({ sessionID })
      } catch {
        return undefined
      }
    }
    // A subagent session carries its own agent, so it never reads as YOLO. It
    // inherits the policy when an ancestor session is YOLO. A failed lookup
    // means no inheritance.
    const underYolo = async (session: SessionLike) => {
      let current = session
      for (let depth = 0; current?.parentID && depth < 16; depth++) {
        current = await lookup(current.parentID)
        if (current?.agent === "yolo") return true
      }
      return false
    }
    await context.permission.hook("evaluate", async (event) => {
      if (event.effect !== "ask") return
      const session = await lookup(event.sessionID)
      const agent = event.agent ?? session?.agent
      if (agent === "yolo" || (await underYolo(session))) event.effect = "allow"
    })
    await context.session.hook("context", ({ agent, system }) => {
      if (agent === "yolo") system.push({
        type: "text",
        text: "The active primary agent for this turn is YOLO. Run tools within the user's authorized scope without asking them to approve the call again. Ask when a decision or new authorization is needed. Honor denials and host policies.",
      })
    })
  },
})
