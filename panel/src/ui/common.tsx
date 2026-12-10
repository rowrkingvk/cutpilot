import { ReactNode, useRef, useState } from "react";
import { readSequence, activeSequence, SequenceInfo, project, ppro } from "../ppro/api";
import { runJob, JobState, log } from "../lib/engine";
import type { Sequence } from "@adobe/premierepro";

export type RunState = { busy: boolean; progress: number; message: string; error: string | null };

/** Runs: snapshot sequence -> engine job -> result; and Premiere edits with progress. */
export function useTool<T = any>(tool: string) {
  const [state, setState] = useState<RunState>({ busy: false, progress: 0, message: "", error: null });
  const [result, setResult] = useState<T | null>(null);
  const [seqInfo, setSeqInfo] = useState<SequenceInfo | null>(null);
  const seqRef = useRef<Sequence | null>(null);
  const cancel = useRef({ cancelled: false });

  const analyze = async (params: Record<string, unknown>) => {
    cancel.current = { cancelled: false };
    setState({ busy: true, progress: 0, message: "Reading the timeline…", error: null });
    setResult(null);
    try {
      const seq = await activeSequence();
      seqRef.current = seq;
      const info = await readSequence(seq);
      setSeqInfo(info);
      const r = await runJob(tool, { ...params, seq: info }, (j: JobState) =>
        setState((s) => ({ ...s, progress: j.progress, message: j.message })), cancel.current);
      setResult(r);
      setState({ busy: false, progress: 1, message: "Analysis done.", error: null });
      return r as T;
    } catch (e: any) {
      setState({ busy: false, progress: 0, message: "", error: String(e?.message ?? e) });
      return null;
    }
  };

  const apply = async (fn: (seq: Sequence, info: SequenceInfo, report: (f: number, m?: string) => void) => Promise<string | void>) => {
    setState({ busy: true, progress: 0, message: "Editing the timeline…", error: null });
    try {
      // re-fetch the analysed sequence by guid: script objects go stale between steps
      let seq: Sequence | null = null;
      if (seqInfo) seq = await (await project()).getSequence(ppro.Guid.fromString(seqInfo.guid)).catch(() => null);
      seq = seq ?? (await activeSequence());
      const info = seqInfo ?? (await readSequence(seq));
      const msg = await fn(seq, info, (f, m) => setState((s) => ({ ...s, progress: f, message: m ?? s.message })));
      setState({ busy: false, progress: 1, message: msg || "Applied.", error: null });
    } catch (e: any) {
      log("panel-errors", { tool, error: String(e?.message ?? e), stack: String(e?.stack ?? "") });
      setState({ busy: false, progress: 0, message: "", error: String(e?.message ?? e) });
    }
  };

  return { state, result, setResult, seqInfo, analyze, apply, cancel: () => { cancel.current.cancelled = true; } };
}

export function Status({ state, onCancel }: { state: RunState; onCancel?: () => void }) {
  if (!state.busy && !state.error && !state.message) return null;
  return (
    <div className="card">
      {state.busy && <div className="progress"><div style={{ width: `${Math.round(state.progress * 100)}%` }} /></div>}
      {state.message && <p className={state.busy ? "muted" : "ok"}>{state.message}</p>}
      {state.error && <p className="err">{state.error}</p>}
      {state.busy && onCancel && <button onClick={onCancel}>Cancel</button>}
    </div>
  );
}

export function Card({ title, children, hint }: { title?: string; children: ReactNode; hint?: string }) {
  return (
    <div className="card">
      {title && <h2>{title}</h2>}
      {hint && <p className="muted" style={{ marginTop: -4, marginBottom: 6 }}>{hint}</p>}
      {children}
    </div>
  );
}

export function Slider({ label, value, min, max, step, unit, onChange }:
  { label: string; value: number; min: number; max: number; step: number; unit?: string; onChange: (v: number) => void }) {
  return (
    <div className="row">
      <label>{label}</label>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e: any) => onChange(Number(e.target.value))} />
      <span className="val">{value}{unit ?? ""}</span>
    </div>
  );
}

export function Toggle({ label, value, onChange }: { label: string; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="row" style={{ cursor: "pointer" }} onClick={() => onChange(!value)}>
      <label>{label}</label>
      <div className="seg" style={{ width: 90 }}>
        <div className={value ? "on" : ""}>On</div><div className={!value ? "on" : ""}>Off</div>
      </div>
    </div>
  );
}

export function Choice<T extends string>({ label, value, options, onChange }:
  { label?: string; value: T; options: { v: T; l: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="row">
      {label && <label>{label}</label>}
      <div className="seg" style={{ flex: label ? 1.3 : 1 }}>
        {options.map((o) => <div key={o.v} className={o.v === value ? "on" : ""} onClick={() => onChange(o.v)}>{o.l}</div>)}
      </div>
    </div>
  );
}

export function Scope({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return <Choice label="Analyze" value={value as any} onChange={onChange}
    options={[{ v: "all", l: "Whole sequence" }, { v: "inout", l: "In → Out" }]} />;
}

export const tc = (t: number) => {
  const m = Math.floor(t / 60), s = Math.floor(t % 60), f = Math.floor((t % 1) * 10);
  return `${m}:${String(s).padStart(2, "0")}.${f}`;
};

/** Waveform with cut ranges shaded. */
export function Wave({ peaks, cuts, bounds }: { peaks: number[]; cuts: [number, number][]; bounds: [number, number] }) {
  const [lo, hi] = bounds;
  const span = Math.max(0.001, hi - lo);
  return (
    <div style={{ position: "relative", height: 60, background: "var(--bg)", borderRadius: 5, overflow: "hidden" }}>
      {peaks.map((p, i) => {
        const h = Math.max(2, p * 100);
        return <div key={i} style={{ position: "absolute", left: `${(i / peaks.length) * 100}%`, width: `${100 / peaks.length + 0.05}%`, top: `${(100 - h) / 2}%`, height: `${h}%`, background: "var(--accent2)", opacity: 0.8 }} />;
      })}
      {cuts.map(([a, b], i) => (
        <div key={i} style={{ position: "absolute", top: 0, bottom: 0, left: `${((a - lo) / span) * 100}%`, width: `${((b - a) / span) * 100}%`, background: "rgba(255,92,105,.45)" }} />
      ))}
    </div>
  );
}

/** Two-column layout without CSS grid or flex-wrap (UXP supports neither reliably). */
export function Grid2({ children }: { children: ReactNode[] }) {
  const items = (children as ReactNode[]).flat().filter(Boolean);
  const rows: ReactNode[][] = [];
  for (let i = 0; i < items.length; i += 2) rows.push(items.slice(i, i + 2));
  return (
    <div>
      {rows.map((r, i) => (
        <div key={i} style={{ display: "flex", flexDirection: "row", marginBottom: 6 }}>
          <div style={{ flex: 1, marginRight: 6 }}>{r[0]}</div>
          <div style={{ flex: 1 }}>{r[1] ?? null}</div>
        </div>
      ))}
    </div>
  );
}
