import { TranscriptEditor, Word, SrtSource, Srt, srtParams } from "./transcript";
import { useEffect, useRef, useState } from "react";
import { useTool, tc } from "./common";
import { ToolShell, useSections, Section, Radios, Chips, Switch, Num, BigSlider, TwoCol } from "./shell";
import { rebuildCopy, rebuild, applyMoves, reframe, placeFile, normalize, Range, subtract, intersect, addAudioFades, addCrossDissolves, rollVideoCuts, sameShape } from "../ppro/edit";
import { addMarkers, cloneSequence, readSequence, importOne, trackItems, removeItems, ppro, transact, sec, showSequence, liveSequence } from "../ppro/api";
import { runJob, ENGINE } from "../lib/engine";

type Go = { go?: (p: string) => void };

const copyText = async (text: string) => {
  try { await (navigator as any).clipboard.setContent({ "text/plain": text }); return true; } catch { /* */ }
  try { await (navigator as any).clipboard.writeText(text); return true; } catch { return false; }
};

function useTrackCounts() {
  const [info, setInfo] = useState<{ v: number; a: number } | null>(null);
  useEffect(() => { readSequence().then((s) => setInfo({ v: s.videoTracks, a: s.audioTracks })).catch(() => setInfo(null)); }, []);
  return info;
}

/** A clickable list row with a checkbox. */
function CheckRow({ on, onToggle, children }: { on: boolean; onToggle: () => void; children: any }) {
  return (
    <div className="li" onClick={onToggle}>
      <div className={`cbox ${on ? "on" : ""}`}>{on ? "✓" : ""}</div>
      <div style={{ flex: 1 }}>{children}</div>
    </div>
  );
}

// ---------------------------------------------------------------- Silences
const PACING: { v: string; l: string; minSilence: number; padB: number; padA: number; minSpeech: number }[] = [
  { v: "relaxed", l: "Relaxed", minSilence: 1.0, padB: 0.2, padA: 0.3, minSpeech: 0.2 },
  { v: "natural", l: "Natural", minSilence: 0.6, padB: 0.15, padA: 0.2, minSpeech: 0.15 },
  { v: "tight", l: "Tight", minSilence: 0.4, padB: 0.1, padA: 0.15, minSpeech: 0.12 },
  { v: "fast", l: "Fast", minSilence: 0.3, padB: 0.08, padA: 0.1, minSpeech: 0.1 },
  { v: "rapid", l: "Rapid", minSilence: 0.2, padB: 0.05, padA: 0.06, minSpeech: 0.08 },
];

/** Loudness waveform on a dB scale with the threshold line and the silences shaded. */
function DbWave({ peaks, cuts, bounds, threshold }: { peaks: number[]; cuts: [number, number][]; bounds: [number, number]; threshold: number }) {
  const [lo, hi] = bounds;
  const span = Math.max(0.001, hi - lo);
  const ty = Math.min(100, Math.max(0, ((threshold + 60) / 60) * 100));
  return (
    <div className="dbwave">
      <div className="db-axis">{["0dB", "-20dB", "-40dB", "-60dB"].map((l) => <div key={l}>{l}</div>)}</div>
      <div className="db-plot">
        {cuts.map(([a, b], i) => (
          <div key={i} className="db-cut" style={{ left: `${((a - lo) / span) * 100}%`, width: `${((b - a) / span) * 100}%` }} />
        ))}
        {peaks.map((p, i) => (
          <div key={i} className="db-bar" style={{ left: `${(i / peaks.length) * 100}%`, width: `${100 / peaks.length + 0.05}%`, height: `${Math.max(1, p * 100)}%` }} />
        ))}
        <div className="db-thr" style={{ bottom: `${ty}%` }} />
      </div>
    </div>
  );
}

