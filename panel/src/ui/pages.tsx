import { CAPTION_LANGS } from "./tools";
import { Rows, FlipFrames } from "./presets";
import { useEffect, useRef, useState } from "react";
import { Card, Status, RunState, Grid2 } from "./common";
import { health, getSettings, saveSettings, library, runJob, ENGINE } from "../lib/engine";
import { activeSequence, playhead, selectedItems, readSequence } from "../ppro/api";
import { placeFile, applyVideoEffect, videoEffects, videoTransitions, addTransitionToItems, addCrossDissolves } from "../ppro/edit";
import { runDiagnostics, runMotionDiag, runMogrtDiag, runTranscriptDiag } from "../ppro/diag";

function useRunner() {
  const [state, setState] = useState<RunState>({ busy: false, progress: 0, message: "", error: null });
  const run = async (fn: () => Promise<string>) => {
    setState({ busy: true, progress: 0.3, message: "Working…", error: null });
    try { setState({ busy: false, progress: 1, message: await fn(), error: null }); }
    catch (e: any) { setState({ busy: false, progress: 0, message: "", error: String(e?.message ?? e) }); }
  };
  return { state, run };
}

// ---------------------------------------------------------------- Library
type Gfx = { id: string; name: string; group: string; dur: number; fields: Record<string, string> };

function GraphicCard({ g, on, onPick }: { g: Gfx; on: boolean; onPick: () => void }) {
  const [hover, setHover] = useState(false);
  return (
    <div className={`pcard ${on ? "on" : ""}`} onClick={onPick} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
      <FlipFrames src={(k) => `${ENGINE}/graphics/preview/${g.id}/${k}.jpg`} frames={36} still={26} play={hover} />
      <div className="pname">{g.name}</div>
    </div>
  );
}

