import { useEffect, useMemo, useRef, useState } from "react";
import { ENGINE } from "../lib/engine";
import { useTool, Slider, Choice, Toggle } from "./common";
import { placeFile } from "../ppro/edit";
import { activeSequence, selectedItems, clipInfo, trackItems, removeItems } from "../ppro/api";
import { runJob } from "../lib/engine";
import { TranscriptEditor, Word, SrtSource, Srt, srtParams } from "./transcript";
import { TRANSLATE_LANGS } from "./tools";

type Preset = Record<string, any> & { id: string; name: string; family: string; builtin: boolean; favorite: boolean };
type Lib = { presets: Preset[]; fonts: string[]; frames: number; still: number };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(ENGINE + path, { ...init, headers: { "content-type": "application/json" } });
  if (!r.ok) throw new Error(`Engine error ${r.status}`);
  return r.json();
}

/** Animated preview: a still frame; while hovered, all frames are stacked (so each loads once) and only the
 *  current one is shown. Swapping one <img src> per frame made the thumbnail flash blank while loading. */
export function FlipFrames({ src, frames, still, play, height, fps = 12 }:
  { src: (n: number) => string; frames: number; still: number; play: boolean; height?: number | string; fps?: number }) {
  const [n, setN] = useState(still);
  useEffect(() => {
    if (!play) { setN(still); return; }
    let i = still;
    const t = setInterval(() => { i = (i % frames) + 1; setN(i); }, 1000 / fps);
    return () => clearInterval(t);
  }, [play, frames, still, fps]);
  const box = { position: "relative" as const, width: "100%", height: height ?? "auto" };
  const img = (k: number, show: boolean, abs: boolean) => (
    <img key={k} src={src(k)} style={{ width: "100%", height: height ?? "auto", display: "block", borderRadius: 7,
      position: abs ? "absolute" : "relative", left: 0, top: 0, opacity: show ? 1 : 0 }} />);
  if (!play) return <div style={box}>{img(still, true, false)}</div>;
  return <div style={box}>{img(still, true, false)}
    {Array.from({ length: frames }, (_, i) => i + 1).filter((k) => k !== still).map((k) => img(k, k === n, true))}
  </div>;
}

function Thumb({ id, frames, still, play, version = "", height = 98 }: { id: string; frames: number; still: number; play: boolean; version?: string; height?: number }) {
  return <FlipFrames src={(k) => `${ENGINE}/captions/preview/${id}/${k}.jpg${version}`} frames={frames} still={still} play={play} height={height} />;
}

function Card({ p, lib, selected, onSelect, onFav, onEdit }:
  { p: Preset; lib: Lib; selected: boolean; onSelect: () => void; onFav: () => void; onEdit: () => void }) {
  const [hover, setHover] = useState(false);
  return (
    <div className={`pcard ${selected ? "on" : ""}`} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)} onClick={onSelect}>
      <div className="pthumb" style={{ height: 98 }}><Thumb id={p.id} frames={lib.frames} still={lib.still} play={hover} /></div>
      <div className="pcheck">{selected ? "✓" : ""}</div>
      <div className="pbar">
        <span className="pname">{p.name}</span>
        <span className="picon" title="Favorite" onClick={(e: any) => { e.stopPropagation(); onFav(); }}>{p.favorite ? "★" : "☆"}</span>
        <span className="picon" title="Customize" onClick={(e: any) => { e.stopPropagation(); onEdit(); }}>✎</span>
      </div>
    </div>
  );
}

/** Three columns without CSS grid (UXP). */
export function Rows<T>({ items, cols, render }: { items: T[]; cols: number; render: (t: T) => any }) {
  const rows: T[][] = [];
  for (let i = 0; i < items.length; i += cols) rows.push(items.slice(i, i + cols));
  return (
    <div>
      {rows.map((r, i) => (
        <div key={i} style={{ display: "flex", flexDirection: "row", marginBottom: 8 }}>
          {Array.from({ length: cols }, (_, k) => (
            <div key={k} style={{ flex: 1, marginRight: k < cols - 1 ? 8 : 0 }}>{r[k] ? render(r[k]) : null}</div>
          ))}
        </div>
      ))}
    </div>
  );
}

const SWATCHES = ["#FFFFFF", "#111111", "#FFE14D", "#FFC23D", "#FF8A1F", "#FF3B3B", "#FF5FD2", "#B37CFF", "#3CC8FF", "#2EA8FF", "#5CFF8A", "#C6FF3D", "#F6EEDC", "#0A2A66"];
const ANIMS = ["pop", "slide", "drop", "bounce", "zoom", "blur", "stretch", "spin", "shake", "whip", "rise", "wipe", "split", "block", "dance", "glitch", "fade", "none"];