export function SilencesTool({ go }: Go) {
  const t = useTool("silences");
  const s = useSections();
  const [auto, setAuto] = useState(true);
  const [thr, setThr] = useState(-35);
  const [pace, setPace] = useState("natural");
  const [minSilence, setMin] = useState(0.6);
  const [minSpeech, setMinSpeech] = useState(0.15);
  const [padB, setPadB] = useState(0.15);
  const [padA, setPadA] = useState(0.2);
  const [mode, setMode] = useState<"remove" | "keep" | "mute" | "spaces">("remove");
  const [trans, setTrans] = useState<"none" | "jcut" | "lcut" | "overlap" | "power">("none");
  const [transMs, setTransMs] = useState(200);
  const [onSettings, setOnSettings] = useState(false);
  const r = t.result as any;
  const timer = useRef<any>(null);
  const params = () => ({ ...s.params(), threshold: auto ? "auto" : thr, minSilence, minSpeech, padBefore: padB, padAfter: padA });
  // live re-analysis while on the settings step (audio analysis is cached, so this is quick)
  useEffect(() => {
    if (!onSettings) return;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => t.analyze(params()), 450);
  }, [onSettings, auto, thr, minSilence, minSpeech, padB, padA]);
  useEffect(() => { if (r && auto) setThr(Math.round(r.threshold)); }, [r?.threshold]);
  const usePace = (v: string) => {
    const p = PACING.find((x) => x.v === v)!;
    setPace(v); setMin(p.minSilence); setPadB(p.padB); setPadA(p.padA); setMinSpeech(p.minSpeech);
  };
  const labels = { remove: "Cut and delete silences", keep: "Mark silences", mute: "Mute silences", spaces: "Remove silences but keep spaces" };
  const cta = !r ? { label: "Detect silences", onClick: () => t.analyze(params()) } : {
    label: labels[mode], disabled: !r.count, onClick: () => t.apply(async (seq, info, rep) => {
      const cuts: Range[] = r.cuts;
      if (mode === "keep") {
        await addMarkers(seq, cuts.map(([a, b]) => ({ time: a, duration: b - a, name: "Silence" })));
        return `Added ${cuts.length} markers.`;
      }
      if (mode === "remove") {
        const d = transMs / 1000;
        void info;
        const copy = await rebuildCopy(seq, "no silences", { cuts, label: "CutPilot Silences" }, rep, false);
        let extra = "";
        if (trans === "overlap") extra = ` with ${await addCrossDissolves(copy, d, rep)} cross dissolves`;
        if (trans === "power") extra = ` with fades on ${await addAudioFades(copy, d, rep)} audio clips`;
        if (trans === "jcut" || trans === "lcut") extra = ` with ${await rollVideoCuts(copy, trans === "jcut" ? "j" : "l", d, rep)} ${trans === "jcut" ? "J" : "L"}-cuts`;
        await showSequence(copy);
        return `Created “${copy.name}” (${r.removed.toFixed(1)} s removed${extra}).`;
      }
      const keep: Record<string, Range[]> = {};
      const rest = subtract([[0, info.duration + 1]], cuts);
      for (let a = 0; a < info.audioTracks; a++) keep[`audio:${a}`] = rest;
      if (mode === "spaces") for (let v = 0; v < info.videoTracks; v++) keep[`video:${v}`] = rest;
      const copy = await rebuildCopy(seq, mode === "mute" ? "muted silences" : "spaced", { keep, label: "CutPilot Silences" }, rep);
      return `Created “${copy.name}”.`;
    }),
  };
  return (
    <ToolShell icon="✂" title="Silences" go={go} sections={s} state={t.state} onCancel={t.cancel} cta={cta}
      overview={r ? { ranges: r.cuts, bounds: r.bounds } : null}>
      <Probe onShow={() => setOnSettings(true)} onHide={() => setOnSettings(false)} />
      <div className="preview-box">
        {r ? <DbWave peaks={r.peaks} cuts={r.cuts} bounds={r.bounds} threshold={auto ? r.threshold : thr} />
          : <div className="muted" style={{ padding: 30, textAlign: "center" }}>{t.state.busy ? "Analyzing audio…" : "Waveform appears here"}</div>}
        <div className="legend">
          <span><span className="lg cut" /> Silences</span><span><span className="lg thr" /> Noise threshold</span>
          {r && <span className="muted">{r.count} silences · {r.removed.toFixed(1)} s of {r.duration.toFixed(1)} s</span>}
        </div>
      </div>
      <TwoCol
        left={<>
          <BigSlider label="Noise threshold" value={auto && r ? Math.round(r.threshold) : thr} min={-70} max={-10} step={1} unit="dB" left="🔈" right="🔊"
            onChange={(v) => { setAuto(false); setThr(v); }} />
          <Switch label="Calculate automatically" value={auto} onChange={setAuto} />
          <Section title="Pacing">
            <Chips value={pace} options={PACING.map((p) => ({ v: p.v, l: p.l }))} onChange={usePace} />
          </Section>
          <div style={{ display: "flex", flexDirection: "row" }}>
            <div style={{ flex: 1, marginRight: 6 }}><Num label="Remove silences longer than" value={Math.round(minSilence * 1000)} step={50} min={100} max={5000} unit="ms" onChange={(v) => setMin(v / 1000)} /></div>
            <div style={{ flex: 1 }}><Num label="Keep talks longer than" value={Math.round(minSpeech * 1000)} step={10} min={0} max={1000} unit="ms" onChange={(v) => setMinSpeech(v / 1000)} /></div>
          </div>
          <div style={{ display: "flex", flexDirection: "row" }}>
            <div style={{ flex: 1, marginRight: 6 }}><Num label="Margin before" value={Math.round(padB * 1000)} step={10} min={0} max={1000} unit="ms" onChange={(v) => setPadB(v / 1000)} /></div>
            <div style={{ flex: 1 }}><Num label="Margin after" value={Math.round(padA * 1000)} step={10} min={0} max={1000} unit="ms" onChange={(v) => setPadA(v / 1000)} /></div>
          </div>
        </>}
        right={<Section title="Silence management">
          <Radios value={mode} onChange={setMode} options={[
            { v: "remove", l: "Remove silences" }, { v: "keep", l: "Keep silences", d: "Adds a marker on each" },
            { v: "mute", l: "Mute silences" }, { v: "spaces", l: "Remove silences but keep spaces", d: "Leaves gaps on the timeline" },
          ]} />
          {mode === "remove" && <Section title="Transitions">
            <Radios value={trans} onChange={(v) => { setTrans(v); setTransMs(v === "power" ? 60 : v === "overlap" ? 300 : 200); }} options={[
              { v: "none", l: "None" },
              { v: "jcut", l: "J-Cut", d: "Next clip's audio starts before its picture" },
              { v: "lcut", l: "L-Cut", d: "Audio carries on over the next picture" },
              { v: "overlap", l: "Overlap", d: "Cross dissolve between video clips" },
              { v: "power", l: "Constant Power", d: "Short audio fades at every cut" },
            ]} />
            {trans !== "none" && <Num label={trans === "jcut" || trans === "lcut" ? "Offset" : "Duration"} value={transMs} step={trans === "power" ? 10 : 50}
              min={trans === "power" ? 10 : 50} max={trans === "power" ? 500 : 1500} unit="ms" onChange={setTransMs} />}
          </Section>}
        </Section>} />
    </ToolShell>
  );
}

/** Tells the parent when the settings step is showing (ToolShell only renders children there). */
function Probe({ onShow, onHide }: { onShow: () => void; onHide: () => void }) {
  useEffect(() => { onShow(); return onHide; }, []);
  return null;
}