export function LibraryPage() {
  const [lib, setLib] = useState<any>(null);
  const [fx, setFx] = useState<{ name: string; match: string }[]>([]);
  const [trs, setTrs] = useState<{ name: string; match: string }[]>([]);
  const [gfx, setGfx] = useState<Gfx[]>([]);
  const [pick, setPick] = useState<Gfx | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [dur, setDur] = useState(4);
  const [q, setQ] = useState("");
  const [tq, setTq] = useState("");
  const [tdur, setTdur] = useState(0.5);
  const [mq, setMq] = useState("");
  const [mcat, setMcat] = useState<"music" | "sound">("music");
  const [mres, setMres] = useState<any[] | null>(null);
  const [mbusy, setMbusy] = useState(false);
  const [err, setErr] = useState("");
  const r = useRunner();
  useEffect(() => {
    library().then(setLib).catch((e) => setErr(String(e.message)));
    videoEffects().then(setFx).catch(() => setFx([]));
    videoTransitions().then(setTrs).catch(() => setTrs([]));
    fetch(`${ENGINE}/graphics`).then((x) => x.json()).then(setGfx).catch(() => setGfx([]));
  }, []);
  const atPlayhead = (path: string, kind?: "audio" | "video") => r.run(async () => {
    const seq = await activeSequence();
    const t = await playhead(seq);
    await placeFile(seq, path, t, { kind });
    return `Added at ${t.toFixed(2)} s.`;
  });
  const searchMusic = async () => {
    setMbusy(true); setMres(null);
    try { setMres(((await runJob("music_search", { q: mq, category: mcat })) as any).results); }
    catch (e: any) { setErr(String(e?.message ?? e)); }
    setMbusy(false);
  };
  const addMusic = (m: any) => r.run(async () => {
    const seq = await activeSequence();
    const t = await playhead(seq);
    const res: any = await runJob("music_get", m);
    await placeFile(seq, res.path, t, { kind: "audio" });
    return `“${m.title}” added at ${t.toFixed(2)} s. Credit saved to CutPilot Media\\music-credits.txt.`;
  });
  const placeGraphic = () => pick && r.run(async () => {
    const seq = await activeSequence();
    const info = await readSequence(seq);
    const t = await playhead(seq);
    const res: any = await runJob("graphic", { template: pick.id, fields, duration: dur,
      seq: { width: info.width, height: info.height, fps: info.fps } });
    const at = await placeFile(seq, res.overlay, t, { kind: "video" });
    return `${pick.name} added at ${t.toFixed(2)} s on V${at.videoTrack + 1}.`;
  });
  const shown = fx.filter((f) => !q || f.name.toLowerCase().includes(q.toLowerCase())).slice(0, 60);
  const tshown = trs.filter((f) => !tq || f.name.toLowerCase().includes(tq.toLowerCase())).slice(0, 60);
  const groups: Record<string, any[]> = {};
  for (const s of lib?.sfx ?? []) (groups[s.group || "Other"] ??= []).push(s);
  return (
    <>
      {err && <p className="err">{err}</p>}
      <Status state={r.state} />
      <Card title="Animated graphics" hint="Made by CutPilot. Pick one, edit the text, and it's placed at the playhead. Hover to preview.">
        <div className="plib-grid">
          <Rows items={gfx} cols={3} render={(g: Gfx) => (
            <GraphicCard g={g} on={pick?.id === g.id} onPick={() => { setPick(g); setFields({ ...g.fields }); setDur(g.dur); }} />
          )} />
        </div>
        {pick && (
          <div style={{ marginTop: 8 }}>
            {Object.keys(pick.fields).map((k) => (
              <div key={k} className="row"><label>{k === "color" ? "Colour" : k}</label>
                <input type="text" value={fields[k] ?? ""} onChange={(e: any) => setFields({ ...fields, [k]: e.target.value })} /></div>
            ))}
            <div className="row"><label>Length (s)</label>
              <input type="number" value={dur} min={1} max={60} step={0.5} onChange={(e: any) => setDur(Number(e.target.value) || pick.dur)} /></div>
            <div className="btns"><button className="primary" onClick={placeGraphic}>Add “{pick.name}” at playhead</button></div>
          </div>
        )}
      </Card>
      <Card title="Sound effects" hint="Made by CutPilot. Click to drop one at the playhead.">
        {Object.entries(groups).map(([g, items]) => (
          <div key={g} style={{ marginBottom: 6 }}>
            <p className="muted" style={{ margin: "4px 0" }}>{g}</p>
            <Grid2>{items.map((s: any) => <button key={s.path} style={{ width: "100%" }} onClick={() => atPlayhead(s.path, "audio")}>{s.name}</button>)}</Grid2>
          </div>
        ))}
      </Card>
      <Card title="Music & sounds search" hint="Free Creative Commons audio (Openverse), fine for monetised videos with credit. Credits are saved for your description.">
        <div style={{ display: "flex", flexDirection: "row", alignItems: "center" }}>
          <input type="text" placeholder={mcat === "music" ? "lofi, epic, happy, cinematic…" : "applause, door, crowd, rain…"} value={mq}
            onChange={(e: any) => setMq(e.target.value)} onKeyDown={(e: any) => e.key === "Enter" && searchMusic()} style={{ flex: 1 }} />
          <div className="chips" style={{ margin: "0 0 0 6px" }}>
            {(["music", "sound"] as const).map((c) => <div key={c} className={`chip ${mcat === c ? "on" : ""}`} onClick={() => setMcat(c)}>{c === "music" ? "Music" : "Sounds"}</div>)}
          </div>
          <button onClick={searchMusic} disabled={mbusy || !mq.trim()} style={{ marginLeft: 6 }}>{mbusy ? "Searching…" : "Search"}</button>
        </div>
        {mres && !mres.length && <p className="muted">Nothing found. Try another word.</p>}
        {mres && mres.length > 0 && <div className="list" style={{ marginTop: 6 }}>
          {mres.map((m) => (
            <div key={m.id} className="li" style={{ display: "flex", flexDirection: "row", alignItems: "center" }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 600, overflow: "hidden", whiteSpace: "nowrap" }}>{m.title}</div>
                <div className="muted" style={{ fontSize: 11 }}>{m.creator} · {m.license} · {Math.floor(m.duration / 60)}:{String(Math.round(m.duration % 60)).padStart(2, "0")}</div>
              </div>
              <span className="link" onClick={() => addMusic(m)}>Add at playhead</span>
            </div>))}
        </div>}
      </Card>
      <Card title="Transitions" hint="Premiere's transitions. Apply to the start of the selected clips, or to every cut in the sequence.">
        <div style={{ display: "flex", flexDirection: "row", alignItems: "center" }}>
          <input type="text" placeholder="Search transitions (dissolve, push, wipe…)" value={tq} onChange={(e: any) => setTq(e.target.value)} style={{ flex: 1 }} />
          <select value={String(tdur)} onChange={(e: any) => setTdur(Number(e.target.value))} style={{ marginLeft: 6 }}>
            {[0.25, 0.5, 0.75, 1, 1.5].map((d) => <option key={d} value={String(d)}>{d}s</option>)}
          </select>
        </div>
        <div className="list" style={{ marginTop: 6 }}>
          {tshown.map((f) => (
            <div key={f.match} className="li" style={{ display: "flex", flexDirection: "row", alignItems: "center" }}>
              <span style={{ flex: 1 }}>{f.name}</span>
              <span className="link" onClick={() => r.run(async () => {
                const seq = await activeSequence();
                const items = await selectedItems(seq);
                if (!items.length) throw new Error("Select clips in the timeline first (the transition goes at their start).");
                const n = await addTransitionToItems(seq, items, f.match, tdur);
                return `${f.name} added to ${n} clip(s).`;
              })}>Selected</span>
              <span className="link" style={{ marginLeft: 10 }} onClick={() => r.run(async () => {
                const seq = await activeSequence();
                const n = await addCrossDissolves(seq, tdur, () => {}, f.match);
                return `${f.name} added at ${n} cut(s).`;
              })}>All cuts</span>
            </div>
          ))}
        </div>
      </Card>
      <Card title="Effects" hint="Premiere's effects. Applies to the clips selected in the timeline.">
        <input type="text" placeholder="Search effects (blur, mosaic, glow…)" value={q} onChange={(e: any) => setQ(e.target.value)} style={{ width: "100%" }} />
        <div className="list" style={{ marginTop: 6 }}>
          {shown.map((f) => (
            <div key={f.match} className="li" style={{ cursor: "pointer" }} onClick={() => r.run(async () => {
              const items = await selectedItems();
              if (!items.length) throw new Error("Select one or more clips in the timeline first.");
              await applyVideoEffect(items.filter((it: any) => it.getComponentChain), f.match);
              return `${f.name} applied to ${items.length} clip(s).`;
            })}>{f.name}</div>
          ))}
        </div>
      </Card>
      {!!lib?.user?.length && (
        <Card title="Your folders">
          <div className="list">{lib.user.map((u: any) => (
            <div key={u.path} className="li" style={{ cursor: "pointer" }} onClick={() => atPlayhead(u.path)}>
              <span className="tag">{u.type}</span>{u.name}</div>))}</div>
        </Card>
      )}
    </>
  );
}

