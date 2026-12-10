// Shared two-step tool layout: 1 Sections -> 2 Settings, with a footer action bar.
import { ReactNode, useEffect, useState } from "react";
import { readSequence, selectedItems, SequenceInfo, clipInfo } from "../ppro/api";
import type { RunState } from "./common";

export type SectionMode = "all" | "inout" | "selection";
export type Sections = ReturnType<typeof useSections>;

/** Which part of the timeline and which audio tracks a tool works on. */
export function useSections() {
  const [mode, setModeRaw] = useState<SectionMode>("all");
  const [info, setInfo] = useState<SequenceInfo | null>(null);
  const [tracks, setTracks] = useState<number[]>([]);
  const [range, setRange] = useState<[number, number] | null>(null);
  const [error, setError] = useState("");
  const load = async () => {
    try {
      const s = await readSequence();
      setInfo(s);
      const withAudio = [...new Set(s.clips.filter((c) => c.kind === "audio").map((c) => c.track))].sort();
      setTracks(withAudio.length ? withAudio : [0]);
      setError("");
    } catch (e: any) { setError(String(e?.message ?? e)); setInfo(null); }
  };
  useEffect(() => { load(); }, []);
  const setMode = async (m: SectionMode) => {
    setModeRaw(m);
    if (m === "selection") {
      try {
        const items = await selectedItems();
        if (!items.length) { setRange(null); setError("Select clips in the timeline first."); return; }
        let lo = Infinity, hi = -Infinity;
        for (const it of items) {
          const ci = await clipInfo(it, "video", 0, 0);
          lo = Math.min(lo, ci.start); hi = Math.max(hi, ci.end);
        }
        setRange([lo, hi]); setError("");
      } catch (e: any) { setError(String(e?.message ?? e)); }
    } else setError("");
  };
  const bounds = (): [number, number] => {
    if (!info) return [0, 0];
    if (mode === "inout" && info.outPoint > info.inPoint) return [info.inPoint, info.outPoint];
    if (mode === "selection" && range) return range;
    return [0, info.duration];
  };
  const ready = !!info && info.clips.length > 0 && !(mode === "selection" && !range)
    && !(mode === "inout" && !(info.outPoint > info.inPoint)) && tracks.length > 0;
  const params = () => ({
    scope: mode === "selection" ? "range" : mode,
    range: mode === "selection" ? range : undefined,
    tracks: info && tracks.length && tracks.length < info.audioTracks ? tracks : undefined,
  });
  const hint = !info ? (error || "Open a sequence in the timeline.")
    : !info.clips.length ? "The sequence is empty."
      : mode === "inout" && !(info.outPoint > info.inPoint) ? "Set In and Out points on the timeline first."
        : mode === "selection" && !range ? (error || "Select clips in the timeline first.")
          : !tracks.length ? "Pick at least one audio track." : "";
  return { mode, setMode, info, tracks, setTracks, range, bounds, ready, params, hint, reload: load };
}

// ---------------------------------------------------------------- form pieces
export function Section({ icon, title, sub, children, right }: { icon?: string; title: string; sub?: string; children?: ReactNode; right?: ReactNode }) {
  return (
    <div className="sec">
      <div className="sec-title">{icon && <span className="sec-ico">{icon}</span>}<span style={{ flex: 1 }}>{title}</span>{right}</div>
      {sub && <div className="sec-sub">{sub}</div>}
      {children}
    </div>
  );
}

export function Radios<T extends string>({ value, options, onChange }: { value: T; options: { v: T; l: string; d?: string }[]; onChange: (v: T) => void }) {
  return (
    <div>
      {options.map((o) => (
        <div key={o.v} className={`radio ${value === o.v ? "on" : ""}`} onClick={() => onChange(o.v)}>
          <span className="rdot" /><div><div>{o.l}</div>{o.d && <div className="muted" style={{ fontSize: 11 }}>{o.d}</div>}</div>
        </div>
      ))}
    </div>
  );
}

