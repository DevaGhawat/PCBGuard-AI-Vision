import { useEffect, useRef, useState } from "react";
import type { Box, History, Prediction } from "./annotations";

export type Metadata = {id: string; width: number; height: number; image_url: string; reference_url: string | null};
type Assignment = {original_id: string; condition: "A" | "B"};
type Session = Assignment & {
  id: string; image: Metadata; seq: number; status: "ready" | "running" | "paused" | "complete";
  history: History; predictions: Prediction[]; rejected: string[]; suggested: boolean; uncertain: boolean;
};
type Change = {box?: Box; target?: string};
export const studyMode = new URLSearchParams(globalThis.location?.search).get("study") === "1";
export function activeSlice(previous: number, instant: number, lastInput: number) {
  const end = Math.min(instant, lastInput + 60000);
  return {elapsed: Math.max(0, Math.round(end) - Math.round(previous)), idle: instant >= lastInput + 60000};
}
const now = () => performance.now();

async function request(path: string, options?: RequestInit) {
  const response = await fetch("/api/study/" + path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Study request failed");
  return body;
}

export function useStudy() {
  const [assignment, assign] = useState<Assignment | null>(null);
  const [session, render] = useState<Session | null>(null);
  const [error, fail] = useState("");
  const [active, show] = useState(false);
  const [busy, lock] = useState(false);
  const current = useRef<Session | null>(null);
  const clock = useRef<number | null>(null);
  const lastInput = useRef(0);
  const failed = useRef(false);
  const queue = useRef(Promise.resolve());
  function receive(s: Session | null) {
    current.current = s; render(s);
  }
  async function next() {
    try {
      fail("");
      const data = await request("next");
      assign(data.assignment); receive(data.session);
    } catch (e) { fail(String(e)); }
  }
  async function open() {
    if (!assignment) return;
    lock(true); fail("");
    try { receive(await request("open/" + assignment.original_id, {method: "POST"})); }
    catch (e) { fail(String(e)); }
    finally { lock(false); }
  }
  function event(kind: string, change: Change = {}, instant = now()) {
    const beginning = ["start", "resume", "recover"].includes(kind);
    if (!current.current || failed.current || beginning !== (clock.current === null)) return;
    const slice = activeSlice(clock.current ?? instant, instant, lastInput.current);
    if (!beginning && slice.idle) { kind = "pause"; change = {}; }
    const elapsed = beginning ? 0 : slice.elapsed;
    const closing = kind === "pause" || kind === "complete";
    if (closing) show(false);
    clock.current = closing ? null : instant;
    if (beginning) lastInput.current = instant;
    if (kind !== "heartbeat") lock(true);
    queue.current = queue.current.then(async () => {
      if (failed.current) return;
      const s = current.current!;
      try {
        receive(await request(s.id + "/events", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({kind, seq:s.seq + 1, elapsed_ms:elapsed, ...change}),
          keepalive: closing,
        }));
        if (beginning && clock.current !== null) {
          if (document.hidden || !document.hasFocus()) event("pause");
          else show(true);
        }
      } catch (e) {
        failed.current = true; clock.current = null; show(false);
        fail(String(e) + ". Reload to recover the last recorded action.");
      } finally { if (kind !== "heartbeat") lock(false); }
    });
  }
  useEffect(() => {
    if (!studyMode) return;
    void next();
    const pause = () => event("pause");
    const visibility = () => { if (document.hidden) pause(); };
    const activity = () => {
      if (clock.current === null) return;
      if (now() - lastInput.current >= 60000) event("pause", {}, lastInput.current + 60000);
      else lastInput.current = now();
    };
    const timer = window.setInterval(() => {
      if (clock.current === null) return;
      if (document.hidden || !document.hasFocus()) pause();
      else if (now() - lastInput.current >= 60000) event("pause", {}, lastInput.current + 60000);
      else event("heartbeat");
    }, 4000);
    window.addEventListener("blur", pause);
    window.addEventListener("pagehide", pause);
    document.addEventListener("visibilitychange", visibility);
    for (const type of ["pointermove","pointerdown","keydown","wheel"]) window.addEventListener(type,activity);
    return () => {
      clearInterval(timer);
      window.removeEventListener("blur", pause);
      window.removeEventListener("pagehide", pause);
      document.removeEventListener("visibilitychange", visibility);
      for (const type of ["pointermove","pointerdown","keydown","wheel"]) window.removeEventListener(type,activity);
    };
  }, []);
  return {assignment, session, active, busy, error, event, next, open};
}
