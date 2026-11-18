import { describe, it, expect } from "vitest";
import {
  imagePoint,
  drawnBox,
  validBox,
  emptyHistory,
  commit,
  undo,
  redo,
  Box,
} from "./annotations";
const size = { width: 640, height: 640 };
const box: Box = { id: "a", class_id: 0, x: 120, y: 85, width: 42, height: 35 };
describe("original image coordinates", () => {
  it("inverts zoom and pan across viewport sizes", () => {
    for (const scale of [0.5, 500 / 640, 1, 2.5]) {
      expect(
        imagePoint(
          { x: box.x * scale + 30, y: box.y * scale - 70 },
          { x: 30, y: -70, scale },
        ),
      ).toEqual({ x: 120, y: 85 });
    }
  });
  it("normalizes reverse drawing and clips boundaries", () => {
    expect(drawnBox({ x: 700, y: 100 }, { x: -10, y: 20 }, size)).toEqual({
      x: 0,
      y: 20,
      width: 640,
      height: 80,
    });
  });
  it("rejects invalid geometry and classes", () => {
    for (const patch of [
      { width: 0 },
      { height: -1 },
      { x: -1 },
      { x: 630 },
      { y: NaN },
      { class_id: 6 },
    ])
      expect(validBox({ ...box, ...patch }, size)).toBe(false);
    expect(validBox(box, size)).toBe(true);
  });
});
describe("annotation history", () => {
  it("undoes and redoes add, move, resize, class assignment and delete", () => {
    let h = commit(emptyHistory(), [box], size);
    for (const patch of [{ x: 140 }, { width: 100 }, { class_id: 4 }]) {
      const previous = h.present;
      h = commit(h, [{ ...h.present[0], ...patch }], size);
      expect(undo(h).present).toEqual(previous);
      expect(redo(undo(h))).toEqual(h);
    }
    const removed = commit(h, [], size);
    expect(undo(removed).present).toEqual(h.present);
    expect(redo(undo(removed)).present).toEqual([]);
  });
  it("rejects invalid edits and clears redo on a new edit", () => {
    const h = commit(emptyHistory(), [box], size);
    expect(commit(h, [{ ...box, width: -1 }], size)).toBe(h);
    expect(commit(h, [box, box], size)).toBe(h);
    expect(commit(undo(h), [{ ...box, id: "b" }], size).future).toEqual([]);
  });
});