export function Chips<T extends string>({ value, options, onChange }: { value?: T; options: { v: T; l: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="chiprow">
      {options.map((o) => <div key={o.v} className={`chip ${value === o.v ? "on" : ""}`} onClick={() => onChange(o.v)}>{o.l}</div>)}
    </div>
  );
}

export function Switch({ label, value, onChange }: { label: string; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="switchrow" onClick={() => onChange(!value)}>
      <div className={`switch ${value ? "on" : ""}`}><div className="knob" /></div><span>{label}</span>
    </div>
  );
}

/** Number field with a unit, like "300 milliseconds"; − / + buttons step it. */
export function Num({ label, value, step, min, max, unit, onChange }:
  { label: string; value: number; step: number; min: number; max: number; unit: string; onChange: (v: number) => void }) {
  const clamp = (v: number) => Math.round(Math.min(max, Math.max(min, v)) * 1000) / 1000;
  return (
    <div className="num">
      <div className="num-label">{label}</div>
      <div className="num-box">
        <span className="num-btn" onClick={() => onChange(clamp(value - step))}>−</span>
        <span className="num-val">{value}</span><span className="num-unit">{unit}</span>
        <span className="num-btn" onClick={() => onChange(clamp(value + step))}>+</span>
      </div>
    </div>
  );
}

export function BigSlider({ label, value, min, max, step, unit, onChange, left, right }:
  { label: string; value: number; min: number; max: number; step: number; unit?: string; onChange: (v: number) => void; left?: string; right?: string }) {
  return (
    <div className="bigslider">
      <div className="sec-title" style={{ marginBottom: 2 }}>{label}</div>
      <div className="bs-val">{value}{unit ?? ""}</div>
      <div className="row" style={{ margin: 0 }}>
        {left && <span className="muted">{left}</span>}
        <input type="range" min={min} max={max} step={step} value={value} onChange={(e: any) => onChange(Number(e.target.value))} style={{ flex: 1 }} />
        {right && <span className="muted">{right}</span>}
      </div>
    </div>
  );
}

export function TwoCol({ left, right }: { left: ReactNode; right: ReactNode }) {
  return (
    <div style={{ display: "flex", flexDirection: "row" }}>
      <div style={{ flex: 1, paddingRight: 10, borderRight: "1px solid var(--line)" }}>{left}</div>
      <div style={{ flex: 1, paddingLeft: 10 }}>{right}</div>
    </div>
  );
}

// ---------------------------------------------------------------- sections step
function TrackBar({ info, track, bounds }: { info: SequenceInfo; track: number; bounds: [number, number] }) {
  const dur = Math.max(0.001, info.duration);
  const clips = info.clips.filter((c) => c.kind === "audio" && c.track === track);
  return (
    <div className="trackbar">
      {clips.map((c, i) => (
        <div key={i} className="tb-clip" style={{ left: `${(c.start / dur) * 100}%`, width: `${((c.end - c.start) / dur) * 100}%` }} />
      ))}
      <div className="tb-sel" style={{ left: `${(bounds[0] / dur) * 100}%`, width: `${((bounds[1] - bounds[0]) / dur) * 100}%` }} />
    </div>
  );
}

const fmt = (t: number) => {
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = Math.floor(t % 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
};

function SectionsStep({ s, audio }: { s: Sections; audio: boolean }) {
  const info = s.info;
  const b = s.bounds();
  return (
    <Section icon="◎" title="Define sections" sub="Choose the part of the timeline CutPilot should work on">
      <div className="seg3">
        {([["all", "Entire timeline"], ["inout", "In/Out points"], ["selection", "Selected clips"]] as const).map(([k, l]) =>
          <div key={k} className={s.mode === k ? "on" : ""} onClick={() => s.setMode(k)}>{l}</div>)}
      </div>
      {info && (
        <div style={{ marginTop: 10 }}>
          <div className="row" style={{ margin: "0 0 2px 46px" }}><span className="muted" style={{ flex: 1 }}>{fmt(0)}</span><span className="muted">{fmt(info.duration)}</span></div>
          {Array.from({ length: Math.max(1, info.audioTracks) }, (_, t) => (
            <div key={t} className="trackrow">
              {audio ? (
                <div className={`cbox ${s.tracks.includes(t) ? "on" : ""}`} onClick={() => s.setTracks(s.tracks.includes(t) ? s.tracks.filter((x) => x !== t) : [...s.tracks, t].sort())}>
                  {s.tracks.includes(t) ? "✓" : ""}</div>
              ) : <div style={{ width: 16 }} />}
              <span className="trk">A{t + 1}</span>
              <TrackBar info={info} track={t} bounds={b} />
            </div>
          ))}
          <div className="legend">
            <span><span className="lg sel" /> Analyzed section</span>
            <span><span className="lg clip" /> Audio clips</span>
          </div>
        </div>
      )}
      <div className="btns"><span className="link" onClick={s.reload}>Refresh from timeline</span></div>
    </Section>
  );
}

// ---------------------------------------------------------------- shell
export type Cta = { label: string; onClick: () => void; disabled?: boolean };

export function ToolShell({ icon, title, go, sections, audioTracks = true, state, onCancel, cta, overview, children, intro }:
  {
    icon: string; title: string; go?: (p: string) => void; sections?: Sections; audioTracks?: boolean;
    state: RunState; onCancel?: () => void; cta: Cta; overview?: { ranges: [number, number][]; bounds: [number, number] } | null;
    children: ReactNode; intro?: string;
  }) {
  const [step, setStep] = useState<1 | 2>(sections ? 1 : 2);
  const onSections = !!sections && step === 1;
  const footerCta: Cta = onSections
    ? { label: "Validate sections", onClick: () => setStep(2), disabled: !sections!.ready }
    : cta;
  const hint = onSections ? sections!.hint : state.error || state.message;
  return (
    <div className="tool">
      <div className="tool-head">
        <span className="back" onClick={() => (step === 2 && sections ? setStep(1) : go?.("home"))}>←</span>
        <div className="tool-title"><span className="tool-ico">{icon}</span>{title}</div>
        <span style={{ width: 24 }} />
      </div>
      {sections && (
        <div className="stepper">
          <span className={`stp ${step === 1 ? "cur" : "done"}`} onClick={() => setStep(1)}>{step === 1 ? "1" : "✓"}</span><span className={step === 1 ? "" : "muted"}>Sections</span>
          <span className="stp-line" />
          <span className={`stp ${step === 2 ? "cur" : ""}`} onClick={() => sections.ready && setStep(2)}>2</span><span className={step === 2 ? "" : "muted"}>Settings</span>
        </div>
      )}
      <div className="tool-body">
        {intro && step === (sections ? 1 : 2) && <p className="muted" style={{ marginTop: 0 }}>{intro}</p>}
        {onSections ? <SectionsStep s={sections!} audio={audioTracks} /> : children}
      </div>
      <div className="tool-foot">
        {!onSections && overview && overview.bounds[1] > overview.bounds[0] && (
          <div className="ov">
            <div className="row" style={{ margin: "0 0 2px" }}><span className="muted" style={{ flex: 1 }}>{fmt(overview.bounds[0])}</span><span className="muted">{fmt(overview.bounds[1])}</span></div>
            <div className="ov-bar">
              {overview.ranges.map(([a, c], i) => {
                const [lo, hi] = overview.bounds;
                return <div key={i} className="ov-cut" style={{ left: `${((a - lo) / (hi - lo)) * 100}%`, width: `${Math.max(0.4, ((c - a) / (hi - lo)) * 100)}%` }} />;
              })}
            </div>
          </div>
        )}
        {state.busy && <div className="progress"><div style={{ width: `${Math.round(state.progress * 100)}%` }} /></div>}
        {hint && <div className={`foot-hint ${state.error || (onSections && sections?.hint) ? "err" : state.busy ? "muted" : "ok"}`}>{hint}</div>}
        {state.busy && !onSections
          ? <div className="cta ghost" onClick={onCancel}>Cancel</div>
          : <div className={`cta ${footerCta.disabled ? "off" : ""}`} onClick={() => !footerCta.disabled && footerCta.onClick()}>{footerCta.label}</div>}
      </div>
    </div>
  );
}