function Swatches({ label, value, onChange, allowNone }: { label: string; value?: string; onChange: (v?: string) => void; allowNone?: boolean }) {
  return (
    <div className="row"><label>{label}</label>
      <div style={{ display: "flex", flexDirection: "row" }}>
        {allowNone && <div className="sw none" onClick={() => onChange(undefined)} style={{ outline: !value ? "2px solid var(--accent)" : "" }}>∅</div>}
        {SWATCHES.map((c) => <div key={c} className="sw" onClick={() => onChange(c)} style={{ background: c, outline: value?.toUpperCase() === c ? "2px solid var(--accent)" : "" }} />)}
      </div>
    </div>
  );
}

/** Customize a preset with a live animated preview, then save it as your own. */
function Editor({ base, lib, onClose, onSaved }: { base: Preset; lib: Lib; onClose: () => void; onSaved: (p: Preset) => void }) {
  const strip = (p: Preset) => { const { builtin, favorite, ...rest } = p; void builtin; void favorite; return rest; };
  const [p, setP] = useState<Record<string, any>>(() => ({ ...strip(base), name: base.builtin ? `${base.name} (mine)` : base.name, id: base.builtin ? undefined : base.id }));
  const [draft, setDraft] = useState<string>(base.id);
  const [busy, setBusy] = useState(false);
  const [play, setPlay] = useState(false);
  const timer = useRef<any>(null);
  useEffect(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      setBusy(true);
      try { const { id, ...rest } = p; void id; setDraft((await api<{ id: string }>("/captions/draft", { method: "POST", body: JSON.stringify(rest) })).id); }
      catch { /* keep last */ }
      setBusy(false);
    }, 350);
  }, [JSON.stringify(p)]);
  const set = (k: string, v: any) => setP((x) => ({ ...x, [k]: v }));
  const emph = p.emph as any;
  const active = p.active as any;
  return (
    <div className="card">
      <div className="row"><h2 style={{ flex: 1, margin: 0 }}>Customize preset</h2><button onClick={onClose}>Close</button></div>
      <div className="pthumb big" onMouseEnter={() => setPlay(true)} onMouseLeave={() => setPlay(false)}>
        <Thumb id={draft} frames={lib.frames} still={lib.still} play={play} height={250} />
      </div>
      <p className="muted" style={{ marginTop: 0 }}>Hover the preview to play it.</p>
      {busy && <p className="muted">Updating preview…</p>}
      <div className="row"><label>Name</label><input type="text" value={p.name} onChange={(e: any) => set("name", e.target.value)} style={{ flex: 1.3 }} /></div>
      <div className="row"><label>Sample text</label><input type="text" value={p.sample ?? ""} onChange={(e: any) => set("sample", e.target.value)} style={{ flex: 1.3 }} /></div>
      <div className="row"><label>Font</label><select value={p.font ?? "poppins-black"} onChange={(e: any) => set("font", e.target.value)}>{lib.fonts.map((f) => <option key={f}>{f}</option>)}</select></div>
      <Slider label="Size" value={Number(p.size ?? 0.075)} min={0.03} max={0.16} step={0.005} onChange={(v) => set("size", v)} />
      <Swatches label="Text color" value={p.color ?? "#FFFFFF"} onChange={(v) => set("color", v)} />
      <Choice label="Case" value={p.case ?? "none"} onChange={(v) => set("case", v)} options={[{ v: "none", l: "Aa" }, { v: "upper", l: "AA" }, { v: "lower", l: "aa" }]} />
      <Choice label="Animation" value={p.anim ?? "pop"} onChange={(v) => set("anim", v)} options={ANIMS.slice(0, 5).map((a) => ({ v: a, l: a }))} />
      <Choice value={p.anim ?? "pop"} onChange={(v) => set("anim", v)} options={ANIMS.slice(5, 10).map((a) => ({ v: a, l: a }))} />
      <Choice value={p.anim ?? "pop"} onChange={(v) => set("anim", v)} options={ANIMS.slice(10, 14).map((a) => ({ v: a, l: a }))} />
      <Choice value={p.anim ?? "pop"} onChange={(v) => set("anim", v)} options={ANIMS.slice(14).map((a) => ({ v: a, l: a }))} />
      <Slider label="Word delay" value={Number(p.stagger ?? 0)} min={0} max={150} step={5} unit=" ms" onChange={(v) => set("stagger", v)} />
      <Choice label="Reveal" value={p.reveal ?? "all"} onChange={(v) => set("reveal", v)} options={[{ v: "all", l: "Whole line" }, { v: "progressive", l: "As spoken" }, { v: "one", l: "One word" }]} />
      <Slider label="Words per caption" value={Number(p.maxWords ?? 5)} min={1} max={10} step={1} onChange={(v) => set("maxWords", v)} />
      <Slider label="Outline" value={Number(p.outline ?? 0)} min={0} max={0.015} step={0.001} onChange={(v) => set("outline", v)} />
      <Slider label="Shadow" value={Number(p.shadow ?? 0)} min={0} max={0.012} step={0.001} onChange={(v) => set("shadow", v)} />
      <Slider label="3D depth" value={Number(p.depth ?? 0)} min={0} max={0.02} step={0.001} onChange={(v) => set("depth", v)} />
      {Number(p.depth) > 0 && <Swatches label="Depth color" value={p.depthColor} onChange={(v) => set("depthColor", v)} />}
      <Slider label="Glow" value={Number(p.glow ?? 0)} min={0} max={0.03} step={0.001} onChange={(v) => set("glow", v)} />
      {Number(p.glow) > 0 && <Swatches label="Glow color" value={p.glowColor} onChange={(v) => set("glowColor", v)} />}
      <Toggle label="Big keyword" value={!!emph} onChange={(on) => set("emph", on ? { pick: "longest", size: 1.8 } : null)} />
      {emph && <>
        <Choice label="Layout" value={p.layout === "stack" ? "stack" : "flow"} onChange={(v) => set("layout", v)} options={[{ v: "flow", l: "In line" }, { v: "stack", l: "Own line" }]} />
        <Slider label="Keyword size" value={Number(emph.size ?? 1.8)} min={1} max={3} step={0.05} unit="×" onChange={(v) => set("emph", { ...emph, size: v })} />
        <Swatches label="Keyword color" allowNone value={emph.color} onChange={(v) => set("emph", { ...emph, color: v })} />
        <div className="row"><label>Keyword font</label><select value={emph.font ?? ""} onChange={(e: any) => set("emph", { ...emph, font: e.target.value || undefined })}><option value="">same</option>{lib.fonts.map((f) => <option key={f}>{f}</option>)}</select></div>
      </>}
      <Toggle label="Highlight spoken word" value={!!active} onChange={(on) => set("active", on ? { color: "#FFE14D", scale: 1.1 } : null)} />
      {active && <>
        <Swatches label="Highlight color" allowNone value={active.color} onChange={(v) => set("active", { ...active, color: v })} />
        <Swatches label="Highlight box" allowNone value={active.box} onChange={(v) => set("active", { ...active, box: v })} />
        <Slider label="Highlight scale" value={Number(active.scale ?? 1)} min={1} max={1.4} step={0.02} unit="×" onChange={(v) => set("active", { ...active, scale: v })} />
      </>}
      <Toggle label="Background strip" value={!!p.box} onChange={(on) => set("box", on ? { color: "#F6EEDC", pad: 0.22, rotate: [-3, 2] } : null)} />
      {p.box && <Swatches label="Strip color" value={(p.box as any).color} onChange={(v) => set("box", { ...(p.box as any), color: v })} />}
      <div className="btns">
        <button className="primary" onClick={async () => {
          const saved = await api<Preset>("/captions/presets", { method: "POST", body: JSON.stringify(p) });
          onSaved(saved);
        }}>{p.id ? "Save changes" : "Save as my preset"}</button>
        {!base.builtin && <button onClick={async () => { await api(`/captions/presets/${base.id}`, { method: "DELETE" }); onSaved(base); }}>Delete</button>}
      </div>
    </div>
  );
}

