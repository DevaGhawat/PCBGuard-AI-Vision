export type Box = {
  id: string;
  source?: "ai";
  class_id: number;
  x: number;
  y: number;
  width: number;
  height: number;
};
export type Prediction = Box & { confidence: number };
export const LABEL_CONFLICT_IOU = 0.85;

/** Each unordered pair appears once, in stable suggestion-ID order. */
export function findLabelConflicts(pending: readonly Prediction[]): [Prediction, Prediction][] {
  const boxes = pending.filter(p => p && typeof p.id === "string" && p.id.length > 0 &&
    Number.isInteger(p.class_id) && p.class_id >= 0 &&
    Number.isFinite(p.confidence) && p.confidence >= 0 && p.confidence <= 1 &&
    [p.x, p.y, p.width, p.height].every(Number.isFinite) &&
    p.x >= 0 && p.y >= 0 && p.width > 0 && p.height > 0);
  boxes.sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  const conflicts: [Prediction, Prediction][] = [];
  for (let i = 0; i < boxes.length; i++) {
    const a = boxes[i];
    for (let j = i + 1; j < boxes.length; j++) {
      const b = boxes[j];
      if (a.class_id === b.class_id || a.id === b.id) continue;
      const width = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
      const height = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
      if (width <= 0 || height <= 0) continue;
      const intersection = width * height;
      const union = a.width * a.height + b.width * b.height - intersection;
      if (intersection / union >= LABEL_CONFLICT_IOU) conflicts.push([a, b]);
    }
  }
  return conflicts;
}
export type Point = { x: number; y: number };
export type View = Point & { scale: number };
export type Size = { width: number; height: number };
export function fittedView(image: Size, viewport: Size): View {
  const scale = Math.min(Math.max(1, viewport.width - 40) / image.width,
    Math.max(1, viewport.height - 40) / image.height);
  return { scale, x: (viewport.width - image.width * scale) / 2,
    y: (viewport.height - image.height * scale) / 2 };
}
export function inspectionView(box: Box, viewport: Size): View {
  // Leave one box width/height of surrounding board visible across each axis.
  const scale = Math.min(8, viewport.width / (2 * box.width), viewport.height / (2 * box.height));
  return {
    scale,
    x: viewport.width / 2 - (box.x + box.width / 2) * scale,
    y: viewport.height / 2 - (box.y + box.height / 2) * scale,
  };
}

export function duplicateGroups(boxes: Box[]): number[][] {
  const groups = new Map<string, number[]>();
  boxes.forEach((box, index) => {
    const key = [box.class_id, box.x, box.y, box.width, box.height].join(",");
    const group = groups.get(key);
    if (group) group.push(index);
    else groups.set(key, [index]);
  });
  return Array.from(groups.values()).filter(group => group.length > 1);
}
export const classes = [
  "Open",
  "Short",
  "Mousebite",
  "Spur",
  "Copper",
  "Pin-hole",
];
export const colors = [
  "#e85d5d",
  "#d79226",
  "#27a684",
  "#6989ed",
  "#b66ad8",
  "#d65d9a",
];
export function imagePoint(point: Point, view: View): Point {
  return {
    x: (point.x - view.x) / view.scale,
    y: (point.y - view.y) / view.scale,
  };
}
export function clampPoint(point: Point, size: Size): Point {
  return {
    x: Math.max(0, Math.min(size.width, point.x)),
    y: Math.max(0, Math.min(size.height, point.y)),
  };
}
// Konva supplies absolute positions to both dragBoundFunc and boundBoxFunc.
export function clampStagePoint(point: Point, view: View, size: Size): Point {
  return {
    x: Math.max(view.x, Math.min(point.x, view.x + size.width * view.scale)),
    y: Math.max(view.y, Math.min(point.y, view.y + size.height * view.scale)),
  };
}
export function drawnBox(start: Point, end: Point, size: Size) {
  const a = clampPoint(start, size),
    b = clampPoint(end, size);
  return {
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    width: Math.abs(a.x - b.x),
    height: Math.abs(a.y - b.y),
  };
}
export function validBox(box: Box, size: Size, categoryCount = classes.length): boolean {
  return (
    [box.x, box.y, box.width, box.height].every(Number.isFinite) &&
    Number.isInteger(box.class_id) &&
    box.class_id >= 0 &&
    box.class_id < categoryCount &&
    box.width >= 1 &&
    box.height >= 1 &&
    box.x >= 0 &&
    box.y >= 0 &&
    box.x + box.width <= size.width + 1e-6 &&
    box.y + box.height <= size.height + 1e-6
  );
}
export type History = { past: Box[][]; present: Box[]; future: Box[][] };
export const emptyHistory = (): History => ({
  past: [],
  present: [],
  future: [],
});
export function commit(history: History, boxes: Box[], size: Size, categoryCount = classes.length): History {
  if (
    !boxes.every((box) => validBox(box, size, categoryCount)) ||
    new Set(boxes.map((b) => b.id)).size !== boxes.length
  )
    return history;
  return {
    past: [...history.past, history.present],
    present: boxes,
    future: [],
  };
}
export function undo(h: History): History {
  if (!h.past.length) return h;
  return {
    past: h.past.slice(0, -1),
    present: h.past[h.past.length - 1],
    future: [h.present, ...h.future],
  };
}
export function redo(h: History): History {
  if (!h.future.length) return h;
  return {
    past: [...h.past, h.present],
    present: h.future[0],
    future: h.future.slice(1),
  };
}
