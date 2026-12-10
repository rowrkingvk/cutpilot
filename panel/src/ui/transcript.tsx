// Transcript text editor: fix misheard words before captions are rendered (or re-rendered).
import React, { useMemo } from "react";
import { log } from "../lib/engine";

export type Word = { text: string; start: number; end: number; track?: number };

const tc = (t: number) => {
  const m = Math.floor(t / 60), s = t - m * 60;
  return `${m}:${s.toFixed(1).padStart(4, "0")}`;
};

/** Group words into editable lines: a new line after a pause, a sentence end, or 7 words. */
export function toLines(words: Word[]): Word[][] {
  const lines: Word[][] = [];
  let cur: Word[] = [];
  for (const w of words) {
    if (cur.length && (cur.length >= 7 || w.start - cur[cur.length - 1].end > 0.6 || /[.!?]$/.test(cur[cur.length - 1].text))) {
      lines.push(cur);
      cur = [];
    }
    cur.push(w);
  }
  if (cur.length) lines.push(cur);
  return lines;
}

/** New words for an edited line: same count keeps each word's timing, otherwise timing is spread evenly. */
export function retime(line: Word[], text: string): Word[] {
  const toks = text.split(/\s+/).map((t) => t.trim()).filter(Boolean);
  if (!line.length) return [];
  if (toks.length === line.length) return line.map((w, i) => ({ ...w, text: toks[i] }));
  const a = line[0].start, b = line[line.length - 1].end, n = Math.max(1, toks.length);
  const step = (b - a) / n;
  return toks.map((t, i) => ({ text: t, start: a + i * step, end: a + (i + 1) * step - 0.01, track: line[0].track }));
}

export function TranscriptEditor({ words, onChange }: { words: Word[]; onChange: (w: Word[]) => void }) {
  const lines = useMemo(() => toLines(words), [words]);
  const edit = (li: number, text: string) => {
    const next = lines.map((l, i) => (i === li ? retime(l, text) : l));
    onChange(next.flat());
  };
  return (
    <div className="list" style={{ maxHeight: 260, overflowY: "auto" }}>
      {lines.map((l, i) => (
        <div key={`${i}-${l[0]?.start}`} className="li" style={{ display: "flex", flexDirection: "row", alignItems: "center" }}>
          <span className="tag" style={{ minWidth: 44 }}>{tc(l[0].start)}</span>
          <input type="text" style={{ flex: 1 }} defaultValue={l.map((w) => w.text).join(" ")}
            onBlur={(e: any) => { if (e.target.value !== l.map((w) => w.text).join(" ")) edit(i, e.target.value); }} />
        </div>
      ))}
    </div>
  );
}

// ---- Captions from an SRT written elsewhere (e.g. Gemini for Tenglish) ----

export type Srt = { name: string; text: string; count: number; offset: number };

export const GEMINI_PROMPT =
  "Transcribe this audio as an SRT subtitle file in Tenglish: Telugu words written in English letters the way " +
  "people type them on WhatsApp, English words in normal English spelling. Do not translate. Accurate timestamps " +
  "that match the audio exactly, starting from 00:00:00,000 at the start of the file. Short cues: at most about " +
  "3 seconds or 7 words each. Reply with only the SRT.";

/** The SRT the user loaded, as job params (nothing when none is loaded). */
export const srtParams = (srt: Srt | null) => (srt ? { srtText: srt.text, srtOffset: srt.offset } : {});

async function copy(text: string) {
  try { await (navigator as any).clipboard.setContent({ "text/plain": text }); return true; } catch { /* */ }
  try { await (navigator as any).clipboard.writeText(text); return true; } catch { return false; }
}

export function SrtSource({ srt, onChange, exportAudio }: {
  srt: Srt | null; onChange: (s: Srt | null) => void;
  /** runs the export_audio job; resolves to {path} or null */
  exportAudio: () => Promise<any>;
}) {
  const [msg, setMsg] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [open, setOpen] = React.useState(false);
  const pick = async () => {
    setMsg("Choose an SRT file…");
    try {
      const { localFileSystem } = require("uxp").storage;
      const f = await localFileSystem.getFileForOpening({ types: ["srt", "vtt", "txt"] });
      if (!f) { setMsg(""); return; }
      const text: string = await f.read();
      const count = (text.match(/-->/g) || []).length;
      if (!count) { setMsg(`${f.name} has no captions in it (no "00:00:01,000 --> 00:00:02,000" lines).`); return; }
      setMsg("");
      onChange({ name: f.name, text, count, offset: 0 });
    } catch (e: any) {
      setMsg(`Couldn't open the file: ${e?.message ?? e}`);
      Promise.resolve(log("panel-errors", { tool: "srt-pick", error: String(e?.message ?? e), stack: String(e?.stack ?? "") })).catch(() => {});
    }
  };
  const doExport = async () => {
    setBusy(true); setMsg("Exporting the sequence audio…");
    const r = await exportAudio();
    setBusy(false);
    if (!r) { setMsg(""); return; }
    const copied = await copy(GEMINI_PROMPT);
    const path = String(r.path).replace(/^\\\\\?\\/, "");
    setMsg(`Saved ${path}. Upload it to Gemini${copied ? " and paste the prompt (copied to the clipboard)" : ""}; save its answer as a .srt file, then Use SRT file.`);
  };
  if (!srt && !open) return (
    <div className="srt-fold" onClick={() => setOpen(true)}>📄 Captions from an SRT file (e.g. Gemini for Tenglish) ▸</div>
  );
  return (
    <div className="card" style={{ padding: 10, marginBottom: 10 }}>
      <div style={{ fontWeight: 600, marginBottom: 4, display: "flex", flexDirection: "row" }}>
        <span style={{ flex: 1 }}>Captions from an SRT file</span>
        {!srt && <span className="link" onClick={() => setOpen(false)}>Hide</span>}
      </div>
      {srt ? <>
        <p className="muted" style={{ margin: "0 0 6px" }}>
          Using <b>{srt.name}</b> ({srt.count} lines) instead of transcribing. <span className="link" onClick={() => onChange(null)}>Clear</span>
        </p>
        <label className="muted" style={{ display: "flex", gap: 6, alignItems: "center" }}>Shift timing (s)
          <input type="number" step={0.1} value={srt.offset} style={{ width: 70 }}
            onChange={(e: any) => onChange({ ...srt, offset: Number(e.target.value) || 0 })} /></label>
      </> : <p className="muted" style={{ margin: "0 0 6px" }}>
        For Tenglish or anything local AI mishears: export the audio, let Gemini write the SRT, then use it here.
      </p>}
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <span className="link" onClick={busy ? undefined : doExport}>{busy ? "Exporting…" : "⬇ Export audio for Gemini"}</span>
        <span className="link" onClick={() => copy(GEMINI_PROMPT).then((ok) => setMsg(ok ? "Gemini prompt copied." : GEMINI_PROMPT))}>Copy prompt</span>
        <span className="link" onClick={pick}>📄 {srt ? "Use another SRT…" : "Use SRT file…"}</span>
      </div>
      {msg && <p className="muted" style={{ marginBottom: 0, userSelect: "text" }}>{msg}</p>}
    </div>
  );
}
