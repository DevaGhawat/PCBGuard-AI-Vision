import { memo, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Stage,
  Layer,
  Group,
  Image as CanvasImage,
  Rect,
  Text,
  Transformer,
} from "react-konva";
import Konva from "konva";
import {
  Box,
  Prediction,
  Point,
  Size,
  View,
  classes as pcbClasses,
  colors as palette,
  imagePoint,
  fittedView,
  clampPoint,
  clampStagePoint,
  inspectionView,
  duplicateGroups,
  findLabelConflicts,
  drawnBox,
  validBox,
  emptyHistory,
  commit,
  undo,
  redo,
} from "./annotations";
import { CategoryManager, Projects, type Project } from "./projects";
import { Header } from "./shell";
import "./style.css";
import { Metadata, studyMode, useStudy } from "./study";

function DuplicateWarning({ numbers }: { numbers: number[] }) {
  const [dismissed, setDismissed] = useState(false);
  if (dismissed) return null;
  return <p className="duplicate-warning">
    Boxes {numbers.join(", ")} have the same class and identical bounds.
    {" "}<button onClick={() => setDismissed(true)}>Dismiss duplicate warning</button>
  </p>;
}

const pcbPreset: Project = { id: "pcb", name: "PCB defect preset", categories: pcbClasses };

const LabelConflictWarning = memo(function LabelConflictWarning({pending, classes}: {
  pending: Prediction[]; classes: string[];
}) {
  const pairs = findLabelConflicts(pending);
  if (!pairs.length) return null;
  const numbers = new Map(pending.map((p, i) => [p.id, i + 1]));
  const label = (p: Prediction) => `AI ${numbers.get(p.id)} · ${classes[p.class_id]} · ${Math.round(p.confidence * 100)}%`;
  return <div className="conflict-warning" aria-live="polite">
    <strong>Possible label conflict</strong>
    <p>These suggestions cover nearly the same region. Review both labels.</p>
    <ul>{pairs.map(([a, b]) =>
      <li key={a.id + ":" + b.id}>{label(a)} / {label(b)}</li>
    )}</ul>
  </div>;
});

