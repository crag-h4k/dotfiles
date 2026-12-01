import { Agent, Plugin } from "@opencode/plugin"

export default Plugin.define({
  id: "dotfiles.session-workflow",
  async setup(context) {
    await context.agent.transform((editor) => {
      editor.update("auto", (agent) => { agent.name = Agent.Name.make("Auto") })
      editor.update("yolo", (agent) => { agent.name = Agent.Name.make("YOLO") })
    })
    await context.session.hook("context", ({ agent, system }) => {
      if (agent === "yolo") system.push({ type: "text", text: "The active primary agent for this turn is YOLO." })
    })
  },
})
