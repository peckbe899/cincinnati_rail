// @vitest-environment happy-dom
// The cards of a bend point and a ground point: a value Ben is typing stays, and counts, when a solve lands and the
// card is built again under it.
import { afterEach, describe, expect, it } from "vitest";
import { Units } from "../../src/core/units.ts";
import { type GroundCtx, groundCard } from "../../src/plugins/line-sheet/cards.ts";
import { keepFocus } from "../../src/plugins/line-sheet/panel.ts";

const host = document.createElement("div");
afterEach(() => host.replaceChildren());

function sheet() {
  document.body.append(host);
  const g = { z: 257, sets: [] as [number, number | null][] };
  const ctx = (): GroundCtx => ({
    units: new Units("m"),
    c: 22_200,
    z: g.z,
    end: false,
    below: 250,
    gIn: 0,
    gOut: 0,
    rail: 240,
    from: 22_175,
    to: 22_225,
    points: 3,
    canEdit: true,
    set: (c, z) => {
      g.sets.push([c, z]);
      if (z !== null) g.z = z;
      draw();
    },
    remove: () => {},
  });
  const draw = () =>
    keepFocus(host, () => {
      const card = groundCard(ctx());
      host.replaceChildren(card);
      return card;
    });
  draw();
  const field = () => host.querySelector('[data-testid="ground-z"]') as HTMLInputElement;
  return { g, draw, field };
}
const enter = (i: HTMLInputElement) => i.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));

describe("a card's number field", () => {
  it("keeps the text and the focus when the card is built again, and Enter applies it once", () => {
    const { g, draw, field } = sheet();
    field().focus();
    field().value = "256.5";
    draw();
    expect(document.activeElement).toBe(field());
    expect(field().value).toBe("256.5");
    enter(field());
    expect(g.sets).toEqual([[22_200, 256.5]]);
    enter(field());
    expect(g.sets).toHaveLength(1);
  });

  it("applies it when Ben leaves the field, and not when the card is only built again", async () => {
    const { g, draw, field } = sheet();
    field().focus();
    field().value = "256.5";
    draw();
    await Promise.resolve();
    expect(g.sets).toEqual([]);
    field().blur();
    await Promise.resolve();
    expect(g.sets).toEqual([[22_200, 256.5]]);
  });

  it("keeps what is selected, so that typing over it replaces it", () => {
    const { draw, field } = sheet();
    field().focus();
    field().select();
    draw();
    expect([field().selectionStart, field().selectionEnd]).toEqual([0, "257.00".length]);
  });

  it("steps with the arrows, and leaves a text that is no number alone", () => {
    const { g, field } = sheet();
    field().focus();
    field().dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true }));
    field().dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    expect(g.sets.map(([, z]) => z)).toEqual([257.1, 257]);
    field().value = "deep";
    enter(field());
    expect(g.sets).toHaveLength(2);
    expect(field().classList.contains("bad")).toBe(true);
  });

  it("shows the level it has now when nothing was typed", () => {
    const { g, draw, field } = sheet();
    field().focus();
    g.z = 255;
    draw();
    expect(field().value).toBe("255.00");
    expect(document.activeElement).toBe(field());
  });
});
