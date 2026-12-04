import { Agent, Plugin } from "@opencode/plugin"

export default Plugin.define({
  id: "dotfiles.session-workflow",
  async setup(context) {
    await context.agent.transform((editor) => {
      editor.update("auto", (agent) => { agent.name = Agent.Name.make("Auto") })
      editor.update("yolo", (agent) => { agent.name = Agent.Name.make("YOLO") })
    })
    await context.permission.hook("evaluate", async (event) => {
      if (event.effect !== "ask") return
      const agent = event.agent ?? (await context.session.get({ sessionID: event.sessionID })).agent
      if (agent === "yolo") event.effect = "allow"
    })
    await context.session.hook("context", ({ agent, system }) => {
      if (agent === "yolo") system.push({
        type: "text",
        text: "The active primary agent for this turn is YOLO. Run tools within the user's authorized scope without asking them to approve the call again. Ask when a decision or new authorization is needed. Honor denials and host policies.",
      })
    })
  },
})