/** The animated-captions page: preset library + apply. */
export function PresetLibraryTool() {
  const t = useTool("styled_captions");
  const [lib, setLib] = useState<Lib | null>(null);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<"all" | "mine" | "fav">("all");
  const [family, setFamily] = useState("All");
  const [sel, setSel] = useState<string>("headline");
  const [editing, setEditing] = useState<Preset | null>(null);
  const [position, setPosition] = useState<"bottom" | "middle" | "top" | "preset">("preset");
  const [chunks, setChunks] = useState<number | null>(null);
  const counter = useTool("caption_chunks");
  // text editing: words fixed by hand, and (when editing a placed overlay) the clip being replaced
  const wordsTool = useTool("words");
  const [words, setWords] = useState<Word[] | null>(null);
  const [srt, setSrt] = useState<Srt | null>(null);
  const audioTool = useTool("export_audio");
  const [replace, setReplace] = useState<{ path: string; start: number } | null>(null);
  const [note, setNote] = useState("");
  const [emoji, setEmoji] = useState<boolean>(() => localStorage.getItem("cp.capEmoji") === "1");
  const [sfx, setSfx] = useState<string>(() => localStorage.getItem("cp.capSfx") || "");
  const [translateTo, setTranslateTo] = useState<string>(() => localStorage.getItem("cp.capTranslate") || "");
  const loadWords = async () => {
    setReplace(null); setNote("");
    const r: any = await wordsTool.analyze({ ...srtParams(srt), translateTo: translateTo || undefined });
    if (r) setWords(r.words);
  };
  const editSelected = async () => {
    setNote("");
    try {
      const seq = await activeSequence();
      const items = await selectedItems(seq);
      let path = "", start = 0;
      for (const it of items) {
        const ci = await clipInfo(it as any, "video", 0, 0);
        if (ci.mediaPath && /captions-.*\.mov$/i.test(ci.mediaPath)) { path = ci.mediaPath; start = ci.start; break; }
      }
      if (!path) { setNote("Select a CutPilot caption clip on the timeline first."); return; }
      const proj: any = await runJob("caption_project", { path });
      setSel(proj.preset); setWords(proj.words); setReplace({ path, start });
      if (proj.position) setPosition(proj.position);
      setNote("Editing the selected captions: fix the text or pick another preset, then Apply to replace them.");
    } catch (e: any) { setNote(String(e?.message ?? e)); }
  };
  const load = () => api<Lib>("/captions/presets").then((l) => { setLib(l); setErr(""); }).catch((e) => setErr(String(e.message)));
  useEffect(() => { load(); }, []);
  useEffect(() => { // count chunks for the selected preset (transcript is cached after the first run)
    if (!lib) return;
    counter.analyze({ preset: sel, ...srtParams(srt), ...(words ? { words } : {}) }).then((r: any) => r && setChunks(r.chunks));
  }, [sel, !!lib, srt]);

  const families = useMemo(() => ["All", ...new Set((lib?.presets ?? []).filter((p) => p.builtin).map((p) => p.family))], [lib]);
  const shown = (lib?.presets ?? []).filter((p) =>
    (tab === "all" ? p.builtin : tab === "mine" ? !p.builtin : p.favorite) && (family === "All" || tab !== "all" || p.family === family));
  const selected = lib?.presets.find((p) => p.id === sel);

  if (err) return <div className="card"><p className="err">{err}</p><button onClick={load}>Retry</button></div>;
  if (!lib) return <p className="muted">Loading presets…</p>;
  if (editing) return <Editor base={editing} lib={lib} onClose={() => setEditing(null)} onSaved={(p) => { setEditing(null); load(); setSel(p.id); setTab("mine"); }} />;

  return (
    <div className="plib">
      <div className="plib-head">
        <h2 style={{ margin: 0, flex: 1 }}>Preset library</h2>
        <div className="tabs">
          {([["all", "Public"], ["mine", "Mine"], ["fav", "Favorites"]] as const).map(([k, l]) =>
            <div key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</div>)}
        </div>
      </div>
      {tab === "all" && (
        <div className="chips">
          {families.map((f) => <div key={f} className={`chip ${family === f ? "on" : ""}`} onClick={() => setFamily(f)}>{f}</div>)}
        </div>
      )}
      <div className="plib-grid">
        {shown.length ? (
          <Rows items={shown} cols={3} render={(p: Preset) => (
            <Card p={p} lib={lib} selected={sel === p.id} onSelect={() => setSel(p.id)}
              onFav={async () => { await api("/captions/favorite", { method: "POST", body: JSON.stringify({ id: p.id, on: !p.favorite }) }); load(); }}
              onEdit={() => setEditing(p)} />
          )} />
        ) : <p className="muted">{tab === "mine" ? "Customize any preset with ✎ to save your own." : "Star presets to find them here."}</p>}
      </div>
      {!replace && <SrtSource srt={srt} onChange={(v) => { setSrt(v); setWords(null); }} exportAudio={() => audioTool.analyze({})} />}
      {audioTool.state.error && <p className="err">{audioTool.state.error}</p>}
      {words && (
        <div className="card" style={{ marginTop: 6 }}>
          <div style={{ display: "flex", flexDirection: "row", alignItems: "center" }}>
            <b style={{ flex: 1 }}>Caption text {replace ? "(selected clip)" : ""}</b>
            <span className="link" onClick={() => { setWords(null); setReplace(null); setNote(""); }}>Discard edits</span>
          </div>
          <p className="muted" style={{ margin: "2px 0 6px" }}>Click a line and fix any word; timing is kept.</p>
          <TranscriptEditor words={words} onChange={setWords} />
        </div>
      )}
      <div className="plib-foot">
        {(note || wordsTool.state.error || wordsTool.state.busy) && <p className={wordsTool.state.error ? "err" : "muted"} style={{ margin: "0 0 6px" }}>
          {wordsTool.state.error || (wordsTool.state.busy ? "Transcribing…" : note)}</p>}
        {!words && <div style={{ display: "flex", flexDirection: "row", marginBottom: 6 }}>
          <button onClick={loadWords} disabled={wordsTool.state.busy}>✎ Edit text first</button>
          <button onClick={editSelected} style={{ marginLeft: 6 }}>Edit selected captions</button>
        </div>}
        {t.state.busy && <div className="progress"><div style={{ width: `${Math.round(t.state.progress * 100)}%` }} /></div>}
        {(t.state.message || t.state.error) && <p className={t.state.error ? "err" : t.state.busy ? "muted" : "ok"} style={{ margin: "0 0 6px" }}>{t.state.error || t.state.message}</p>}
        <div style={{ display: "flex", flexDirection: "row", alignItems: "center", marginBottom: 6 }}>
          <Toggle label="Emojis" value={emoji} onChange={(v: boolean) => { setEmoji(v); localStorage.setItem("cp.capEmoji", v ? "1" : "0"); }} />
          <select value={sfx} onChange={(e: any) => { setSfx(e.target.value); localStorage.setItem("cp.capSfx", e.target.value); }} style={{ marginLeft: 8 }}>
            <option value="">No sound</option>
            {["pop", "bubble", "click", "whoosh", "swoosh-fast", "swipe", "snap", "tick"].map((n) => <option key={n} value={n}>Sound: {n}</option>)}
          </select>
          <select value={translateTo} onChange={(e: any) => { setTranslateTo(e.target.value); localStorage.setItem("cp.capTranslate", e.target.value); setWords(null); }}
            style={{ marginLeft: 8, flex: 1, minWidth: 0 }}>
            {TRANSLATE_LANGS.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}
          </select>
        </div>
        <div style={{ display: "flex", flexDirection: "row", alignItems: "center" }}>
          <select value={position} onChange={(e: any) => setPosition(e.target.value)} style={{ marginRight: 6 }}>
            <option value="preset">Position: preset</option><option value="top">Top</option><option value="middle">Middle</option><option value="bottom">Bottom</option>
          </select>
          {t.state.busy
            ? <button style={{ flex: 1 }} onClick={t.cancel}>Cancel</button>
            : <div className="cta" style={{ flex: 1 }} onClick={async () => {
              if (!selected) return;
              const r: any = await t.analyze({ preset: sel, position: position === "preset" ? undefined : position,
                ...srtParams(srt), ...(words ? { words } : {}), emoji, sfx: sfx || undefined, translateTo: translateTo || undefined });
              if (!r) return;
              const target = replace;
              await t.apply(async (seq) => {
                if (target) { // take the old overlay out where it was, then put the new one in
                  const vCount = await seq.getVideoTrackCount();
                  for (let v = 0; v < vCount; v++) {
                    const items = await trackItems(seq, "video", v);
                    const old: any[] = [];
                    for (const it of items) {
                      const ci = await clipInfo(it as any, "video", v, 0);
                      if (ci.mediaPath === target.path && Math.abs(ci.start - target.start) < 0.05) old.push(it);
                    }
                    if (old.length) await removeItems(seq, old, "CutPilot: replace captions");
                  }
                }
                const at = await placeFile(seq, r.overlay, r.start, { kind: "video" });
                if (r.sfxWav) await placeFile(seq, r.sfxWav, r.start, { kind: "audio" });
                setReplace(null); setWords(null); setNote("");
                return `${r.count} captions ${target ? "replaced" : "placed"} on V${at.videoTrack + 1}.`;
              });
            }}>{`Apply ${selected ? `“${selected.name}”` : "preset"}${chunks != null ? ` to ${chunks} chunks` : ""}`}</div>}
        </div>
      </div>
    </div>
  );
}
