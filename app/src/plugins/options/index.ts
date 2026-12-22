// The options table: one Metro line in several scenarios, a row each, with the difference from a base (I2.1b;
// claude/hub_maps/i21b_plan.md). The pane's code is loaded when it is opened (pane.ts).

import type { Plugin } from "../../core/plugin.ts";

const plugin: Plugin = {
  id: "options",
  panes: [
    {
      id: "options",
      title: "Options",
      place: { beside: "line-sheet", direction: "below", share: 0.36 },
      urlParam: "opt",
      async mount(el, ctx) {
        const { mountOptions } = await import("./pane.ts");
        return mountOptions(el, ctx);
      },
    },
  ],
  urlParams: [{ name: "opt", kept: true }],
  commands: [
    {
      id: "options.open",
      title: "Options table: compare scenarios of a line",
      async run(host, arg) {
        const { openOptions } = await import("./state.ts");
        await openOptions(host, typeof arg === "string" ? arg : null);
      },
    },
  ],
};

export default plugin;