// ---------------------------------------------------------------- Settings
const WHISPER = ["large-v3-turbo", "large-v3", "distil-large-v3", "medium", "small", "base", "tiny"];

export function SettingsPage() {
  const [h, setH] = useState<any>(null);
  const [s, setS] = useState<any>(null);
  const [form, setForm] = useState<any>({});
  const [msg, setMsg] = useState("");
  const load = () => {
    health().then(setH).catch(() => setH(null));
    getSettings().then((x) => { setS(x); setForm({ ...x, pexels_key: "", pixabay_key: "", gemini_key: "", profanity_extra: (x.profanity_extra || []).join(", "), custom_words: (x.custom_words || []).join(", "), library_folders: (x.library_folders || []).join("\n") }); }).catch(() => setS(null));
  };
  useEffect(load, []);
  const save = async () => {
    const patch: any = {
      whisper_model: form.whisper_model, whisper_device: form.whisper_device, language: form.language || null,
      ollama_model: form.ollama_model || "",
      ai_provider: form.ai_provider || "local", transcribe_provider: form.transcribe_provider || "local",
      gemini_model: String(form.gemini_model || "gemini-2.5-flash").trim(),
      wikimedia_contact: String(form.wikimedia_contact || "").trim(),
      profanity_extra: String(form.profanity_extra || "").split(",").map((x: string) => x.trim()).filter(Boolean),
      custom_words: String(form.custom_words || "").split(",").map((x: string) => x.trim()).filter(Boolean),
      library_folders: String(form.library_folders || "").split("\n").map((x: string) => x.trim()).filter(Boolean),
    };
    if (form.pexels_key) patch.pexels_key = form.pexels_key;
    if (form.pixabay_key) patch.pixabay_key = form.pixabay_key;
    if (form.gemini_key) patch.gemini_key = form.gemini_key;
    if ((patch.ai_provider === "gemini" || patch.transcribe_provider === "gemini") && !s.gemini_key && !form.gemini_key) {
      setMsg("Add a Gemini API key to use Gemini."); return;
    }
    await saveSettings(patch);
    setMsg("Saved.");
    load();
  };
  const f = (k: string) => ({ value: form[k] ?? "", onChange: (e: any) => setForm({ ...form, [k]: e.target.value }) });
  if (!h || !s) return (
    <Card title="Engine offline" hint="The CutPilot engine does the audio analysis and AI work on this PC.">
      <p>Start it by running <b>engine\run.ps1</b> (or the “CutPilot Engine” shortcut), then click Retry.</p>
      <div className="btns"><button className="primary" onClick={load}>Retry</button></div>
    </Card>
  );
  return (
    <>
      <Card title="Engine">
        <p><span className="dot" style={{ background: "var(--ok)" }} />Running · v{h.version}</p>
        <p className="muted">Transcription: {h.whisper.model} · {h.whisper.cuda ? "NVIDIA GPU" : "CPU"}{h.whisper.downloaded ? "" : " · model downloads on first use"}</p>
        <p className="muted">AI: {h.ollama.provider === "gemini" ? h.ollama.selected : h.ollama.reachable ? `Ollama · ${h.ollama.selected ?? "no model installed"}` : "Ollama not running"}</p>
      </Card>
      <Card title="Transcription">
        <div className="row"><label>Whisper model</label><select {...f("whisper_model")}>{WHISPER.map((w) => <option key={w}>{w}</option>)}</select></div>
        <div className="row"><label>Device</label><select {...f("whisper_device")}><option value="auto">Auto</option><option value="cuda">GPU</option><option value="cpu">CPU</option></select></div>
        <div className="row"><label>Spoken language</label><select {...f("language")}>
          {CAPTION_LANGS.map((o) => <option key={o.v} value={o.v === "auto" ? "" : o.v}>{o.l}</option>)}</select></div>
        <div className="row"><label>Names & words</label><textarea placeholder="People, places, brands, dishes (comma separated)" {...f("custom_words")} /></div>
        <p className="muted">Used by every tool that listens to speech. Misheard words that sound like these are corrected.</p>
      </Card>
      <Card title="AI services" hint="Everything runs on this PC by default. Gemini is optional and uses your own Google API key.">
        <div className="row"><label>Speech to text</label><select {...f("transcribe_provider")}>
          <option value="local">On this PC (Whisper)</option><option value="gemini">Gemini (more accurate for Tenglish)</option></select></div>
        <div className="row"><label>AI tools</label><select {...f("ai_provider")}>
          <option value="local">On this PC (Ollama)</option><option value="gemini">Gemini</option></select></div>
        <div className="row"><label>Ollama model</label>
          <select {...f("ollama_model")}><option value="">Automatic</option>{h.ollama.models.map((m: string) => <option key={m}>{m}</option>)}</select></div>
        <div className="row"><label>Gemini key {s.gemini_key ? "✓" : ""}</label><input type="password" placeholder={s.gemini_key ? "saved" : "paste key from aistudio.google.com"} {...f("gemini_key")} /></div>
        <div className="row"><label>Gemini model</label><input type="text" {...f("gemini_model")} /></div>
        <p className="muted">With Gemini, your sequence's audio (speech to text) or its transcript (AI tools) is sent to Google under your key and its terms. Results are cached, so the same audio isn't sent twice. The key is stored only on this PC.</p>
      </Card>
      <Card title="Stock footage (B-Roll)" hint="Free keys: pexels.com/api and pixabay.com/api/docs. Stored only on this PC.">
        <div className="row"><label>Pexels key {s.pexels_key ? "✓" : ""}</label><input type="password" placeholder={s.pexels_key ? "saved" : "paste key"} {...f("pexels_key")} /></div>
        <div className="row"><label>Pixabay key {s.pixabay_key ? "✓" : ""}</label><input type="password" placeholder={s.pixabay_key ? "saved" : "paste key"} {...f("pixabay_key")} /></div>
        <div className="row"><label>Wikimedia contact</label><input type="text" placeholder="optional: your email or website" {...f("wikimedia_contact")} /></div>
        <p className="muted">Without a key, B-Roll uses free Creative Commons photos (Openverse). Add a contact to also get Wikimedia Commons videos: their rules ask apps to identify themselves. It's sent only to Wikimedia.</p>
      </Card>
      <Card title="Profanity words" hint="Extra words to treat as swear words (comma separated).">
        <textarea {...f("profanity_extra")} />
      </Card>
      <Card title="Library folders" hint="One folder per line: their audio, video and image files show up in Library.">
        <textarea {...f("library_folders")} />
      </Card>
      <div className="btns"><button className="primary" onClick={save}>Save settings</button>{msg && <span className="ok">{msg}</span>}</div>
    </>
  );
}

