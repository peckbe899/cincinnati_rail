// Making a scenario: the prompt, the name's rule and the write, shared by the Layer list in the top bar and by the
// options table. A scenario is a copy of the design to try things in; its parent stays as it is.

import type { Host } from "./plugin.ts";

const SLUG_RE = /^[a-z][a-z0-9_-]{0,63}$/;

const subs = new Set<() => void>();
/** Called when this tab has made a scenario, so every list of them can be read again. */
export function onLayers(fn: () => void): () => void {
  subs.add(fn);
  return () => subs.delete(fn);
}

/** Ask for a name and make a scenario of parent (of main for a read-only layer). Null when none was made; the reason
 * is said in a toast. */
export async function newScenario(host: Host, parent: string): Promise<string | null> {
  const slug = window.prompt("Name of the new scenario (lowercase letters, digits, - and _):", "try");
  if (!slug) return null;
  if (!SLUG_RE.test(slug)) {
    host.toast({ text: `${slug} is not a layer name.`, level: "warn" });
    return null;
  }
  try {
    await host.api.createLayer(slug, "scenario", parent.includes(":") ? "main" : parent);
  } catch (e) {
    host.problem(e);
    return null;
  }
  for (const fn of [...subs]) fn();
  return slug;
}
