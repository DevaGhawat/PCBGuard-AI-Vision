import { useEffect, useState } from "react";
import { Header } from "./shell";
import { colors } from "./annotations";
import type { Metadata } from "./study";

export type Project = { id: string; name: string; categories: string[] };

export function CategoryManager({ project, updated }: { project: Project; updated: (p: Project) => void }) {
  const [slot, setSlot] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const response = await fetch(`/api/projects/${project.id}/categories`, {
        method: "PATCH", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ name, category_id: slot === "" ? undefined : Number(slot),
          expected_categories: project.categories }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail :
        body.detail?.[0]?.msg || "Could not save category.");
      updated(body);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not save category."); }
    finally { setBusy(false); }
  }

  return <details><summary>Manage categories</summary>
    <form onSubmit={submit}>
      <label>Category to edit<select disabled={busy} value={slot} onChange={e => {
        const id = e.target.value;
        setSlot(id); setName(id === "" ? "" : project.categories[Number(id)]); setError("");
      }}>
        <option value="">Add a category</option>
        {project.categories.map((label, id) => <option key={id} value={id}>{label}</option>)}
      </select></label>
      {slot !== "" && <p>Renaming changes the label shown on every existing annotation with this category ID, including in COCO exports.</p>}
      <label>Category name<input required maxLength={120} disabled={busy} value={name}
        onChange={e => setName(e.target.value)} /></label>
      <button disabled={busy || !name.trim() || (slot !== "" && name.trim() === project.categories[Number(slot)])}>
        {slot === "" ? "Add category" : "Rename category"}
      </button>
      {error && <p role="alert">{error}</p>}
    </form>
  </details>;
}

export function Projects({ id, editor }: { id: string | null; editor: (project: Project) => React.ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch(id ? "/api/projects/" + encodeURIComponent(id) : "/api/projects", {signal: controller.signal})
      .then(async response => {
        if (!response.ok) throw new Error(response.status === 404 ? "Project not found." : "Could not load projects.");
        const body = await response.json();
        setProjects(id ? [body] : body);
        setLoaded(true);
      }).catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [id]);
  const [search, setSearch] = useState("");
  const [categoryText, setCategoryText] = useState("");
  const [summaries, setSummaries] = useState<Record<string, {images: number; annotations: number; cover?: string} | null>>({});
  useEffect(() => {
    if (id) return;
    const controller = new AbortController();
    async function read(path: string) {
      const response = await fetch(path, {signal: controller.signal});
      if (!response.ok) throw new Error("Project summary unavailable");
      return response.json();
    }
    for (const p of projects) {
      const scope = "project_id=" + encodeURIComponent(p.id);
      Promise.all([read("/api/export/coco/preview?scope=uploads&" + scope), read("/api/images?" + scope)])
        .then(([counts, images]: [{images: number; annotations: number}, Metadata[]]) => {
          if (!controller.signal.aborted) setSummaries(all => ({...all, [p.id]: {...counts, cover: images[0]?.image_url}}));
        }).catch(() => { if (!controller.signal.aborted) setSummaries(all => ({...all, [p.id]: null})); });
    }
    return () => controller.abort();
  }, [projects, id]);

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const categories = String(data.get("categories")).split(/\r?\n/).map(n => n.trim()).filter(Boolean);
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/projects", { method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ name: data.get("name"), categories }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail?.[0]?.msg || "Could not create project.");
      window.location.assign("/?project=" + body.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create project.");
      setBusy(false);
    }
  }
  if (id && projects.length) return editor(projects[0]);
  const visible = projects.filter(p => p.name.toLowerCase().includes(search.trim().toLowerCase()));
  const complete = loaded && projects.every(p => summaries[p.id]);
  const total = (key: "images" | "annotations") => complete ? projects.reduce((n,p) => n + summaries[p.id]![key], 0) : "—";
  const chips = (names: string[]) => <div className="chips">{names.map((name, i) =>
    <span className="chip" key={i}><i style={{background: colors[i % colors.length]}} />{name}</span>)}</div>;
  return <>
    <Header />
    <main className="dashboard">
      {error && <p role="alert">{error}</p>}
      {id ? <section><a href="/">Projects</a>{!error && <p>Loading project…</p>}</section> : <>
        <h1>Your projects</h1><p className="subtitle">AI-assisted image annotation platform</p>
        <div className="stats">{[
          ["Custom projects", loaded ? projects.length : "—"], ["Images", total("images")],
          ["Saved annotations", total("annotations")], ["Project categories", loaded ? projects.reduce((n,p) => n+p.categories.length,0) : "—"],
        ].map(([label,value]) => <div className="stat" key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
        <div className="dashboard-grid"><div className="project-column"><section className="card">
          <div className="section-heading"><h2>Annotation projects</h2>
            <input type="search" aria-label="Search projects" placeholder="Search projects…" value={search} onChange={e => setSearch(e.target.value)} />
          </div>
          {!loaded && !error && <p role="status">Loading projects…</p>}
          {loaded && !visible.length && <p className="muted">{search ? "No projects match your search." : "Create your first project to start annotating images."}</p>}
          <div className="project-grid">{visible.map(p => {
            const info = summaries[p.id], href = "/?project=" + encodeURIComponent(p.id);
            return <article className="project-card" key={p.id}>
              {info?.cover && <img loading="lazy" className="cover" src={info.cover} alt="" />}
              <div><h3><a href={href}>{p.name}</a></h3>
                <small>{p.categories.length} categories · {info ? `${info.images} image${info.images === 1 ? "" : "s"} · ${info.annotations} saved annotation${info.annotations === 1 ? "" : "s"}` :
                  info === null ? "Counts unavailable" : "Loading counts…"}</small>
                {chips(p.categories)}<a className="open-project" href={href} aria-label={"Open workspace for " + p.name}>Open workspace →</a>
              </div>
            </article>;
          })}</div>
        </section><section className="card preset"><div><h2>Specialized preset</h2><p>Six fixed PCB defect labels with optional YOLO11n suggestions.</p></div>
          <a className="nav-link" href="/?project=pcb">PCB defect preset</a></section></div>
        <section className="card create-project"><h2>Create a project</h2>
          <form onSubmit={create}>
            <label>Project name<input name="name" placeholder="e.g. Product packaging" maxLength={120} required /></label>
            <label>Categories · one per line<textarea name="categories" rows={4} required placeholder={"Bottle\nCap\nLabel"}
              value={categoryText} onChange={e => setCategoryText(e.target.value)} /></label>
            {chips(categoryText.split(/\r?\n/).map(n => n.trim()).filter(Boolean))}
            <p>Category order sets the saved label IDs. You can add or rename labels later.</p>
            <button className="primary" disabled={busy}>{busy ? "Creating…" : "Create project"}</button>
          </form>
        </section></div></>}
    </main>
  </>;
}
