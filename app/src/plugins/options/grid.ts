// Draws a GridModel (model.ts) as an HTML table and keeps it: a new model changes only the cells that differ, so the
// scroll, the focus and the text Ben is reading stay where they are. The header and the base row are the table's
// head, which stays in place while the rest scrolls; the name column stays too (shell.css, .opt).

import type { GridCell, GridModel, GridRow } from "./model.ts";

export interface GridHandlers {
  /** Show a scenario on the line sheet, at a chainage if one was clicked. */
  open(layer: string, c: number | null): void;
  remove(layer: string): void;
  retry(layer: string): void;
}

export const el = <K extends keyof HTMLElementTagNameMap>(
  tag: K,
  o: { cls?: string; text?: string; title?: string; testid?: string } = {},
  ...kids: (Node | string)[]
): HTMLElementTagNameMap[K] => {
  const e = document.createElement(tag);
  if (o.cls) e.className = o.cls;
  if (o.text !== undefined) e.textContent = o.text;
  if (o.title) e.title = o.title;
  if (o.testid) e.dataset.testid = o.testid;
  e.append(...kids);
  return e;
};
export const button = (text: string, title: string, run: () => void, testid?: string): HTMLButtonElement => {
  const b = el("button", { text, title, ...(testid ? { testid } : {}) });
  b.type = "button";
  b.onclick = run;
  return b;
};

interface KeptCell {
  td: HTMLTableCellElement;
  sig: string;
  /** Which parts it has; while they are the same a new value changes only their words. */
  shape: string;
  main: Text;
  tail: Text;
  place: HTMLButtonElement | null;
  second: Text | null;
}
interface KeptRow {
  tr: HTMLTableRowElement;
  th: HTMLTableCellElement;
  name: string;
  cells: Map<string, KeptCell>;
}

/** Put these children in this order, moving only those out of place (a moved node loses the focus). */
function order(parent: HTMLElement, kids: readonly HTMLElement[]): void {
  const keep = new Set<Element>(kids);
  for (const c of [...parent.children]) if (!keep.has(c)) c.remove();
  let at = parent.firstElementChild;
  for (const k of kids) {
    if (k === at) at = at.nextElementSibling;
    else parent.insertBefore(k, at);
  }
}

export class Grid {
  /** The scrolling box. */
  readonly root = el("div", { cls: "opt-scroll" });
  private readonly table = el("table", { cls: "grid opt-table", testid: "options-table" });
  private readonly head = el("thead");
  private readonly body = el("tbody");
  private readonly header = el("tr", { cls: "opt-head" });
  private readonly tip = el("div", { cls: "opt-tip" });
  private rows = new Map<string, KeptRow>();
  private headSig = "";
  /** The one header that Tab comes to. */
  private stop = "";
  private model: GridModel | null = null;

  private readonly h: GridHandlers;

  constructor(h: GridHandlers) {
    this.h = h;
    this.tip.id = `opt-tip-${Math.random().toString(36).slice(2, 8)}`;
    this.tip.setAttribute("role", "tooltip");
    this.tip.hidden = true;
    this.head.append(this.header);
    this.table.append(this.head, this.body);
    this.root.append(this.table);
    this.table.addEventListener("click", (e) => this.click(e));
    this.table.addEventListener("keydown", (e) => this.key(e));
    for (const [on, off] of [
      ["mouseover", "mouseout"],
      ["focusin", "focusout"],
    ] as const) {
      this.header.addEventListener(on, (e) => this.explain(e.target as Element));
      this.header.addEventListener(off, () => this.explain(null));
    }
    this.root.addEventListener("scroll", () => this.explain(null), { passive: true });
  }

  /** The header's explanation, to be placed over the table by the pane. */
  get tooltip(): HTMLElement {
    return this.tip;
  }

  render(m: GridModel): void {
    const by = this.model?.by;
    this.model = m;
    if (by !== m.by) {
      this.table.dataset.by = m.by;
      this.rows.clear();
      this.headSig = "";
    }
    this.renderHead(m);
    const seen = new Set<string>();
    const head: HTMLElement[] = [this.header];
    const body: HTMLElement[] = [];
    for (const r of m.rows) {
      seen.add(r.id);
      (r.pinned ? head : body).push(this.renderRow(r, m));
    }
    for (const id of [...this.rows.keys()]) if (!seen.has(id)) this.rows.delete(id);
    order(this.head, head);
    order(this.body, body);
  }

