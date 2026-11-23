import { describe, it, expect } from "vitest";
import {
  imagePoint,
  drawnBox,
  validBox,
  duplicateGroups,
  inspectionView,
  emptyHistory,
  commit,
  undo,
  redo,
  Box,
} from "./annotations";
const size = { width: 640, height: 640 };
const box: Box = { id: "a", class_id: 0, x: 120, y: 85, width: 42, height: 35 };
describe("annotation review", () => {
  it("uses the active category count when editing history", () => {
    const seventh = { ...box, class_id: 6 };
    const history = emptyHistory();
    expect(validBox(seventh, size)).toBe(false);
    expect(commit(history, [seventh], size, 7).present).toEqual([seventh]);
    expect(commit(history, [{ ...box, class_id: 1 }], size, 1)).toBe(history);
  });
  it("groups only equal classes and exact original-pixel bounds, including accepted AI boxes", () => {
    const tiny = { ...box, width: 1, height: 1 };
    expect(validBox(tiny, size)).toBe(true);
    expect(duplicateGroups([tiny])).toEqual([]);
    expect(duplicateGroups([
      tiny, { ...tiny, id: "b", class_id: 1 }, { ...tiny, id: "c", x: tiny.x + 0.01 },
      { ...tiny, id: "d", source: "ai" }, { ...tiny, id: "e" },
      { ...tiny, id: "f", class_id: 1 },
    ])).toEqual([[0, 3, 4], [1, 5]]);
  });
  it("centers inspection on the box, caps zoom and leaves the surrounding board visible", () => {
    for (const target of [box, { ...box, width: 1, height: 1 }, { ...box, width: 500 }]) {
      const viewport = { width: 600, height: 400 };
      const view = inspectionView(target, viewport);
      const center = imagePoint({ x: 300, y: 200 }, view);
      expect(center.x).toBeCloseTo(target.x + target.width / 2, 10);
      expect(center.y).toBeCloseTo(target.y + target.height / 2, 10);
      expect(view.scale).toBeLessThanOrEqual(8);
      expect(target.width * view.scale).toBeLessThanOrEqual(300);
      expect(target.height * view.scale).toBeLessThanOrEqual(200);
    }
  });
});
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
  it("keeps AI provenance when a seventh project category is corrected alongside a manual box", () => {
    const accepted: Box = {...box, id: "suggestion", class_id: 6, source: "ai"};
    const before = commit(emptyHistory(), [box, accepted], size, 7);
    const corrected: Box = {...accepted, class_id: 1, width: accepted.width + 3};
    const after = commit(before, [box, corrected], size, 7);
    expect(after.present).toEqual([box, corrected]);
    expect(undo(after).present).toEqual([box, accepted]);
  });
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
