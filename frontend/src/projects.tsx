import { useEffect, useState } from "react";

export type Project = { id: string; name: string; categories: string[] };

export function Projects({ id, editor }: { id: string | null; editor: (project: Project) => React.ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    fetch(id ? "/api/projects/" + encodeURIComponent(id) : "/api/projects")
      .then(async response => {
        if (!response.ok) throw new Error(response.status === 404 ? "Project not found." : "Could not load projects.");
        const body = await response.json();
        setProjects(id ? [body] : body);
      }).catch(e => setError(e.message));
  }, [id]);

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
  return <>
    <header><div className="brand">PCB<span>Guard</span></div><span>Image annotation</span></header>
    <main className="projects">
      {error && <p role="alert">{error}</p>}
      {id ? <section><a href="/">Projects</a>{!error && <p>Loading project…</p>}</section> : <>
        <section><h1>Annotation projects</h1>
          <form onSubmit={create}>
            <label>Project name<input name="name" maxLength={120} required /></label>
            <label>Categories · one per line<textarea name="categories" rows={4} required /></label>
            <p>Category order sets the saved label IDs and is fixed when you create the project.</p>
            <button disabled={busy}>Create project</button>
          </form>
        </section>
        <section><h2>Open a project</h2>
          <ul>{projects.map(p => <li key={p.id}><a href={"/?project=" + p.id}>{p.name}</a></li>)}</ul>
          <a href="/?project=pcb">PCB defect preset</a>
          <p>The PCB preset uses six fixed labels and optional YOLO11n suggestions. In custom projects, YOLO-World can suggest boxes for your categories.</p>
        </section></>}
    </main>
  </>;
}