  private renderHead(m: GridModel): void {
    const sig = JSON.stringify([m.corner, m.cols]);
    if (sig === this.headSig) return;
    this.headSig = sig;
    this.explain(null);
    const at = (document.activeElement?.closest("th[data-col]") as HTMLElement | null)?.dataset.col;
    const corner = el("th", { cls: "name", text: m.corner });
    corner.scope = "col";
    this.header.replaceChildren(
      corner,
      ...m.cols.map((c) => {
        const th = el("th", { cls: c.pinned ? "opt-pin" : "" }, el("span", { cls: "opt-label", text: c.label }));
        if (c.sub) th.append(el("small", { cls: "opt-sub", text: c.sub }));
        if (c.hint) th.append(el("small", { cls: "opt-sub opt-hint", text: c.hint }));
        th.scope = "col";
        th.dataset.col = c.id;
        th.tabIndex = -1;
        th.setAttribute("aria-describedby", this.tip.id);
        return th;
      }),
    );
    this.setStop(m.cols.some((c) => c.id === this.stop) ? this.stop : (m.cols[0]?.id ?? ""));
    if (at) (this.header.querySelector(`th[data-col="${CSS.escape(at)}"]`) as HTMLElement | null)?.focus();
  }

  private headers(): HTMLElement[] {
    return [...this.header.querySelectorAll<HTMLElement>("th[data-col]")];
  }
  private setStop(col: string): void {
    this.stop = col;
    for (const h of this.headers()) h.tabIndex = h.dataset.col === col ? 0 : -1;
  }

  private renderRow(r: GridRow, m: GridModel): HTMLElement {
    let k = this.rows.get(r.id);
    if (!k) {
      const tr = el("tr");
      tr.dataset.row = r.id;
      const th = el("th", { cls: "name" });
      th.scope = "row";
      tr.append(th);
      k = { tr, th, name: "", cells: new Map() };
      this.rows.set(r.id, k);
    }
    k.tr.className = [r.pinned ? "opt-base" : "", r.current ? "opt-current" : "", r.opens ? "opt-opens" : ""]
      .filter(Boolean)
      .join(" ");
    if (r.current) k.tr.setAttribute("aria-current", "true");
    else k.tr.removeAttribute("aria-current");
    const name = JSON.stringify([r.name, r.notes, r.title, r.opens, r.removable, m.base]);
    if (name !== k.name) {
      k.name = name;
      this.fillName(k.th, r);
    }
    const pinned = new Set(m.cols.filter((c) => c.pinned).map((c) => c.id));
    const cells: HTMLElement[] = [k.th];
    const seen = new Set<string>();
    for (const c of r.cells) {
      seen.add(c.col);
      let q = k.cells.get(c.col);
      if (!q) {
        q = { td: el("td"), sig: "", shape: "", main: new Text(), tail: new Text(), place: null, second: null };
        q.td.dataset.col = c.col;
        k.cells.set(c.col, q);
      }
      const sig = JSON.stringify(c);
      if (sig !== q.sig) {
        q.sig = sig;
        fillCell(q, c, pinned.has(c.col));
      }
      cells.push(q.td);
    }
    for (const id of [...k.cells.keys()]) if (!seen.has(id)) k.cells.delete(id);
    order(k.tr, cells);
    return k.tr;
  }

  private fillName(th: HTMLElement, r: GridRow): void {
    const had = (document.activeElement as HTMLElement | null)?.dataset?.act;
    const focused = th.contains(document.activeElement);
    const name = r.opens ? el("button", { cls: "opt-open", title: r.title }) : el("span", { title: r.title });
    if (name instanceof HTMLButtonElement) name.type = "button";
    name.dataset.act = "open";
    name.append(el("span", { cls: "opt-name", text: r.name }));
    const top = el("div", { cls: "opt-name-row" }, name);
    if (r.removable) {
      const x = el("button", {
        cls: "opt-remove",
        text: "×",
        title: `Take ${r.name} out of this table; it is not deleted`,
      });
      x.type = "button";
      x.dataset.act = "remove";
      x.setAttribute("aria-label", `Take ${r.name} out of this table`);
      top.append(x);
    }
    th.replaceChildren(top);
    const notes = r.notes.join(" · ");
    th.append(el("div", { cls: "opt-sub opt-notes", text: notes, title: notes }));
    if (focused && had) (th.querySelector(`[data-act="${had}"]`) as HTMLElement | null)?.focus();
  }

