// Client for the local CutPilot engine (engine/cutpilot_engine/server.py).
export const ENGINE = "http://127.0.0.1:47800";

export type JobState = { id: string; tool: string; state: "queued" | "running" | "done" | "error" | "cancelled"; progress: number; message: string; error: string | null; result?: any };

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(ENGINE + path, { ...init, headers: { "content-type": "application/json", ...(init?.headers || {}) } });
  } catch {
    throw new Error("Can't reach the CutPilot engine. Start it with engine\\run.ps1 (or the CutPilot Engine shortcut).");
  }
  if (!r.ok) {
    let msg = `${r.status}`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* ignore */ }
    throw new Error(`Engine error: ${msg}`);
  }
  return r.json();
}

export const health = () => req<any>("/health");
export const getSettings = () => req<any>("/settings");
export const saveSettings = (patch: Record<string, unknown>) => req<any>("/settings", { method: "POST", body: JSON.stringify(patch) });
export const library = () => req<any>("/library");
export const log = (name: string, data: Record<string, unknown>) =>
  req<any>("/log", { method: "POST", body: JSON.stringify({ name, ...data }) }).catch((e) => { lastError = String(e?.message ?? e); return null; });
export let lastError = "";

/** Path of the open project: the engine writes files for Premiere into a "CutPilot Media" folder beside it. */
async function projectPath(): Promise<string> {
  try {
    const ppro = require("premierepro");
    const p = await ppro.Project.getActiveProject();
    return (p && p.path) || "";
  } catch { return ""; }
}

export async function runJob(tool: string, params: Record<string, unknown>, onUpdate?: (j: JobState) => void, signal?: { cancelled: boolean }): Promise<any> {
  const body = { tool, params: { projectPath: await projectPath(), ...params } };
  const job = await req<JobState>("/jobs", { method: "POST", body: JSON.stringify(body) });
  let delay = 300;
  for (;;) {
    await new Promise((r) => setTimeout(r, delay));
    delay = Math.min(1000, delay + 100);
    if (signal?.cancelled) {
      await req(`/jobs/${job.id}/cancel`, { method: "POST" }).catch(() => null);
      throw new Error("Cancelled");
    }
    const j = await req<JobState>(`/jobs/${job.id}`);
    onUpdate?.(j);
    if (j.state === "done") return j.result;
    if (j.state === "error") throw new Error(j.error || "Job failed");
    if (j.state === "cancelled") throw new Error("Cancelled");
  }
}