// ---------------------------------------------------------------- Repeat
export function RepeatTool({ go }: Go) {
  const t = useTool("repeats");
  const s = useSections();
  const [sens, setSens] = useState(72);
  const [fillers, setFillers] = useState(true);
  const [useAI, setUseAI] = useState(false);
  const [off, setOff] = useState<Set<number>>(new Set());
  const r = t.result as any;
  const chosen = (): Range[] => {
    if (!r) return [];
    const rs: Range[] = r.retakes.filter((_: any, i: number) => !off.has(i)).map((x: any) => [x.start, x.end]);
    if (fillers) rs.push(...r.fillers.map((f: any) => [f.start - 0.02, f.end + 0.02] as Range));
    return normalize(rs);
  };
  const analyze = () => { setOff(new Set()); t.analyze({ ...s.params(), sensitivity: 144 - sens, fillers, useAI }); };
  const cta = !r ? { label: "Find repeats", onClick: analyze } : {
    label: `Cut ${chosen().length} part${chosen().length === 1 ? "" : "s"}`, disabled: !chosen().length,
    onClick: () => t.apply(async (seq, _i, rep) => {
      const copy = await rebuildCopy(seq, "no repeats", { cuts: chosen(), label: "CutPilot Repeat" }, rep);
      return `Created “${copy.name}”.`;
    }),
  };
  return (
    <ToolShell icon="↻" title="Repeat" go={go} sections={s} state={t.state} onCancel={t.cancel} cta={cta}
      overview={r ? { ranges: chosen(), bounds: s.bounds() } : null}
      intro="Removes bad takes (when you restart a sentence) and filler words like “um”. Keeps the last take.">
      <TwoCol
        left={<>
          <BigSlider label="Sensitivity" value={sens} min={55} max={95} step={1} onChange={setSens} left="Strict" right="Loose" />
          <Switch label="Remove filler words" value={fillers} onChange={setFillers} />
          <Switch label="Double-check with local AI" value={useAI} onChange={setUseAI} />
        </>}
        right={<Section title="Detected" right={r ? <span className="link" onClick={analyze}>Analyze again</span> : null}>
          {!r ? <p className="muted">Click “Find repeats”.</p> : <>
            <p className="muted">{r.retakes.length} bad takes · {r.fillers.length} fillers</p>
            <div className="list">
              {r.retakes.map((x: any, i: number) => (
                <CheckRow key={i} on={!off.has(i)} onToggle={() => { const n = new Set(off); n.has(i) ? n.delete(i) : n.add(i); setOff(n); }}>
                  <span className="tag">{tc(x.start)}</span> <s>{x.text}</s><br /><span className="muted">kept: {x.retake}</span>
                </CheckRow>))}
              {!r.retakes.length && <p className="muted">No repeated takes found.</p>}
            </div>
          </>}
        </Section>} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- Captions (SRT)
/** Whisper language codes; "<code>-Latn" = transcribe in that language, write it in English letters. */
export const CAPTION_LANGS: { v: string; l: string }[] = [
  { v: "auto", l: "Auto-detect" }, { v: "en", l: "English" },
  { v: "te-Latn", l: "Tenglish (Telugu in English letters)" }, { v: "te", l: "Telugu" },
  { v: "hi", l: "Hindi" }, { v: "ta", l: "Tamil" }, { v: "kn", l: "Kannada" }, { v: "ml", l: "Malayalam" },
  { v: "mr", l: "Marathi" }, { v: "bn", l: "Bengali" }, { v: "gu", l: "Gujarati" }, { v: "pa", l: "Punjabi" },
  { v: "ur", l: "Urdu" }, { v: "es", l: "Spanish" }, { v: "fr", l: "French" }, { v: "de", l: "German" },
  { v: "pt", l: "Portuguese" }, { v: "it", l: "Italian" }, { v: "ar", l: "Arabic" }, { v: "ru", l: "Russian" },
  { v: "ja", l: "Japanese" }, { v: "ko", l: "Korean" }, { v: "zh", l: "Chinese" },
];

/** Caption translation targets ("" = keep the spoken language). */
export const TRANSLATE_LANGS = [{ v: "", l: "Don't translate" },
  ...CAPTION_LANGS.filter((o) => o.v !== "auto").map((o) => ({ v: o.v, l: `Translate to ${o.l}` }))];

export function CaptionsTool({ go }: Go) {
  const t = useTool("captions");
  const [lang, setLang] = useState<string>(() => localStorage.getItem("cp.captionLang") || "auto");
  const [isolate, setIsolate] = useState<boolean>(() => localStorage.getItem("cp.isolateVoice") !== "0");
  const [vocab, setVocab] = useState<string>(() => localStorage.getItem("cp.customWords") || "");
  const wordsTool = useTool("words");
  const audioTool = useTool("export_audio");
  const [words, setWords] = useState<Word[] | null>(null);
  const [srt, setSrt] = useState<Srt | null>(null);
  const [translateTo, setTranslateTo] = useState<string>(() => localStorage.getItem("cp.translateTo") || "");
  const s = useSections();
  const [maxChars, setMaxChars] = useState(32);
  const [maxLines, setMaxLines] = useState<"1" | "2">("2");
  const [kase, setCase] = useState<"none" | "upper" | "lower">("none");
  const [strip, setStrip] = useState(false);
  const [censor, setCensor] = useState(false);
  const r = t.result as any;
  const analyze = () => t.analyze({ ...s.params(), maxChars, maxLines: Number(maxLines), case: kase, stripPunct: strip, censor,
    language: lang === "auto" ? undefined : lang, isolateVoice: isolate,
    customWords: srt ? [] : vocab.split(",").map((x) => x.trim()).filter(Boolean), ...srtParams(srt), ...(words ? { words } : {}),
    translateTo: translateTo || undefined });
  const loadWords = async () => {
    const r: any = await wordsTool.analyze({ ...s.params(), language: lang === "auto" ? undefined : lang, isolateVoice: isolate,
      customWords: srt ? [] : vocab.split(",").map((x) => x.trim()).filter(Boolean), ...srtParams(srt),
      translateTo: translateTo || undefined });
    if (r) { setWords(r.words); t.setResult(null); }
  };
  const cta = !r ? { label: "Generate captions", onClick: analyze } : {
    label: `Add ${r.count} captions to project`, onClick: () => t.apply(async (seq) => {
      const item = await importOne(r.srt);
      const ed = ppro.SequenceEditor.getEditor(seq);
      const before = await seq.getCaptionTrackCount();
      try { await transact("CutPilot: captions", () => ed.createInsertProjectItemAction(item, sec(0), 0, 0, true)); } catch { /* */ }
      if ((await seq.getCaptionTrackCount()) > before) return "Captions added to a new caption track.";
      await copyText(r.srt);
      return "Caption file is in the CutPilot bin: drag it onto the timeline to create the caption track.";
    }),
  };
  return (
    <ToolShell icon="CC" title="Captions" go={go} sections={s} state={t.state} onCancel={t.cancel} cta={cta}
      intro="Transcribes on your GPU and creates a caption file in your project.">
      <SrtSource srt={srt} onChange={(v) => { setSrt(v); setWords(null); t.setResult(null); }}
        exportAudio={() => audioTool.analyze({})} />
      {audioTool.state.error && <p className="err">{audioTool.state.error}</p>}
      <TwoCol
        left={<>
          {!srt && <><Section title="Language" sub={lang.endsWith("-Latn") ? "Spoken Telugu, written in English letters" : "Language spoken in the video"}>
            <select value={lang} onChange={(e: any) => { const v = e.target.value; setLang(v); localStorage.setItem("cp.captionLang", v); t.setResult(null); }}>
              {CAPTION_LANGS.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}
            </select>
          </Section>
          <Section title="Names & words in this video" sub="Comma separated: people, places, brands, dishes. Misheard words that sound like these are fixed.">
            <textarea value={vocab} placeholder="e.g. Sunrise Cafe, Alex, Mughalai biryani"
              onChange={(e: any) => { setVocab(e.target.value); localStorage.setItem("cp.customWords", e.target.value); }} />
          </Section>
          <Switch label="Remove background music first" value={isolate}
            onChange={(v: boolean) => { setIsolate(v); localStorage.setItem("cp.isolateVoice", v ? "1" : "0"); t.setResult(null); }} /></>}
          <Section title="Translation" sub="Uses the AI chosen in Settings (on this PC, or Gemini). Timing is kept per caption line.">
            <select value={translateTo} onChange={(e: any) => { setTranslateTo(e.target.value); localStorage.setItem("cp.translateTo", e.target.value); setWords(null); t.setResult(null); }}>
              {TRANSLATE_LANGS.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}
            </select>
          </Section>
          <BigSlider label="Characters per line" value={maxChars} min={12} max={60} step={1} onChange={setMaxChars} />
          <Section title="Lines per caption"><Chips value={maxLines} onChange={setMaxLines} options={[{ v: "1", l: "1 line" }, { v: "2", l: "2 lines" }]} /></Section>
          <Section title="Case"><Radios value={kase} onChange={setCase} options={[{ v: "none", l: "As spoken" }, { v: "upper", l: "UPPERCASE" }, { v: "lower", l: "lowercase" }]} /></Section>
          <Switch label="Remove punctuation" value={strip} onChange={setStrip} />
          <Switch label="Mask swear words" value={censor} onChange={setCensor} />
        </>}
        right={<Section title={words ? "Caption text" : "Preview"} right={words
          ? <span className="link" onClick={() => setWords(null)}>Discard edits</span>
          : r ? <span className="link" onClick={analyze}>Generate again</span> : <span className="link" onClick={loadWords}>{wordsTool.state.busy ? "Transcribing…" : "✎ Edit text first"}</span>}>
          {wordsTool.state.error && <p className="err">{wordsTool.state.error}</p>}
          {words && !r ? <><p className="muted" style={{ marginTop: 0 }}>Fix any word, then Generate captions.</p><TranscriptEditor words={words} onChange={setWords} /></>
          : !r ? <p className="muted">Captions appear here.</p> : <div className="list">{r.cues.slice(0, 200).map((c: any, i: number) => (
            <div key={i} className="li"><span className="tag">{tc(c.start)}</span><div style={{ whiteSpace: "pre-wrap" }}>{c.text}</div></div>))}</div>}
        </Section>} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- Profanity
export function ProfanityTool({ go }: Go) {
  const t = useTool("profanity");
  const s = useSections();
  const [mode, setMode] = useState<"bleep" | "mute">("bleep");
  const [extra, setExtra] = useState("");
  const r = t.result as any;
  const analyze = () => t.analyze({ ...s.params(), mode, extraWords: extra.split(",").map((x) => x.trim()).filter(Boolean) });
  const cta = !r ? { label: "Find swear words", onClick: analyze } : {
    label: mode === "bleep" ? `Bleep ${r.count} word(s)` : `Mute ${r.count} word(s)`, disabled: !r.count,
    onClick: () => t.apply(async (seq, info, rep) => {
      const keep: Record<string, Range[]> = {};
      for (let a = 0; a < info.audioTracks; a++) keep[`audio:${a}`] = subtract([[0, info.duration + 1]], r.ranges);
      const copy = await rebuildCopy(seq, "clean", { keep, label: "CutPilot Profanity" }, rep);
      if (r.bleepWav && mode === "bleep") await placeFile(copy, r.bleepWav, 0, { kind: "audio" });
      return `Created “${copy.name}”.`;
    }),
  };
  return (
    <ToolShell icon="#" title="Profanity Filter" go={go} sections={s} state={t.state} onCancel={t.cancel} cta={cta}
      overview={r ? { ranges: r.ranges, bounds: s.bounds() } : null}>
      <TwoCol
        left={<>
          <Section title="Replace with"><Radios value={mode} onChange={(v) => { setMode(v); t.setResult(null); }} options={[{ v: "bleep", l: "Bleep sound" }, { v: "mute", l: "Silence" }]} /></Section>
          <Section title="Extra words" sub="Comma separated">
            <textarea value={extra} onChange={(e: any) => setExtra(e.target.value)} placeholder="e.g. heck, frick" />
          </Section>
        </>}
        right={<Section title="Found" right={r ? <span className="link" onClick={analyze}>Search again</span> : null}>
          {!r ? <p className="muted">Click “Find swear words”.</p>
            : <div className="list">{r.hits.map((h: any, i: number) => <div key={i} className="li"><span className="tag">{tc(h.start)}</span>{h.text}</div>)}
              {!r.count && <p className="muted">Nothing found.</p>}</div>}
        </Section>} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- Podcast
export function PodcastTool({ go }: Go) {
  const t = useTool("podcast");
  const s = useSections();
  const counts = useTrackCounts();
  const [speakers, setSpeakers] = useState([{ audioTrack: 0, videoTrack: 1 }, { audioTrack: 1, videoTrack: 2 }]);
  const [wide, setWide] = useState<number | null>(0);
  const [keepWide, setKeepWide] = useState(true);
  const [minShot, setMinShot] = useState(2);
  const r = t.result as any;
  const vOpts = Array.from({ length: Math.max(3, counts?.v ?? 3) }, (_, i) => i);
  const aOpts = Array.from({ length: Math.max(2, counts?.a ?? 2) }, (_, i) => i);
  const upd = (i: number, k: "audioTrack" | "videoTrack", v: number) => setSpeakers(speakers.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  const analyze = () => t.analyze({ ...s.params(), tracks: undefined, speakers, wideTrack: wide, minShot });
  const cta = !r ? { label: "Analyze speakers", onClick: analyze } : {
    label: `Cut ${r.count} camera switches`, onClick: () => t.apply(async (seq, _i, rep) => {
      const keep: Record<string, Range[]> = {};
      for (const [track, rs] of Object.entries(r.keep as Record<string, Range[]>)) {
        if (keepWide && wide !== null && Number(track) === wide) continue;
        keep[`video:${track}`] = rs;
      }
      const copy = await rebuildCopy(seq, "multicam", { keep, label: "CutPilot Podcast" }, rep);
      return `Created “${copy.name}”.`;
    }),
  };
  return (
    <ToolShell icon="🎙" title="Podcast" go={go} sections={s} audioTracks={false} state={t.state} onCancel={t.cancel} cta={cta}
      intro="One mic and one camera per person, each camera on its own video track. CutPilot shows whoever is talking.">
      <TwoCol
        left={<>
          <Section title="Speakers" sub="Which mic belongs to which camera">
            {speakers.map((x, i) => (
              <div className="row" key={i}>
                <label>Speaker {i + 1}</label>
                <select value={x.audioTrack} onChange={(e: any) => upd(i, "audioTrack", Number(e.target.value))}>{aOpts.map((a) => <option key={a} value={a}>Mic A{a + 1}</option>)}</select>
                <select value={x.videoTrack} onChange={(e: any) => upd(i, "videoTrack", Number(e.target.value))}>{vOpts.map((v) => <option key={v} value={v}>Cam V{v + 1}</option>)}</select>
              </div>))}
            <div className="btns">
              <span className="link" onClick={() => setSpeakers([...speakers, { audioTrack: speakers.length, videoTrack: speakers.length + 1 }])}>+ Add speaker</span>
              {speakers.length > 2 && <span className="link" onClick={() => setSpeakers(speakers.slice(0, -1))}>− Remove</span>}
            </div>
          </Section>
          <Section title="Wide shot">
            <select value={wide ?? -1} onChange={(e: any) => setWide(Number(e.target.value) < 0 ? null : Number(e.target.value))}>
              <option value={-1}>None</option>{vOpts.map((v) => <option key={v} value={v}>V{v + 1}</option>)}</select>
            {wide !== null && <Switch label="Keep wide shot underneath" value={keepWide} onChange={setKeepWide} />}
          </Section>
          <BigSlider label="Shortest shot" value={minShot} min={0.5} max={6} step={0.25} unit=" s" onChange={setMinShot} />
        </>}
        right={<Section title="Camera switches" right={r ? <span className="link" onClick={analyze}>Analyze again</span> : null}>
          {!r ? <p className="muted">Click “Analyze speakers”.</p> : <div className="list">{r.shots.slice(0, 300).map((x: any, i: number) =>
            <div key={i} className="li"><span className="tag">{tc(x.start)}</span>Cam V{x.videoTrack + 1} · {(x.end - x.start).toFixed(1)} s</div>)}</div>}
        </Section>} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- Angles & Zoom
function useMovesApply(t: ReturnType<typeof useTool>, label: string, onCopy: boolean, face: boolean) {
  const r = t.result as any;
  return () => t.apply(async (seq, _i, rep) => {
    const target = onCopy ? await cloneSequence(seq, `${seq.name} - ${label}`) : seq;
    const n = await applyMoves(target, r.videoTrack, r.moves, { faceAnchor: face }, rep);
    return `Animated ${n} clip(s)${onCopy ? ` in “${target.name}”` : ""}.`;
  });
}

function MovesList({ t, again }: { t: ReturnType<typeof useTool>; again: () => void }) {
  const r = t.result as any;
  return (
    <Section title="Planned" right={r ? <span className="link" onClick={again}>Analyze again</span> : null}>
      {!r ? <p className="muted">Nothing planned yet.</p> : <div className="list">{r.moves.slice(0, 200).map((m: any, i: number) =>
        <div key={i} className="li"><span className="tag">{tc(m.start)}</span>{Math.round(m.scale * 100)}% for {(m.end - m.start).toFixed(1)} s</div>)}</div>}
    </Section>
  );
}

export function AnglesTool({ go }: Go) {
  const t = useTool("angles");
  const s = useSections();
  const [zoom, setZoom] = useState(1.25);
  const [minLen, setMinLen] = useState(4);
  const [onCopy, setOnCopy] = useState(true);
  const [face, setFace] = useState(true);
  const r = t.result as any;
  const analyze = () => t.analyze({ ...s.params(), zoom, minLength: minLen, videoTrack: 0 });
  const apply = useMovesApply(t, "angles", onCopy, face);
  return (
    <ToolShell icon="◫" title="Angles" go={go} sections={s} state={t.state} onCancel={t.cancel}
      cta={!r ? { label: "Plan angles", onClick: analyze } : { label: `Apply ${r.count} angle changes`, onClick: apply, disabled: !r.count }}
      overview={r ? { ranges: r.moves.map((m: any) => [m.start, m.end]), bounds: s.bounds() } : null}
      intro="One camera? CutPilot fakes a second angle by switching between wide and close framing on sentence boundaries.">
      <TwoCol
        left={<>
          <BigSlider label="Close-up zoom" value={zoom} min={1.05} max={1.8} step={0.05} unit="×" onChange={setZoom} />
          <BigSlider label="Shortest angle" value={minLen} min={1} max={12} step={0.5} unit=" s" onChange={setMinLen} />
          <Switch label="Work on a copy of the sequence" value={onCopy} onChange={setOnCopy} />
          <Switch label="Zoom toward the face" value={face} onChange={setFace} />
        </>}
        right={<MovesList t={t} again={analyze} />} />
    </ToolShell>
  );
}

export function ZoomTool({ go }: Go) {
  const t = useTool("zoom");
  const s = useSections();
  const [zoom, setZoom] = useState(1.2);
  const [every, setEvery] = useState(8);
  const [hold, setHold] = useState(1.6);
  const [style, setStyle] = useState<"smooth" | "punch">("smooth");
  const [source, setSource] = useState<"audio" | "ai">("audio");
  const [onCopy, setOnCopy] = useState(true);
  const [face, setFace] = useState(true);
  const r = t.result as any;
  const analyze = () => t.analyze({ ...s.params(), zoom, every, hold, style, source, videoTrack: 0 });
  const apply = useMovesApply(t, "zooms", onCopy, face);
  return (
    <ToolShell icon="⊕" title="Zoom" go={go} sections={s} state={t.state} onCancel={t.cancel}
      cta={!r ? { label: "Find zoom moments", onClick: analyze } : { label: `Add ${r.count} zooms`, onClick: apply, disabled: !r.count }}
      overview={r ? { ranges: r.moves.map((m: any) => [m.start, m.end]), bounds: s.bounds() } : null}
      intro="Adds punch-in zooms on emphasized moments to keep viewers watching.">
      <TwoCol
        left={<>
          <Section title="Zoom style"><Radios value={style} onChange={setStyle} options={[{ v: "smooth", l: "Smooth", d: "Eases in and out" }, { v: "punch", l: "Punch", d: "Instant cut-in" }]} /></Section>
          <Section title="Pick moments by"><Chips value={source} onChange={setSource} options={[{ v: "audio", l: "Loudness" }, { v: "ai", l: "Local AI" }]} /></Section>
          <BigSlider label="Zoom amount" value={zoom} min={1.05} max={1.6} step={0.05} unit="×" onChange={setZoom} />
          <BigSlider label="About one zoom every" value={every} min={3} max={30} step={1} unit=" s" onChange={setEvery} />
          <BigSlider label="Hold" value={hold} min={0.5} max={5} step={0.1} unit=" s" onChange={setHold} />
          <Switch label="Work on a copy of the sequence" value={onCopy} onChange={setOnCopy} />
          <Switch label="Zoom toward the face" value={face} onChange={setFace} />
        </>}
        right={<MovesList t={t} again={analyze} />} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- Chapters
export function ChaptersTool({ go }: Go) {
  const t = useTool("chapters");
  const s = useSections();
  const [minLen, setMinLen] = useState(45);
  const [style, setStyle] = useState<"short" | "descriptive">("short");
  const [chapters, setChapters] = useState<any[]>([]);
  const r = t.result as any;
  useEffect(() => { if (r) setChapters(r.chapters); }, [r]);
  const yt = chapters.map((c) => `${tc(c.time).replace(/\.\d$/, "")} ${c.title}`).join("\n");
  const analyze = () => t.analyze({ ...s.params(), minChapter: minLen, titleStyle: style });
  const cta = !r ? { label: "Find chapters", onClick: analyze } : {
    label: `Add ${chapters.length} chapter markers`, onClick: () => t.apply(async (seq) => {
      await addMarkers(seq, chapters.map((c) => ({ time: c.time, name: c.title, chapter: true })));
      await copyText(yt);
      return "Chapter markers added; YouTube chapters copied to the clipboard.";
    }),
  };
  return (
    <ToolShell icon="≡" title="Chapters" go={go} sections={s} state={t.state} onCancel={t.cancel} cta={cta}
      intro="The local AI reads your transcript and splits it into chapters: markers in Premiere plus YouTube timestamps.">
      <TwoCol
        left={<>
          <BigSlider label="Shortest chapter" value={minLen} min={15} max={300} step={5} unit=" s" onChange={setMinLen} />
          <Section title="Titles"><Radios value={style} onChange={setStyle} options={[{ v: "short", l: "Short", d: "2–5 words" }, { v: "descriptive", l: "Descriptive", d: "A short phrase" }]} /></Section>
        </>}
        right={<Section title="Chapters" right={r ? <span className="link" onClick={() => copyText(yt)}>Copy for YouTube</span> : null}>
          {!r ? <p className="muted">Click “Find chapters”.</p> : chapters.map((c, i) => (
            <div className="row" key={i}><span className="tag">{tc(c.time)}</span>
              <input type="text" style={{ flex: 1 }} value={c.title} onChange={(e: any) => setChapters(chapters.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} /></div>))}
        </Section>} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- Viral
export function ViralTool({ go }: Go) {
  const t = useTool("viral");
  const s = useSections();
  const [count, setCount] = useState(5);
  const [minLen, setMinLen] = useState(20);
  const [maxLen, setMaxLen] = useState(60);
  const [vertical, setVertical] = useState(true);
  const [capPreset, setCapPreset] = useState<string>(() => localStorage.getItem("cp.viralCaptions") ?? "headline");
  const [hookOn, setHookOn] = useState<boolean>(() => localStorage.getItem("cp.viralHook") !== "0");
  const [presets, setPresets] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => { fetch(`${ENGINE}/captions/presets`).then((x) => x.json()).then((l) => setPresets(l.presets.filter((p: any) => p.builtin))).catch(() => {}); }, []);
  const [pick, setPick] = useState<Set<number>>(new Set());
  const r = t.result as any;
  useEffect(() => { if (r) setPick(new Set(r.clips.map((_: any, i: number) => i))); }, [r]);
  const analyze = () => t.analyze({ ...s.params(), count, minLength: minLen, maxLength: Math.max(maxLen, minLen + 5) });
  const cta = !r ? { label: "Find viral clips", onClick: analyze } : {
    label: `Build ${pick.size} clip${pick.size === 1 ? "" : "s"}`, disabled: !pick.size,
    onClick: () => t.apply(async (seq, info, rep) => {
      const made: string[] = [];
      const srcGuid = seq.guid.toString();
      const chosen = r.clips.filter((_: any, i: number) => pick.has(i));
      for (let k = 0; k < chosen.length; k++) {
        const c = chosen[k];
        rep(k / chosen.length, `Building “${c.title}”…`);
        const cuts = subtract([[0, info.duration + 1]], [[c.start, c.end]]);
        const copy = await rebuildCopy(await liveSequence(srcGuid), "", { cuts, label: "CutPilot Viral" }, undefined, false,
          `Clip ${k + 1} - ${c.title}`.slice(0, 80));
        const copyGuid = copy.guid.toString();
        let final: any = copy;
        if (vertical) {
          const snap = await readSequence(await liveSequence(copyGuid));
          const plan = await runJob("reframe", { seq: snap, aspect: "9:16", follow: true });
          final = await reframe(await liveSequence(copyGuid), plan);  // fresh handle: the face pass takes a while
        }
        made.push(final.name);
        if (capPreset || (hookOn && c.hook)) {
          // opening a sequence makes earlier script objects stale: work on a fresh handle each time
          const guid = final.guid.toString();
          const snap = await readSequence(await liveSequence(guid));
          if (capPreset) {
            rep((k + 0.6) / chosen.length, `Captions for “${c.title}”…`);
            const cap: any = await runJob("styled_captions", { seq: snap, preset: capPreset });
            await placeFile(await liveSequence(guid), cap.overlay, cap.start ?? 0, { kind: "video" });
          }
          if (hookOn && c.hook) {
            const g: any = await runJob("graphic", { seq: snap, template: "hook", fields: { text: c.hook }, duration: 3 });
            await placeFile(await liveSequence(guid), g.overlay, 0, { kind: "video" });
          }
        }
      }
      return `Created ${made.length} sequence(s).`;
    }),
  };
  return (
    <ToolShell icon="🔥" title="Viral Clips" go={go} sections={s} state={t.state} onCancel={t.cancel} cta={cta}
      overview={r ? { ranges: r.clips.filter((_: any, i: number) => pick.has(i)).map((c: any) => [c.start, c.end]), bounds: s.bounds() } : null}
      intro="Finds the best self-contained moments for Shorts, Reels and TikTok, and builds a sequence for each.">
      <TwoCol
        left={<>
          <BigSlider label="How many clips" value={count} min={1} max={15} step={1} onChange={setCount} />
          <div style={{ display: "flex", flexDirection: "row" }}>
            <div style={{ flex: 1, marginRight: 6 }}><Num label="Shortest" value={minLen} step={5} min={8} max={90} unit="s" onChange={setMinLen} /></div>
            <div style={{ flex: 1 }}><Num label="Longest" value={maxLen} step={5} min={15} max={180} unit="s" onChange={setMaxLen} /></div>
          </div>
          <Switch label="Also make vertical 9:16" value={vertical} onChange={setVertical} />
          <Section title="Captions on each clip">
            <select value={capPreset} onChange={(e: any) => { setCapPreset(e.target.value); localStorage.setItem("cp.viralCaptions", e.target.value); }}>
              <option value="">No captions</option>
              {presets.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Section>
          <Switch label="Hook title in the first 3 s" value={hookOn} onChange={(v: boolean) => { setHookOn(v); localStorage.setItem("cp.viralHook", v ? "1" : "0"); }} />
        </>}
        right={<Section title="Clips" right={r ? <span className="link" onClick={analyze}>Find again</span> : null}>
          {!r ? <p className="muted">Click “Find viral clips”.</p> : <div className="list">{r.clips.map((c: any, i: number) => (
            <CheckRow key={i} on={pick.has(i)} onToggle={() => { const n = new Set(pick); n.has(i) ? n.delete(i) : n.add(i); setPick(n); }}>
              <b>{c.title}</b> <span className="tag">{c.score}</span> <span className="tag">{tc(c.start)} · {(c.end - c.start).toFixed(0)} s</span>
              <br /><span className="muted">{c.hook || c.text.slice(0, 140)}</span>
            </CheckRow>))}</div>}
        </Section>} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- B-roll
export function BrollTool({ go }: Go) {
  const t = useTool("broll");
  const s = useSections();
  const [provider, setProvider] = useState<"free" | "pexels" | "pixabay">("free");
  const [every, setEvery] = useState(12);
  const [length, setLength] = useState(3.5);
  const r = t.result as any;
  const analyze = () => t.analyze({ ...s.params(), provider, every, length });
  const cta = !r ? { label: "Find B-roll", onClick: analyze } : {
    label: `Place ${r.count} B-roll clips`, disabled: !r.count, onClick: () => t.apply(async (seq, _i, rep) => {
      for (let k = 0; k < r.items.length; k++) {
        const x = r.items[k];
        rep(k / r.items.length, `Placing “${x.query}”…`);
        const at = await placeFile(seq, x.path, x.start, { kind: "video", duration: x.end - x.start });
        // stock audio is not wanted (CutPilot's own B-roll clips have none, so that track may not exist)
        if (at.audioTrack < (await seq.getAudioTrackCount())) {
          const aItems = await trackItems(seq, "audio", at.audioTrack).catch(() => []);
          const stray = [];
          for (const it of aItems) if (Math.abs((await it.getStartTime()).seconds - x.start) < 0.05) stray.push(it);
          await removeItems(seq, stray).catch(() => null);
        }
      }
      return `Placed ${r.items.length} B-roll clips. Licence credits are in “CutPilot Media\\broll-credits.txt” next to your project.`;
    }),
  };
  return (
    <ToolShell icon="▶" title="B-Roll" go={go} sections={s} state={t.state} onCancel={t.cancel} cta={cta}
      overview={r ? { ranges: r.items.map((x: any) => [x.start, x.end]), bounds: s.bounds() } : null}
      intro="The local AI picks what to show, then free stock clips are downloaded and placed above your video. Works without a key (Creative Commons photos and videos, credits saved); Pexels / Pixabay need a free key in Settings.">
      <TwoCol
        left={<>
          <Section title="Stock library"><Chips value={provider} onChange={setProvider} options={[{ v: "free", l: "Free (no key)" }, { v: "pexels", l: "Pexels" }, { v: "pixabay", l: "Pixabay" }]} /></Section>
          <BigSlider label="About one clip every" value={every} min={4} max={60} step={1} unit=" s" onChange={setEvery} />
          <BigSlider label="Clip length" value={length} min={1.5} max={8} step={0.5} unit=" s" onChange={setLength} />
        </>}
        right={<Section title="Clips" right={r ? <span className="link" onClick={analyze}>Find again</span> : null}>
          {!r ? <p className="muted">Click “Find B-roll”.</p> : <div className="list">{r.items.map((x: any, i: number) =>
            <div key={i} className="li"><span className="tag">{tc(x.start)}</span><div><b>{x.query}</b><br /><span className="muted">© {x.credit}</span></div></div>)}</div>}
        </Section>} />
    </ToolShell>
  );
}

// ---------------------------------------------------------------- Resize
export function ResizeTool({ go }: Go) {
  const t = useTool("reframe");
  const [aspect, setAspect] = useState<"9:16" | "1:1" | "4:5" | "16:9">("9:16");
  const [follow, setFollow] = useState(true);
  const [extra, setExtra] = useState(1);
  const r = t.result as any;
  const analyze = () => t.analyze({ aspect, follow, extraZoom: extra });
  const cta = !r ? { label: "Analyze framing", onClick: analyze } : {
    label: `Create ${aspect} sequence`, onClick: () => t.apply(async (seq, _i, rep) => {
      if (await sameShape(seq, r)) return `“${seq.name}” is already ${aspect}: nothing to resize.`;
      return `Created “${(await reframe(seq, r, rep)).name}”.`;
    }),
  };
  const shapes: { v: typeof aspect; w: number; h: number; d: string }[] = [
    { v: "9:16", w: 27, h: 48, d: "Shorts, Reels, TikTok" }, { v: "1:1", w: 40, h: 40, d: "Square feed" },
    { v: "4:5", w: 36, h: 45, d: "Portrait feed" }, { v: "16:9", w: 56, h: 32, d: "YouTube" },
  ];
  return (
    <ToolShell icon="⤢" title="Resize" go={go} state={t.state} onCancel={t.cancel} cta={cta}
      intro="Makes a copy of the sequence in a new shape and keeps the speaker's face in frame.">
      <Section title="Format">
        <div style={{ display: "flex", flexDirection: "row" }}>
          {shapes.map((x) => (
            <div key={x.v} className={`shape ${aspect === x.v ? "on" : ""}`} onClick={() => { setAspect(x.v); t.setResult(null); }}>
              <div className="shape-box" style={{ width: x.w, height: x.h }} />
              <b>{x.v}</b><div className="muted" style={{ fontSize: 10 }}>{x.d}</div>
            </div>))}
        </div>
      </Section>
      <Switch label="Follow the face" value={follow} onChange={setFollow} />
      <BigSlider label="Extra zoom" value={extra} min={1} max={1.6} step={0.05} unit="×" onChange={setExtra} />
      {r && <p className="ok">{r.width}×{r.height} · {r.clips.length} clips analyzed</p>}
    </ToolShell>
  );
}

export { intersect };
