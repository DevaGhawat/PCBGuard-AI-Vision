import { useState, type ReactNode } from "react";

export function Header({ project, study = false, children }: { project?: string; study?: boolean; children?: ReactNode }) {
  const [light, setLight] = useState(document.documentElement.dataset.theme === "light");
  function toggle() {
    const theme = light ? "dark" : "light";
    document.documentElement.dataset.theme = theme;
    setLight(!light);
    try { localStorage.setItem("annotra-theme", theme); } catch { /* Theme still works for this visit. */ }
  }
  const brand = <><span className="logo" aria-hidden="true">⌗</span>Annotra</>;
  const crumb = project && <span className="crumb" title={project}>{project}</span>;
  return <header className="top">
    {study ? <><span className="brand">{brand}</span>{crumb}</> : <>
      <a className="brand" href="/" aria-label="Annotra home">{brand}</a>
      <nav aria-label="Project navigation"><a href="/" className="nav-link">Projects</a>{crumb}</nav>
    </>}
    <div className="header-actions">{children}
      <button className="theme" onClick={toggle} title={light ? "Switch to dark theme" : "Switch to light theme"}>
        <span aria-hidden="true">{light ? "☾" : "☀"}</span> {light ? "Dark" : "Light"}
      </button>
    </div>
  </header>;
}