function App({ project: initialProject }: { project: Project }) {
  const [project, setProject] = useState(initialProject);
  const pcb = project.id === "pcb";
  const classes = project.categories;
  const colors = classes.map((_, i) => palette[i % palette.length]);
  function apiPath(path: string) {
    if (pcb) return path;
    return path + (path.includes("?") ? "&" : "?") + "project_id=" + encodeURIComponent(project.id);
  }
  const study = useStudy();
  const trial = study.session;
  const [referenceReady, setReferenceReady] = useState("");
  const gated = studyMode && !study.active;
  const [meta, setMeta] = useState<Metadata | null>(null);
  const [images, setImages] = useState<Metadata[]>([]);
  const [saved, setSaved] = useState("[]");
  const [exportScope, setExportScope] = useState("uploads");
  const [preview, setPreview] = useState<{scope: string; images: number; annotations: number} | null>(null);
  const [previewError, setPreviewError] = useState(false);
  const [refreshPreview, setRefreshPreview] = useState(0);
  const [bitmap, setBitmap] = useState<HTMLImageElement>();
  const [localHistory, setHistory] = useState(emptyHistory);
  const [localPredictions, setPredictions] = useState<Prediction[]>([]);
  const [localRejected, setRejected] = useState<string[]>([]);
  const history = trial?.history ?? localHistory;
  const predictions = trial?.predictions ?? localPredictions;
  const rejected = trial?.rejected ?? localRejected;
  const pending = useMemo(() => predictions.filter((p) =>
    !rejected.includes(p.id) && !history.present.some((box) => box.id === p.id)),
    [predictions, rejected, history.present]);
  const dirty = !studyMode && JSON.stringify(history.present) !== saved;
  const [selected, setSelected] = useState<string | null>(null);
  const [classId, setClassId] = useState(0);
  const [mode, setMode] = useState<"draw" | "select" | "pan">("draw");
  const [view, setView] = useState<View>({ x: 20, y: 20, scale: 1 });
  const fitting = useRef(true);
  const [size, setSize] = useState({ width: 700, height: 600 });
  const [draft, setDraft] = useState<Box | null>(null);
  const [resizing, setResizing] = useState<Size | null>(null);
  const [status, setStatus] = useState("Upload an image to begin");
  const help = useRef<HTMLDialogElement>(null);
  const referenceDialog = useRef<HTMLDialogElement>(null);
  const [saving, setSaving] = useState(false);
  const [editorBusy, setBusy] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const busy = editorBusy || study.busy || suggesting;
  const aiVocabulary = useRef(new AbortController());
  const categoryChannel = useRef<BroadcastChannel | null>(null);
  const [aiProblem, setAiProblem] = useState<string>();
  const [aiRequested, setAiRequested] = useState(pcb);
  const [error, setError] = useState("");
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<Konva.Stage>(null);
  const transformer = useRef<Konva.Transformer>(null);
  const start = useRef<Point | null>(null);
  const pan = useRef<{ pointer: Point; view: View } | null>(null);
  const selectedBox = history.present.find((b) => b.id === selected);
  const extent = resizing ?? draft ?? selectedBox;
  useEffect(() => {
    if (studyMode) return;
    const controller = new AbortController();
    setPreview(null);
    setPreviewError(false);
    fetch(apiPath(`/api/export/coco/preview?scope=${exportScope}`), {signal: controller.signal, cache: "no-store"})
      .then(async response => {
        if (!response.ok) throw new Error();
        const counts = await response.json();
        if (!controller.signal.aborted) setPreview(counts);
      })
      .catch(() => { if (!controller.signal.aborted) setPreviewError(true); });
    return () => controller.abort();
  }, [exportScope, images, saved, refreshPreview]);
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
      setError("Could not load the stored image. Try uploading again.");
    image.src = meta.image_url;
    return () => {
      image.onload = null;
      image.onerror = null;
    };
  }, [meta]);
  function categoriesUpdated(updated: Project) {
    aiVocabulary.current.abort();
    aiVocabulary.current = new AbortController();
    setProject(updated);
    setPredictions([]); setRejected([]); setSuggesting(false);
    setAiRequested(false); setAiProblem(undefined); setError("");
    setStatus("Categories updated. Load the AI assistant to use these labels.");
  }
  function checkVocabulary(labels: string[]) {
    if (pcb) return true;
    if (!Array.isArray(labels)) throw new Error("The assistant did not report its categories.");
    if (JSON.stringify(labels) === JSON.stringify(classes)) return true;
    categoriesUpdated({ ...project, categories: labels });
    return false;
  }
  useEffect(() => {
    if (pcb) return;
    const channel = new BroadcastChannel("pcbguard-categories-" + project.id);
    categoryChannel.current = channel;
    let refresh: AbortController | undefined;
    async function refreshCategories() {
      refresh?.abort();
      refresh = new AbortController();
      const { signal } = refresh;
      try {
        const response = await fetch("/api/projects/" + project.id, {cache: "no-store", signal});
        if (!response.ok) throw new Error();
        const current: Project = await response.json();
        if (!signal.aborted && JSON.stringify(current.categories) !== JSON.stringify(classes)) categoriesUpdated(current);
      } catch {
        if (!signal.aborted) setError("Could not refresh project categories.");
      }
    }
    channel.onmessage = refreshCategories;
    window.addEventListener("focus", refreshCategories);
    return () => {
      refresh?.abort(); channel.close(); categoryChannel.current = null;
      window.removeEventListener("focus", refreshCategories);
    };
  }, [project]);
  async function loadAssistant() {
    const { signal } = aiVocabulary.current;
    setAiRequested(true);
    setAiProblem(undefined);
    try {
      const response = await fetch(apiPath("/api/model/readiness"), {cache: "no-store", signal});
      const body = await response.json();
      if (signal.aborted) return;
      if (!response.ok || body.status !== "ready")
        throw new Error(body.detail || "Could not verify the CPU model.");
      if (checkVocabulary(body.categories)) setAiProblem("");
    } catch (e) {
      if (!signal.aborted) setAiProblem(e instanceof Error ? e.message : "Could not verify the CPU model.");
    }
  }
  useEffect(() => {
    if (studyMode) return;
    if (pcb) void loadAssistant();
    fetch(apiPath("/api/images"))
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not list uploaded images");
        setImages(await response.json());
      })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (dirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => {
    if (!studyMode) return;
    const image = trial?.image ?? null;
    setMeta(image); setBitmap(undefined); setReferenceReady(""); setSelected(null); setDraft(null);
    start.current = null; pan.current = null; setMode("draw"); setClassId(0);
    if (image) fit(image);
  }, [trial?.id]);
  useEffect(() => {
    if (gated) { setDraft(null); start.current = null; pan.current = null; }
  }, [gated]);
  async function reopen(image: Metadata) {
    if (dirty && !window.confirm("Discard unsaved annotations and reload?"))
      return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(apiPath(`/api/images/${image.id}/annotations`));
      if (!response.ok) throw new Error(`Reload failed (${response.status})`);
      const data = await response.json();
      setMeta(image);
      setPredictions([]);
      setRejected([]);
      setHistory({ ...emptyHistory(), present: data.annotations });
      setSaved(JSON.stringify(data.annotations));
      setSelected(null);
      setDraft(null);
      start.current = null;
      fit(image);
      setStatus("Annotations loaded");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reload failed");
    } finally {
      setBusy(false);
    }
  }
  async function downloadCoco() {
    if (!preview || preview.scope !== exportScope) return;
    if (dirty && !window.confirm('You have unsaved changes. Download the selected scope with saved annotations only?')) return;
    setBusy(true); setError('');
    try {
      const response = await fetch(apiPath(`/api/export/coco?scope=${exportScope}`), {cache: "no-store"});
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(body?.detail || `Export failed (${response.status}).`);
      }
      if (response.headers.get("X-Export-Images") !== String(preview.images) ||
          response.headers.get("X-Export-Annotations") !== String(preview.annotations)) {
        setRefreshPreview(n => n + 1);
        throw new Error("Saved counts changed. Review the updated counts and download again.");
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = !pcb ? "project-" + project.id + "-coco.zip" : exportScope === "uploads" ? "pcbguard-coco.zip" : "pcbguard-completed-study-coco.zip";
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStatus('COCO ZIP downloaded');
    } catch (e) { setError(e instanceof Error ? e.message : 'Export failed'); }
    finally { setBusy(false); }
  }
  async function save() {
    if (!meta) return;
    const snapshot = history.present;
    setSaving(true);
    setBusy(true);
    setError("");
    try {
      const response = await fetch(apiPath(`/api/images/${meta.id}/annotations`), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ annotations: snapshot }),
      });
      if (!response.ok)
        throw new Error(
          `Save failed (${response.status}). Your edits are still here.`,
        );
      setSaved(JSON.stringify(snapshot));
      setStatus("Annotations saved");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
      setBusy(false);
    }
  }
  async function suggest() {
    if (!meta || busy) return;
    if (studyMode) { study.event("suggest"); return; }
    const { signal } = aiVocabulary.current;
    setSuggesting(true);
    setError("");
    setStatus(pcb ? "Running defect detector…" : "Finding objects with YOLO-World…");
    try {
      const response = await fetch(apiPath(`/api/images/${meta.id}/predict`), { method: "POST", signal });
      const body = await response.json();
      if (signal.aborted) return;
      if (!response.ok) {
        if (response.status === 503) setAiProblem(body.detail || "CPU runtime unavailable.");
        throw new Error(body.detail || `Inference failed (${response.status})`);
      }
      if (!checkVocabulary(body.categories)) return;
      setPredictions(body.predictions);
      setStatus(body.predictions.length ? `Detector returned ${body.predictions.length} suggestions`
        : pcb ? "No defects suggested" : "No objects suggested");
    } catch (e) {
      if (signal.aborted) return;
      setStatus("Inference failed");
      setError(e instanceof Error ? e.message : "Inference unavailable");
    } finally {
      if (!signal.aborted) setSuggesting(false);
    }
  }
  function accept({ confidence: _confidence, ...box }: Prediction) {
    if (!meta) return;
    if (studyMode) study.event("accept", {target: box.id});
    else setHistory((h) => commit(h, [...h.present, { ...box, source: "ai" }], meta, classes.length));
    setSelected(box.id);
    setMode("select");
  }
  function fit(m = meta) {
    fitting.current = true;
    if (m) setView(fittedView(m, size));
  }
  useEffect(() => {
    if (fitting.current && meta) fit(meta);
  }, [size.width, size.height]);
  async function upload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      dirty &&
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
      const response = await fetch(apiPath("/api/images"), {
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
      setPredictions([]);
      setRejected([]);
      setSaved("[]");
      setImages((items) => [data, ...items]);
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
    if (!meta || !validBox(box, meta, classes.length)) {
      setError("Box must have positive dimensions and stay inside the image.");
      return;
    }
    if (studyMode) {
      const old = history.present.find(b => b.id === box.id);
      if (old && (["x","y","width","height","class_id"] as const).some(k => old[k] !== box[k]))
        study.event("edit", {target: box.id, box});
      return;
    }
    setHistory((h) =>
      commit(
        h,
        h.present.map((b) => (b.id === box.id ? box : b)),
        meta, classes.length,
      ),
    );
  }
  function finish() {
    if (draft && meta && validBox(draft, meta, classes.length)) {
      const box = { ...draft, id: crypto.randomUUID() };
      if (studyMode) study.event("draw", {box});
      else setHistory((h) => commit(h, [...h.present, box], meta, classes.length));
      setSelected(box.id);
    }
    setDraft(null);
    start.current = null;
    pan.current = null;
  }
  function zoom(factor: number) {
    fitting.current = false;
    const center = { x: size.width / 2, y: size.height / 2 };
    const point = imagePoint(center, view);
    const scale = Math.max(0.05, Math.min(8, view.scale * factor));
    setView({
      scale,
      x: center.x - point.x * scale,
      y: center.y - point.y * scale,
    });
  }
  function deleteSelected() {
    if (!selected || !meta) return;
    if (studyMode) study.event("delete", {target: selected});
    else setHistory(h => commit(h, h.present.filter(b => b.id !== selected), meta, classes.length));
    setSelected(null);
  }
  function changeTool(tool: typeof mode) {
    finish();
    setMode(tool);
  }
  const shortcuts = [
    ["V", "Select"], ["B", "Draw bounding box"], ["H", "Pan"], ["Ctrl/⌘ S", "Save"],
    ["Ctrl/⌘ Z", "Undo"], ["Ctrl/⌘ Shift Z · Ctrl Y", "Redo"], ["Delete", "Delete selected box"],
    ["+ / −", "Zoom"], ["F", "Fit image"], ["Escape", "Cancel drawing or deselect"], ["?", "Keyboard shortcut help"],
  ];
  useEffect(() => {
    if (studyMode) return;
    function keydown(e: KeyboardEvent) {
      if (busy || e.defaultPrevented || e.altKey || e.isComposing || document.querySelector("dialog[open]") ||
          (e.target instanceof HTMLElement && (e.target.isContentEditable || e.target.closest("input, textarea, select")))) return;
      const key = e.key.toLowerCase();
      if (e.ctrlKey || e.metaKey) {
        if (key === "s" && !e.shiftKey) { e.preventDefault(); if (dirty && meta && !e.repeat) void save(); }
        if (key === "z" || (key === "y" && e.ctrlKey && !e.shiftKey)) {
          e.preventDefault(); setHistory(key === "y" || e.shiftKey ? redo : undo);
        }
        return;
      }
      if (key === "?") { e.preventDefault(); help.current?.showModal(); return; }
      if (!bitmap || !meta) return;
      if (key === "v") changeTool("select");
      else if (key === "b") changeTool("draw");
      else if (key === "h") changeTool("pan");
      else if (key === "+" || key === "=") zoom(1.25);
      else if (key === "-") zoom(0.8);
      else if (key === "f") fit();
      else if (key === "delete" && !e.repeat) deleteSelected();
      else if (key === "escape") { start.current = null; pan.current = null; setDraft(null); setSelected(null); }
      else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", keydown);
    return () => window.removeEventListener("keydown", keydown);
  });
  const aiState = !aiRequested ? "Not loaded" : aiProblem === undefined ? "Loading…" : aiProblem ? "Unavailable" : "Ready · CPU";
  return (
    <>
      <Header study={studyMode} project={studyMode ? "Annotation effort pilot" : project.name}>
        {!studyMode && pcb && <a className="study-link" href="/?study=1">Open study</a>}
        <span className={"local" + (dirty ? " unsaved" : "")}>{studyMode ? trial?.status ?? "Study setup" :
          saving ? "Saving…" : dirty ? "Unsaved changes" : "No unsaved changes"}</span>
        {!studyMode && <>
          <button className="primary" disabled={!meta || busy || !dirty} onClick={save}>
            Save
          </button>
          <button disabled={!meta || busy} onClick={() => meta && reopen(meta)}>
            Reload
          </button>
          <button disabled={busy || preview?.scope !== exportScope} onClick={downloadCoco}>Download COCO ZIP</button>
        </>}
      </Header>
      <main className="studio">
        <nav className="dock" aria-label="Canvas tools" style={{visibility: gated ? "hidden" : undefined}}>
          {(["select","draw","pan"] as const).map((tool,i) => <button key={tool}
            aria-label={tool} aria-pressed={mode === tool} title={["Select and edit","Draw bounding box","Pan"][i] + (studyMode ? "" : " (" + ["V","B","H"][i] + ")")}
            disabled={!bitmap || busy} onClick={() => changeTool(tool)}>{["↖","□","✥"][i]}</button>)}
          <hr />
          <button aria-label="Undo" title="Undo" disabled={busy || !history.past.length} onClick={() => studyMode ? study.event("undo") : setHistory(undo)}>↶</button>
          <button aria-label="Redo" title="Redo" disabled={busy || !history.future.length} onClick={() => studyMode ? study.event("redo") : setHistory(redo)}>↷</button>
          {!studyMode && meta?.reference_url && <button aria-label="Inspect reference" title="Inspect reference image" onClick={() => referenceDialog.current?.showModal()}>◧</button>}
          {!studyMode && <button className="help" aria-label="Keyboard shortcuts" title="Keyboard shortcuts (?)" onClick={() => help.current?.showModal()}>?</button>}
        </nav>
        <aside className="side library" inert={busy}>
          {studyMode ? <section>
            <h2>{study.assignment ? (study.assignment.condition === "A" ? "A · Manual" : "B · AI-assisted") : "Study queue"}</h2>
            <p>{study.assignment?.original_id}</p>
            {!trial && study.assignment && <button onClick={study.open}>Prepare image pair</button>}
            {trial && !study.active && trial.status !== "complete" &&
              <button disabled={busy || !bitmap || referenceReady !== meta?.id || !!study.error}
                onClick={() => study.event(trial.status === "ready" ? "start" : trial.status === "running" ? "recover" : "resume")}>
                {trial.status === "ready" ? "Start annotation" : trial.status === "running" ? "Recover interrupted session" : "Resume annotation"}
              </button>}
            {study.active && <>
              <button onClick={() => study.event("pause")}>Pause</button>
              <button disabled={busy || (trial?.condition === "B" && (!trial.suggested || pending.length > 0))}
                onClick={() => study.event("complete")}>Confirm final annotations</button>
            </>}
            {trial?.status === "complete" && <button onClick={study.next}>Next assignment</button>}
            {!study.assignment && !study.error && <p>No pending assignment.</p>}
            {trial?.uncertain && <p>Interrupted timing. This image is flagged for analysis.</p>}
            {gated && error && <p role="alert">{error}</p>}
            {study.error && <p role="alert">{study.error}</p>}
          </section> : <>
          <section><h2>{pcb ? "Image pair" : "Upload image"}</h2>
          <form onSubmit={upload}>
            <label>
              {pcb ? "Tested PCB" : "Image"}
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
              {pcb ? "Open image pair" : "Open image"}
            </button>
          </form></section>
          <section><h2>Images <span>{images.length}</span></h2>
          <label>
            Previously uploaded images
            <select
              disabled={busy}
              value={meta?.id ?? ""}
              onChange={(e) => {
                const image = images.find((item) => item.id === e.target.value);
                if (image) void reopen(image);
              }}
            >
              <option value="" disabled>
                Choose an image
              </option>
              {images.map((image) => (
                <option key={image.id} value={image.id}>
                  {image.id.slice(0, 8)} · {image.width} × {image.height}
                </option>
              ))}
            </select>
          </label>
          <div className="thumbs">{images.map(image =>
            <button key={image.id} disabled={busy} aria-label={"Open image " + image.id}
              aria-pressed={meta?.id === image.id} onClick={() => reopen(image)}>
              <img loading="lazy" src={image.image_url} alt="" /><small>{image.id.slice(0,8)}</small>
            </button>)}</div></section></>}
          <section hidden={gated}>
          <h2>{pcb ? "Defect class" : "Category"}</h2>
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
          <div className="category-list">{classes.map((name,id) =>
            <button key={id} disabled={busy} aria-pressed={classId === id} title={"Use " + name + " for new boxes"}
              onClick={() => setClassId(id)}><i style={{background: colors[id]}} />{name}</button>)}</div>
          {!pcb && <CategoryManager key={JSON.stringify(classes)} project={project} updated={p => {
            categoryChannel.current?.postMessage("changed");
            categoriesUpdated(p);
          }} />}
          </section>
          {!studyMode && <section><h2>COCO export</h2>
          {pcb && <label>Export scope
            <select value={exportScope} disabled={busy} onChange={e => setExportScope(e.target.value)}>
              <option value="uploads">Ordinary uploads</option>
              <option value="completed-study">Completed study images</option>
            </select>
          </label>}
          <p aria-live="polite" className="export-preview">
            {preview?.scope === exportScope ? `${preview.images} images · ${preview.annotations} saved annotations`
              : previewError ? "Export counts unavailable." : "Counting saved records…"}
          </p>
          {previewError && <button onClick={() => setRefreshPreview(n => n + 1)}>Retry export preview</button>}
          {exportScope === "completed-study" && <p>Keep study images private. Sharing requires permission.</p>}
          </section>}
        </aside>
        <section
          className="workspace"
          style={{visibility: gated ? "hidden" : undefined, pointerEvents: busy ? "none" : undefined}}
        >
          <div className="context"><strong>Annotation workspace</strong>
            {meta && <small>{meta.id.slice(0,8)}</small>}<span className="tool-name">{mode}</span></div>
          {!studyMode && <div className="extent-guide">
            <span>Enclose the entire visible {pcb ? "defect" : "object"}, including its outer edges.</span>
            {extent && <strong>{resizing ? "Resizing" : draft ? "Drawing" : "Selected"} · {extent.width.toFixed(1)} × {extent.height.toFixed(1)} px</strong>}
          </div>}
          <div className="viewport"><div className={"canvas tool-" + mode} ref={host}>
            {!bitmap && (
              <div className="empty">
                {meta ? "Loading image…" : "Image annotation canvas"}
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
                if (mode === "pan") { fitting.current = false; pan.current = { pointer: p, view }; }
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
                {pending.map((p, i) => (
                  <Group key={p.id} x={p.x} y={p.y} listening={false}>
                    <Rect width={p.width} height={p.height} stroke={colors[p.class_id]}
                      strokeWidth={3 / view.scale} dash={[7 / view.scale, 4 / view.scale]} />
                    <Text text={`AI ${i + 1}`} fontSize={13 / view.scale} fill="white"
                      stroke="#122532" strokeWidth={2 / view.scale} fillAfterStrokeEnabled />
                  </Group>
                ))}
                {history.present.map((box) => (
                  <Rect
                    key={box.id}
                    {...box}
                    stroke={colors[box.class_id]}
                    strokeWidth={(!studyMode && box.id === selected && mode !== "select" ? 3 : 2) / view.scale}
                    fill={colors[box.class_id] + "18"}
                    draggable={mode === "select"}
                    dragBoundFunc={(pos) => clampStagePoint(pos, view, {
                      width: meta!.width - box.width, height: meta!.height - box.height,
                    })}
                    listening={mode === "select"}
                    onClick={() => setSelected(box.id)}
                    onDragStart={() => setSelected(box.id)}
                    onTransform={studyMode ? undefined : (e) => {
                      const node = e.target;
                      setResizing({ width: node.width() * node.scaleX(), height: node.height() * node.scaleY() });
                    }}
                    onDragEnd={(e) => {
                      const node = e.target;
                      const pos = clampPoint(node.position(), {
                        width: meta!.width - box.width, height: meta!.height - box.height,
                      });
                      node.position(pos);
                      update({ ...box, ...pos });
                    }}
                    onTransformEnd={(e) => {
                      if (!studyMode) setResizing(null);
                      const node = e.target;
                      const next = {
                        ...box,
                        ...drawnBox(node.position(), {
                          x: node.x() + node.width() * node.scaleX(),
                          y: node.y() + node.height() * node.scaleY(),
                        }, meta!),
                      };
                      node.scale({ x: 1, y: 1 });
                      if (validBox(next, meta!, classes.length)) {
                        node.position(next);
                        node.size(next);
                        update(next);
                      }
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
                  ignoreStroke
                  rotateEnabled={false}
                  flipEnabled={false}
                  keepRatio={false}
                  boundBoxFunc={(old, next) => {
                    if (!meta) return old;
                    const start = clampStagePoint(next, view, meta);
                    const end = clampStagePoint({ x: next.x + next.width, y: next.y + next.height }, view, meta);
                    const width = end.x - start.x, height = end.y - start.y;
                    return width < view.scale || height < view.scale ? old : { ...next, ...start, width, height };
                  }}
                />
              </Layer>
            </Stage>
          </div>
          <div className="toolbar zoom">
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
          </div></div>
          <footer role="status">
            {saving ? "Saving…" : status}
            <span>
              {meta
                ? `${meta.width} × ${meta.height} px · ${history.present.length} annotation${history.present.length === 1 ? "" : "s"}`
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
        <aside className="side review" style={{visibility: gated ? "hidden" : undefined}}>
          {(!studyMode || trial?.condition === "B") && <section><h2>AI assistant</h2><div className="ai-card">
            <div className="model-heading"><strong>{pcb ? "YOLO11n" : "YOLO-World v2"}</strong>
              {!studyMode && <span className={"model-state" + (aiState.startsWith("Ready") ? " ready" : "")}>{aiState}</span>}</div>
            {!studyMode && !pcb && !aiRequested && <p>Suggest objects using this project’s categories.</p>}
          {!pcb && !aiRequested && <button className="primary" onClick={loadAssistant}>Load AI assistant</button>}
          {!studyMode && aiRequested && aiProblem === undefined && <p aria-live="polite">{pcb ? "Checking CPU model…" : "Loading YOLO-World and project categories…"}</p>}
          {!studyMode && aiProblem && <p role="alert"><strong>AI suggestions unavailable.</strong> {aiProblem}
            {" "}Manual annotation is available. {pcb ? "Reload this page after correcting the setup."
              : <button onClick={loadAssistant}>Retry loading assistant</button>}</p>}
          {(pcb || aiProblem === "") && <button className="primary" disabled={!bitmap || busy || (!studyMode && aiProblem !== "")} onClick={suggest}>
            {pcb ? "Suggest defects" : "Suggest objects"}
          </button>}
          </div>
          {!pcb && <LabelConflictWarning pending={pending} classes={classes} />}
          {pending.map((p, i) => (
            <div className="suggestion" key={p.id}>
              <p>AI {i + 1} · {classes[p.class_id]} · {Math.round(100 * p.confidence)}%</p>
              <div className="confidence-track" aria-hidden="true"><i style={{width: (p.confidence * 100) + "%", background: colors[p.class_id]}} /></div>
              <button disabled={busy} onClick={() => accept(p)}>Accept &amp; edit</button>{" "}
              <button disabled={busy} onClick={() => studyMode ? study.event("reject", {target:p.id}) : setRejected((ids) => [...ids, p.id])}>Reject</button>
            </div>
          ))}
          {studyMode && trial?.suggested && !pending.length && <p>No pending suggestions.</p>}
          {!studyMode && status.startsWith("No ") && <p>{status}</p>}
          </section>}
          <section inert={busy}>
          <h2>
            Annotations <span>{history.present.length}</span>
          </h2>
          <div className="annotation-list">
            {history.present.length === 0 && (
              <p>Choose Draw, then drag over {pcb ? "a defect" : "an object"}.</p>
            )}
            {history.present.map((box, i) => (
              <button
                key={box.id}
                className={
                  selected === box.id ? "chosen annotation" : "annotation"
                }
                aria-pressed={studyMode ? undefined : selected === box.id}
                aria-keyshortcuts={studyMode ? undefined : "ArrowUp ArrowDown"}
                onKeyDown={studyMode ? undefined : (event) => {
                  if (busy || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
                  const next = event.key === "ArrowDown" ? i + 1 : event.key === "ArrowUp" ? i - 1 : null;
                  if (next === null) return;
                  event.preventDefault();
                  const button = event.currentTarget.parentElement?.children[next];
                  if (button instanceof HTMLButtonElement) { button.focus(); button.click(); }
                }}
                onClick={() => {
                  setSelected(box.id);
                  setMode("select");
                }}
              >
                <i style={{ background: colors[box.class_id] }} />
                {i + 1}. {classes[box.class_id]}
                {box.source === "ai" && " · AI"}
                <small>
                  {Math.round(box.width)} × {Math.round(box.height)} px
                </small>
              </button>
            ))}
          </div>
          {!studyMode && history.present.length > 1 && <small>Focus a box in the list and use ↑ or ↓ to review.</small>}
          {!studyMode && duplicateGroups(history.present).map(group => (
            <DuplicateWarning key={group.map(i => history.present[i].id).join(",")}
              numbers={group.map(i => i + 1)} />
          ))}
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
              {!studyMode && <button onClick={() => {
                setMode("select");
                fitting.current = false;
                setView(inspectionView(selectedBox, size));
              }}>Inspect selected box</button>}
              <button
                onClick={deleteSelected}
              >
                Delete selected
              </button>
            </section>
          )}
          </section>
          <section><h2>Reference image</h2>
          {meta?.reference_url ? (
            <img
              key={meta.id} onLoad={() => setReferenceReady(meta.id)}
              src={meta.reference_url}
              alt={pcb ? "Defect-free PCB reference" : "Reference image"}
              onError={() => setError("Could not load the reference image.")}
            />
          ) : (
            <p>
              Upload a reference alongside the image to compare details.
            </p>
          )}
          <p>
            {studyMode ? "Study edits are recorded automatically. Confirm the final annotations to finish this image." : <>Boxes use original-image pixels. Use Save to persist edits. Reload
            restores the last saved annotations.</>}
          </p></section>
        </aside>
      </main>
      <dialog ref={help} aria-labelledby="shortcut-heading"><h2 id="shortcut-heading">Keyboard shortcuts</h2>
        <dl>{shortcuts.map(([key, action]) => <div key={key}><dt>{action}</dt><dd><kbd>{key}</kbd></dd></div>)}</dl>
        <form method="dialog"><button autoFocus>Close</button></form>
      </dialog>
      <dialog ref={referenceDialog} aria-label="Reference comparison">{!studyMode && meta?.reference_url &&
        <div className="comparison">{[["Tested image",meta.image_url],["Reference",meta.reference_url]].map(([name,url]) =>
          <figure key={name}><figcaption>{name}</figcaption><img src={url} alt={name} /></figure>)}</div>}
        <form method="dialog"><button>Close</button></form>
      </dialog>
    </>
  );
}
const projectId = new URLSearchParams(location.search).get("project");
createRoot(document.getElementById("root")!).render(
  studyMode || projectId === "pcb" ? <App project={pcbPreset} /> :
    <Projects id={projectId} editor={project => <App key={project.id} project={project} />} />,
);
