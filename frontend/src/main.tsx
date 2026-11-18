import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Stage,
  Layer,
  Image as CanvasImage,
  Rect,
  Transformer,
} from "react-konva";
import Konva from "konva";
import {
  Box,
  Point,
  View,
  classes,
  colors,
  imagePoint,
  drawnBox,
  validBox,
  emptyHistory,
  commit,
  undo,
  redo,
} from "./annotations";
import "./style.css";
type Metadata = {
  id: string;
  width: number;
  height: number;
  image_url: string;
  reference_url: string | null;
};
function App() {
  const [meta, setMeta] = useState<Metadata | null>(null);
  const [bitmap, setBitmap] = useState<HTMLImageElement>();
  const [history, setHistory] = useState(emptyHistory);
  const [selected, setSelected] = useState<string | null>(null);
  const [classId, setClassId] = useState(0);
  const [mode, setMode] = useState<"draw" | "select" | "pan">("draw");
  const [view, setView] = useState<View>({ x: 20, y: 20, scale: 1 });
  const [size, setSize] = useState({ width: 700, height: 600 });
  const [draft, setDraft] = useState<Box | null>(null);
  const [status, setStatus] = useState("Upload a PCB image to begin");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<Konva.Stage>(null);
  const transformer = useRef<Konva.Transformer>(null);
  const start = useRef<Point | null>(null);
  const pan = useRef<{ pointer: Point; view: View } | null>(null);
  const selectedBox = history.present.find((b) => b.id === selected);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) =>
      setSize({
        width: entry.contentRect.width,
        height: entry.contentRect.height,
      }),
    );
    if (host.current) observer.observe(host.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    const node = stage.current?.findOne("#" + selected);
    transformer.current?.nodes(node && mode === "select" ? [node] : []);
  }, [selected, history, mode, bitmap]);
  useEffect(() => {
    if (!meta) return;
    setBitmap(undefined);
    const image = new window.Image();
    image.onload = () => {
      setBitmap(image);
      setStatus("Ready to annotate");
    };
    image.onerror = () =>
      setError("Could not load the stored PCB image. Try uploading again.");
    image.src = meta.image_url;
    return () => {
      image.onload = null;
      image.onerror = null;
    };
  }, [meta]);
  function fit(m = meta) {
    if (m)
      setView({
        x: 20,
        y: 20,
        scale: Math.min(
          (size.width - 40) / m.width,
          (size.height - 40) / m.height,
        ),
      });
  }
  async function upload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      history.present.length &&
      !window.confirm("Replace this image and discard its local annotations?")
    )
      return;
    const form = new FormData(event.currentTarget);
    const reference = form.get("reference") as File;
    if (!reference.size) form.delete("reference");
    setBusy(true);
    setError("");
    setStatus("Uploading images…");
    try {
      const response = await fetch("/api/images", {
        method: "POST",
        body: form,
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(
          typeof body?.detail === "string"
            ? body.detail
            : `Upload failed (${response.status}). Check the selected files.`,
        );
      }
      const data: Metadata = await response.json();
      setMeta(data);
      setHistory(emptyHistory());
      setSelected(null);
      setDraft(null);
      start.current = null;
      fit(data);
      setStatus("Loading stored image…");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
      setStatus("Upload failed");
    } finally {
      setBusy(false);
    }
  }
  function update(box: Box) {
    if (!meta || !validBox(box, meta)) {
      setError("Box must have positive dimensions and stay inside the image.");
      return;
    }
    setHistory((h) =>
      commit(
        h,
        h.present.map((b) => (b.id === box.id ? box : b)),
        meta,
      ),
    );
  }
  function finish() {
    if (draft && meta && validBox(draft, meta)) {
      const box = { ...draft, id: crypto.randomUUID() };
      setHistory((h) =>
        commit(h, [...h.present, box], meta),
      );
      setSelected(box.id);
    }
    setDraft(null);
    start.current = null;
    pan.current = null;
  }
  function zoom(factor: number) {
    const center = { x: size.width / 2, y: size.height / 2 };
    const point = imagePoint(center, view);
    const scale = Math.max(0.05, Math.min(8, view.scale * factor));
    setView({
      scale,
      x: center.x - point.x * scale,
      y: center.y - point.y * scale,
    });
  }
  return (
    <>
      <header>
        <div className="brand">
          PCB<span>Guard</span>
        </div>
        <span>Manual annotation workspace</span>
        <span className="local">Annotations · local session only</span>
      </header>
      <main>
        <aside>
          <h2>Image pair</h2>
          <form onSubmit={upload}>
            <label>
              Tested PCB
              <input
                name="image"
                type="file"
                accept="image/png,image/jpeg"
                required
                disabled={busy}
              />
            </label>
            <label>
              Reference <small>optional</small>
              <input
                name="reference"
                type="file"
                accept="image/png,image/jpeg"
                disabled={busy}
              />
            </label>
            <button className="primary" disabled={busy}>
              {busy ? "Uploading…" : "Open image pair"}
            </button>
          </form>
          <h2>Defect class</h2>
          <label>
            Class for new boxes
            <select
              value={classId}
              onChange={(e) => setClassId(Number(e.target.value))}
            >
              {classes.map((name, i) => (
                <option key={name} value={i}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <h2>
            Annotations <span>{history.present.length}</span>
          </h2>
          <div className="annotation-list">
            {history.present.length === 0 && (
              <p>Choose Draw, then drag over a defect.</p>
            )}
            {history.present.map((box, i) => (
              <button
                key={box.id}
                className={
                  selected === box.id ? "chosen annotation" : "annotation"
                }
                onClick={() => {
                  setSelected(box.id);
                  setMode("select");
                }}
              >
                <i style={{ background: colors[box.class_id] }} />
                {i + 1}. {classes[box.class_id]}
                <small>
                  {Math.round(box.width)} × {Math.round(box.height)} px
                </small>
              </button>
            ))}
          </div>
          {selectedBox && (
            <section>
              <label>
                Selected box class
                <select
                  value={selectedBox.class_id}
                  onChange={(e) =>
                    update({ ...selectedBox, class_id: Number(e.target.value) })
                  }
                >
                  {classes.map((name, i) => (
                    <option key={name} value={i}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <p className="coordinates">
                x {selectedBox.x.toFixed(1)} · y {selectedBox.y.toFixed(1)}
                <br />
                {selectedBox.width.toFixed(1)} × {selectedBox.height.toFixed(1)}{" "}
                px
              </p>
              <button
                onClick={() => {
                  if (meta)
                    setHistory((h) =>
                      commit(
                        h,
                        h.present.filter((b) => b.id !== selected),
                        meta,
                      ),
                    );
                  setSelected(null);
                }}
              >
                Delete selected
              </button>
            </section>
          )}
        </aside>
        <section className="workspace">
          <div className="toolbar">
            <div>
              {(["draw", "select", "pan"] as const).map((tool) => (
                <button
                  key={tool}
                  disabled={!bitmap}
                  className={mode === tool ? "chosen" : ""}
                  onClick={() => {
                    finish();
                    setMode(tool);
                  }}
                >
                  {tool}
                </button>
              ))}
            </div>
            <div>
              <button
                disabled={!history.past.length}
                onClick={() => setHistory(undo)}
              >
                Undo
              </button>
              <button
                disabled={!history.future.length}
                onClick={() => setHistory(redo)}
              >
                Redo
              </button>
            </div>
            <div>
              <button disabled={!bitmap} onClick={() => zoom(0.8)}>
                −
              </button>
              <span>{Math.round(view.scale * 100)}%</span>
              <button disabled={!bitmap} onClick={() => zoom(1.25)}>
                +
              </button>
              <button disabled={!bitmap} onClick={() => fit()}>
                Fit
              </button>
            </div>
          </div>
          <div className="canvas" ref={host}>
            {!bitmap && (
              <div className="empty">
                {meta ? "Loading image…" : "Your PCB inspection canvas"}
                <small>JPEG or PNG · paired reference optional</small>
              </div>
            )}
            <Stage
              ref={stage}
              width={size.width}
              height={size.height}
              x={view.x}
              y={view.y}
              scaleX={view.scale}
              scaleY={view.scale}
              onMouseDown={(e) => {
                if (!bitmap || !meta || e.evt.button !== 0) return;
                const p = stage.current!.getPointerPosition()!;
                if (mode === "pan") pan.current = { pointer: p, view };
                else if (mode === "draw") {
                  start.current = imagePoint(p, view);
                  setSelected(null);
                } else if (
                  e.target === stage.current ||
                  e.target.getClassName() === "Image"
                )
                  setSelected(null);
              }}
              onMouseMove={() => {
                const p = stage.current?.getPointerPosition();
                if (!p || !meta) return;
                if (pan.current)
                  setView({
                    ...pan.current.view,
                    x: pan.current.view.x + p.x - pan.current.pointer.x,
                    y: pan.current.view.y + p.y - pan.current.pointer.y,
                  });
                if (start.current)
                  setDraft({
                    id: "draft",
                    class_id: classId,
                    ...drawnBox(start.current, imagePoint(p, view), meta),
                  });
              }}
              onMouseUp={finish}
              onMouseLeave={finish}
            >
              <Layer>
                <CanvasImage image={bitmap} />
                {history.present.map((box) => (
                  <Rect
                    key={box.id}
                    {...box}
                    stroke={colors[box.class_id]}
                    strokeWidth={2 / view.scale}
                    fill={colors[box.class_id] + "18"}
                    draggable={mode === "select"}
                    listening={mode === "select"}
                    onClick={() => setSelected(box.id)}
                    onDragStart={() => setSelected(box.id)}
                    onDragEnd={(e) => {
                      const node = e.target;
                      const x = Math.max(
                        0,
                        Math.min(meta!.width - box.width, node.x()),
                      );
                      const y = Math.max(
                        0,
                        Math.min(meta!.height - box.height, node.y()),
                      );
                      node.position({ x, y });
                      update({ ...box, x, y });
                    }}
                    onTransformEnd={(e) => {
                      const node = e.target;
                      const next = {
                        ...box,
                        x: node.x(),
                        y: node.y(),
                        width: node.width() * node.scaleX(),
                        height: node.height() * node.scaleY(),
                      };
                      node.scale({ x: 1, y: 1 });
                      if (validBox(next, meta!)) update(next);
                      else {
                        node.position(box);
                        node.size(box);
                        setError(
                          "Resize rejected. Keep the box inside the image.",
                        );
                      }
                    }}
                  />
                ))}
                {draft && (
                  <Rect
                    {...draft}
                    stroke={colors[classId]}
                    strokeWidth={2 / view.scale}
                    listening={false}
                  />
                )}
                <Transformer
                  ref={transformer}
                  rotateEnabled={false}
                  flipEnabled={false}
                  keepRatio={false}
                  boundBoxFunc={(old, next) =>
                    next.width < view.scale || next.height < view.scale
                      ? old
                      : next
                  }
                />
              </Layer>
            </Stage>
          </div>
          <footer role="status">
            {status}
            <span>
              {meta
                ? `${meta.width} × ${meta.height} px · ${history.present.length} annotations`
                : "No image loaded"}
            </span>
          </footer>
          {error && (
            <p className="error" role="alert">
              {error}
              <button onClick={() => setError("")}>Dismiss</button>
            </p>
          )}
        </section>
        <aside className="reference">
          <h2>Reference image</h2>
          {meta?.reference_url ? (
            <img
              src={meta.reference_url}
              alt="Defect-free PCB reference"
              onError={() => setError("Could not load the reference image.")}
            />
          ) : (
            <p>
              Upload a reference alongside the tested PCB to compare details.
            </p>
          )}
          <p>
            Boxes use original-image pixels. Annotations are lost when this page
            is refreshed.
          </p>
        </aside>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