// ---------------------------------------------------------------- Diagnostics
export function DiagnosticsPage() {
  const [lines, setLines] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true); setLines([]);
    try { await runDiagnostics((l) => setLines((x) => [...x, l])); }
    catch (e: any) { setLines((x) => [...x, "FATAL " + String(e?.message ?? e)]); }
    setBusy(false);
  };
  return (
    <Card title="Diagnostics" hint="Runs every Premiere operation CutPilot uses on a scratch sequence and writes a report to the engine log.">
      <div className="btns">
        <button className="primary" disabled={busy} onClick={go}>Run diagnostics</button>
        <button disabled={busy} onClick={async () => { setBusy(true); setLines([]); try { await runMotionDiag((l) => setLines((x) => [...x, l])); } catch (e: any) { setLines((x) => [...x, "FATAL " + String(e?.message ?? e)]); } setBusy(false); }}>Motion test (active sequence)</button>
        <button disabled={busy} onClick={async () => { setBusy(true); setLines([]); try { await runMogrtDiag((l) => setLines((x) => [...x, l])); } catch (e: any) { setLines((x) => [...x, "FATAL " + String(e?.message ?? e)]); } setBusy(false); }}>Native caption test</button>
        <button disabled={busy} onClick={async () => { setBusy(true); setLines([]); try { await runTranscriptDiag((l) => setLines((x) => [...x, l])); } catch (e: any) { setLines((x) => [...x, "FATAL " + String(e?.message ?? e)]); } setBusy(false); }}>Transcript test</button>
      </div>
      <pre>{lines.join("\n")}</pre>
    </Card>
  );
}
