import { describe, it, expect } from "vitest";
import {
  imagePoint,
  fittedView,
  clampStagePoint,
  drawnBox,
  validBox,
  duplicateGroups,
  findLabelConflicts,
  inspectionView,
  emptyHistory,
  commit,
  undo,
  redo,
  Box,
} from "./annotations";
const size = { width: 640, height: 640 };
it("centers fit and preserves the original image midpoint across viewport changes", () => {
  const image = {width: 810, height: 1080};
  for (const viewport of [{width: 830, height: 720}, {width: 480, height: 850}]) {
    const view = fittedView(image, viewport);
    const point = imagePoint({x:viewport.width/2, y:viewport.height/2}, view);
    expect(point.x).toBeCloseTo(405);
    expect(point.y).toBeCloseTo(540);
    expect(Math.min(view.x, view.y)).toBeCloseTo(20);
  }
});
const box: Box = { id: "a", class_id: 0, x: 120, y: 85, width: 42, height: 35 };
describe("pending AI label conflicts", () => {
  const dog = {...box, width: 100, height: 20, confidence: .55};
  const cat = {...dog, id: "b", class_id: 1, x: dog.x + 1, confidence: .60};
  it("flags Dog/Cat and Cup/Bottle with project-local IDs independent of confidence or input order", () => {
    const cup = {...dog, id: "c", x: 0, class_id: 8, confidence: .44};
    const bottle = {...cup, id: "d", width: 98, class_id: 17, confidence: .35};
    const pending = Object.freeze([bottle, cat, cup, dog]);
    expect(findLabelConflicts(pending)).toEqual([[dog, cat], [cup, bottle]]);
    expect(findLabelConflicts([...pending].reverse())).toEqual([[dog, cat], [cup, bottle]]);
    expect(pending).toEqual([bottle, cat, cup, dog]);
  });
  it("includes exactly .85 and excludes a slightly smaller overlap", () => {
    const boundary = {...cat, x: dog.x, width: 85};
    expect(findLabelConflicts([dog, boundary])).toEqual([[dog, boundary]]);
    expect(findLabelConflicts([dog, {...boundary, width: 84.999}])).toEqual([]);
  });
  it("ignores same-class boxes, edge contact and a different-sized box with the same center", () => {
    for (const other of [{...cat, class_id: dog.class_id}, {...cat, x: dog.x + dog.width},
                          {...cat, width: 20, x: dog.x + 40}]) {
      expect(findLabelConflicts([dog, other])).toEqual([]);
    }
  });
  it("skips malformed or zero-area entries without losing valid pairs", () => {
    for (const patch of [{width: 0}, {height: 0}, {width: -1}, {x: NaN}, {y: Infinity},
                         {x: -1}, {height: undefined}, {class_id: -1}, {confidence: NaN}]) {
      expect(findLabelConflicts([dog, cat, {...cat, id: "bad", ...patch} as typeof cat])).toEqual([[dog, cat]]);
    }
  });
});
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
  it("bounds the resize handle and the dragged box origin under pan and fractional zoom", () => {
    const view = { x: -20, y: 13, scale: 0.75 };
    const outside = { x: 800, y: 1000 };
    expect(clampStagePoint(outside, view, size)).toEqual({ x: 460, y: 493 });
    const travel = { width: size.width - box.width, height: size.height - box.height };
    const origin = imagePoint(clampStagePoint(outside, view, travel), view);
    expect(origin).toEqual({ x: 598, y: 605 });
    expect(clampStagePoint({ x: -100, y: 8 }, view, travel)).toEqual({ x: -20, y: 13 });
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
