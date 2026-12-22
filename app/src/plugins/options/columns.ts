// Which figures the options table shows, and in what order: the usual columns until Ben picks his own, kept in this
// browser for every line.

import { FIGURES, type Figure, figure } from "../../core/figures.ts";

const KEY = "cr.options.columns";

export interface Columns {
  /** Every figure's id, in order. */
  order: string[];
  shown: ReadonlySet<string>;
}

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const safe = (): Store | null => {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
};

export const usualColumns = (): Columns => ({
  order: FIGURES.map((f) => f.id),
  shown: new Set(FIGURES.filter((f) => !f.hidden).map((f) => f.id)),
});

/** The columns kept, with a figure added to the hub since put where it usually is and one that is gone left out. */
export function readColumns(store: Store | null = safe()): Columns {
  const usual = usualColumns();
  try {
    const kept = JSON.parse(store?.getItem(KEY) ?? "null") as { order: string[]; shown: string[] } | null;
    if (!kept) return usual;
    const order = [...new Set(kept.order)].filter((id) => figure(id));
    const shown = new Set(kept.shown.filter((id) => figure(id)));
    for (const [i, id] of usual.order.entries()) {
      if (order.includes(id)) continue;
      const before = order.indexOf(usual.order[i - 1] ?? "");
      order.splice(before + 1, 0, id);
      if (usual.shown.has(id)) shown.add(id);
    }
    return { order, shown };
  } catch {
    return usual;
  }
}

/** Keep a choice; null goes back to the usual columns. */
export function keepColumns(c: Columns | null, store: Store | null = safe()): void {
  try {
    if (c) store?.setItem(KEY, JSON.stringify({ order: c.order, shown: [...c.shown] }));
    else store?.removeItem(KEY);
  } catch {
    /* the choice lasts for this pane */
  }
}

export function toggled(c: Columns, id: string): Columns {
  const shown = new Set(c.shown);
  if (!shown.delete(id)) shown.add(id);
  return { ...c, shown };
}

/** A column one place earlier (-1) or later (1). */
export function moved(c: Columns, id: string, by: -1 | 1): Columns {
  const i = c.order.indexOf(id);
  const j = i + by;
  if (i < 0 || j < 0 || j >= c.order.length) return c;
  const order = [...c.order];
  [order[i], order[j]] = [order[j] as string, id];
  return { ...c, order };
}

export const shownFigures = (c: Columns): Figure[] =>
  c.order.flatMap((id) => (c.shown.has(id) ? [figure(id) as Figure] : []));