  private click(e: Event): void {
    const t = e.target as HTMLElement;
    const row = t.closest<HTMLElement>("tr[data-row]");
    const m = this.model;
    if (!row || !m) return;
    const id = row.dataset.row as string;
    const act = t.closest<HTMLElement>("[data-act]")?.dataset.act;
    if (act === "remove" || act === "retry") {
      this.h[act](id);
      return;
    }
    // a drag to copy some text is not a click
    if (!t.closest("button") && String(globalThis.getSelection?.() ?? "")) return;
    const col = t.closest<HTMLElement>("td[data-col]")?.dataset.col;
    const cell = m.rows.find((r) => r.id === id)?.cells.find((c) => c.col === col);
    const at = act === "place" ? (cell?.at ?? null) : null;
    if (m.by === "scenario") this.h.open(id, at);
    else if (col && at !== null) this.h.open(col, at);
  }

  /** Up and Down go from one scenario's name to the next; Enter on it is the button's own click. On the headers,
   * Left, Right, Home and End go along them and Down goes to the first scenario. */
  private key(e: KeyboardEvent): void {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const heads = this.headers();
    const h = heads.indexOf((e.target as HTMLElement).closest("th[data-col]") as HTMLElement);
    if (h >= 0) {
      const last = heads.length - 1;
      const to = { ArrowLeft: Math.max(0, h - 1), ArrowRight: Math.min(last, h + 1), Home: 0, End: last }[e.key];
      const next = to === undefined ? null : heads[to];
      if (next) this.setStop(next.dataset.col ?? "");
      const go = next ?? (e.key === "ArrowDown" ? this.table.querySelector<HTMLElement>("tr[data-row] button") : null);
      if (!go) return;
      e.preventDefault();
      go.focus();
      return;
    }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const all = [...this.table.querySelectorAll<HTMLElement>("button.opt-open")];
    const row = (e.target as HTMLElement).closest("tr[data-row]");
    const i = all.findIndex((b) => row?.contains(b));
    if (i < 0) return;
    e.preventDefault();
    all[Math.min(all.length - 1, Math.max(0, i + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
  }

  private explain(t: Element | null): void {
    const th = t?.closest<HTMLElement>("th[data-col]") ?? null;
    const c = th && this.model?.cols.find((x) => x.id === th.dataset.col);
    this.tip.hidden = !c;
    if (!th || !c) return;
    this.tip.replaceChildren(el("strong", { text: c.label }), ...c.about.map((x) => el("p", { text: x })));
    const box = this.tip.offsetParent?.getBoundingClientRect();
    if (!box) return;
    const at = th.getBoundingClientRect();
    this.tip.style.top = `${at.bottom - box.top + 4}px`;
    this.tip.style.left = `${Math.max(4, Math.min(at.left - box.left, box.width - this.tip.offsetWidth - 4))}px`;
  }
}

/** Set a text only where it differs: a node that is left alone is not laid out again. */
const say = (t: Text, words: string): void => {
  if (t.data !== words) t.data = words;
};

/** Make a cell's parts: the value in two pieces, one of them a button when it is a place, and the line under it. */
function shapeCell(k: KeptCell, c: GridCell): void {
  const had = k.td.contains(document.activeElement);
  k.place = null;
  const part = (t: Text, act: boolean): Node => {
    if (!act) return t;
    k.place = el("button", { cls: "opt-place" }, t);
    k.place.type = "button";
    k.place.dataset.act = "place";
    return k.place;
  };
  const v = el("div", { cls: "opt-v" }, part(k.main, c.act === "main"), part(k.tail, c.act === "tail"));
  if (c.retry) {
    const b = el("button", { text: "Try again" });
    b.type = "button";
    b.dataset.act = "retry";
    v.append(" ", b);
  }
  k.second = c.second ? new Text() : null;
  k.td.replaceChildren(v, ...(k.second ? [el("div", {}, k.second)] : []));
  if (had) k.td.querySelector("button")?.focus();
}

function fillCell(k: KeptCell, c: GridCell, pinned: boolean): void {
  const { td } = k;
  const shape = `${c.act} ${c.retry} ${!!c.second}`;
  if (shape !== k.shape) {
    k.shape = shape;
    shapeCell(k, c);
  }
  td.className = [c.cls, pinned ? "opt-pin" : ""].filter(Boolean).join(" ");
  td.colSpan = c.span;
  td.title = c.title;
  say(k.main, c.main);
  say(k.tail, c.tail);
  if (k.place) k.place.title = `${c.title}. Click to go there on the line sheet`;
  if (!k.second) return;
  say(k.second, c.second);
  (k.second.parentElement as HTMLElement).className = `opt-d${c.mark ? ` ${c.mark}` : ""}`;
}
