// Diagnostics: exercises each Premiere API primitive CutPilot relies on, on a scratch sequence,
// and posts the observations to the engine log (logs/diag.jsonl) so behaviour can be verified.
import { ppro, sec, project, transact, trackItems, clipInfo, findItemByPath, importFiles, removeItems } from "./api";
import { rebuild } from "./edit";
import { log } from "../lib/engine";

const TEST_CLIP = "D:\\atc\\assets\\test\\diag-clip.mp4";
const TEST_SRT = "D:\\atc\\assets\\test\\diag.srt";

export async function runDiagnostics(report: (line: string) => void, clipPath = TEST_CLIP): Promise<void> {
  const run = Date.now();
  const out = async (step: string, data: unknown) => {
    report(`${step}: ${JSON.stringify(data)}`.slice(0, 400));
    const r = await log("diag", { run, step, data });
    if (!r) report("  (engine log failed)");
  };
  const tryStep = async (step: string, fn: () => Promise<unknown>) => {
    try { await out(step, await fn()); } catch (e: any) { await out(step, { error: String(e?.message ?? e) }); }
  };
  let p: any;
  try { p = await project(); } catch {
    p = await ppro.Project.createProject("D:\\atc\\test-project\\cutpilot-test.prproj");
    await out("createProject", { ok: !!p });
  }
  const snap = async (seq: any) => {
    const v = await trackItems(seq, "video", 0);
    const a = await trackItems(seq, "audio", 0);
    return {
      v: await Promise.all(v.map((x, i) => clipInfo(x, "video", 0, i))),
      a: await Promise.all(a.map((x, i) => clipInfo(x, "audio", 0, i))),
    };
  };

  await out("start", { project: p.name, path: p.path });
  await tryStep("import", async () => ({ ok: await importFiles([clipPath, TEST_SRT]) }));
  const clip = await findItemByPath(clipPath);
  await out("findItem", { found: !!clip, name: clip?.name });
  if (!clip) return;

  let seq: any = null;
  await tryStep("createSequenceFromMedia", async () => {
    seq = await p.createSequenceFromMedia(`CP Diag ${new Date().toLocaleTimeString()}`, [ppro.ClipProjectItem.cast(clip)]);
    await p.setActiveSequence(seq);
    return { name: seq?.name, timebase: await seq.getTimebase(), size: await seq.getFrameSize() };
  });
  if (!seq) return;
  await tryStep("initial", () => snap(seq));

  const v0 = () => trackItems(seq, "video", 0).then((x) => x[0]);
  const a0 = () => trackItems(seq, "audio", 0).then((x) => x[0]);

  await tryStep("setInPoint(2s) on V", async () => { const it = await v0(); await transact("diag in", () => it.createSetInPointAction(sec(2))); return snap(seq); });
  await tryStep("setStart(1s) on V", async () => { const it = await v0(); await transact("diag start", () => it.createSetStartAction(sec(1))); return snap(seq); });
  await tryStep("setEnd(6s) on V", async () => { const it = await v0(); await transact("diag end", () => it.createSetEndAction(sec(6))); return snap(seq); });
  await tryStep("setOutPoint(8s) on V", async () => { const it = await v0(); await transact("diag out", () => it.createSetOutPointAction(sec(8))); return snap(seq); });
  await tryStep("move(3s) on V", async () => { const it = await v0(); await transact("diag move", () => it.createMoveAction(sec(3))); return snap(seq); });
  await tryStep("clone A offset 25s overwrite", async () => {
    const it = await a0(); const ed = ppro.SequenceEditor.getEditor(seq);
    await transact("diag clone", () => ed.createCloneTrackItemAction(it, sec(25), 0, 0, false, false)); return snap(seq);
  });
  await tryStep("clone V offset 0 track+1", async () => {
    const it = await v0(); const ed = ppro.SequenceEditor.getEditor(seq);
    await transact("diag clone2", () => ed.createCloneTrackItemAction(it, sec(0), 1, 0, false, false));
    const v1 = await trackItems(seq, "video", 1);
    return { v1: await Promise.all(v1.map((x, i) => clipInfo(x, "video", 1, i))), count: await seq.getVideoTrackCount() };
  });
  await tryStep("remove V1 items", async () => {
    const v1 = await trackItems(seq, "video", 1);
    await removeItems(seq, v1, "diag remove");
    return { v1: (await trackItems(seq, "video", 1)).length };
  });
  await tryStep("overwrite projectItem at 40s V0/A0", async () => {
    const ed = ppro.SequenceEditor.getEditor(seq);
    await transact("diag overwrite", () => ed.createOverwriteItemAction(clip, sec(40), 0, 0)); return snap(seq);
  });
  await tryStep("clip in/out then overwrite at 70s", async () => {
    const c = ppro.ClipProjectItem.cast(clip); const ed = ppro.SequenceEditor.getEditor(seq);
    await transact("diag io", () => c.createSetInOutPointsAction(sec(5), sec(9)));
    await transact("diag overwrite2", () => ed.createOverwriteItemAction(clip, sec(70), 0, 0));
    await transact("diag clear io", () => c.createClearInOutPointsAction());
    return snap(seq);
  });
  await tryStep("markers", async () => {
    const m = await ppro.Markers.getMarkers(seq);
    await transact("diag marker", () => m.createAddMarkerAction("CP marker", ppro.Marker.MARKER_TYPE_CHAPTER, sec(2), sec(0), "comment"));
    const all = (m as any).getMarkers ? await (m as any).getMarkers() : null;
    return { count: all ? all.length : "n/a", keys: Object.keys(Object.getPrototypeOf(m)) };
  });
  await tryStep("components V", async () => {
    const it = await v0(); const chain = await it.getComponentChain();
    const comps = [];
    for (let i = 0; i < chain.getComponentCount(); i++) {
      const c = chain.getComponentAtIndex(i);
      const params = [];
      for (let j = 0; j < c.getParamCount(); j++) {
        const pr = c.getParam(j);
        let v: any = null;
        try { v = (await pr.getStartValue() as any)?.value; } catch { /* */ }
        params.push({ j, name: pr.displayName, v: JSON.stringify(v)?.slice(0, 60) });
      }
      comps.push({ name: await c.getDisplayName(), match: await c.getMatchName(), params });
    }
    return comps;
  });
  await tryStep("scale keyframes", async () => {
    const it = await v0(); const chain = await it.getComponentChain();
    let motion: any = null;
    for (let i = 0; i < chain.getComponentCount(); i++) { const c = chain.getComponentAtIndex(i); if ((await c.getMatchName()).includes("Motion")) motion = c; }
    if (!motion) return "no motion";
    let scale: any = null;
    for (let j = 0; j < motion.getParamCount(); j++) if (motion.getParam(j).displayName === "Scale") scale = motion.getParam(j);
    const start = await it.getStartTime();
    const k1 = scale.createKeyframe(100); k1.position = (await it.getInPoint());
    const k2 = scale.createKeyframe(150); k2.position = (await it.getInPoint()).add(sec(1));
    await transact("diag kf", () => [scale.createSetTimeVaryingAction(true), scale.createAddKeyframeAction(k1), scale.createAddKeyframeAction(k2)]);
    const times = scale.getKeyframeListAsTickTimes().map((t: any) => t.seconds);
    const mid = await scale.getValueAtTime((await it.getInPoint()).add(sec(0.5)));
    return { start: start.seconds, times, mid };
  });
  await tryStep("position keyframe", async () => {
    const it = await v0(); const chain = await it.getComponentChain();
    const motion = chain.getComponentAtIndex(1);
    let pos: any = null;
    for (let j = 0; j < motion.getParamCount(); j++) if (motion.getParam(j).displayName === "Position") pos = motion.getParam(j);
    const before = await pos.getStartValue();
    const k = pos.createKeyframe(new (ppro.PointF as any)(0.3, 0.5));
    await transact("diag pos", () => pos.createSetValueAction(k, true));
    return { before: (before as any).value, after: (await pos.getStartValue() as any).value };
  });
  await tryStep("video filter", async () => {
    const it = await v0(); const chain = await it.getComponentChain();
    const names = await ppro.VideoFilterFactory.getMatchNames();
    const some = names.filter((n) => /Lumetri|Mosaic|Black|Blur|Flip|Glo|Tint/i.test(n));
    const comp = await ppro.VideoFilterFactory.createComponent(some.find((n) => /Mosaic/.test(n)) ?? some[0]);
    await transact("diag fx", () => chain.createAppendComponentAction(comp));
    return { count: chain.getComponentCount(), some, total: names.length };
  });
  await tryStep("audio filters", async () => (await ppro.AudioFilterFactory.getDisplayNames()).slice(0, 80));
  await tryStep("audio components", async () => {
    const it = await a0(); const chain = await it.getComponentChain();
    const comps = [];
    for (let i = 0; i < chain.getComponentCount(); i++) {
      const c = chain.getComponentAtIndex(i); const ps = [];
      for (let j = 0; j < c.getParamCount(); j++) ps.push(c.getParam(j).displayName);
      comps.push({ name: await c.getDisplayName(), match: await c.getMatchName(), ps });
    }
    return comps;
  });
  await tryStep("srt insert", async () => {
    const srt = await findItemByPath(TEST_SRT, "diag");
    if (!srt) return "srt item not found";
    const ed = ppro.SequenceEditor.getEditor(seq);
    const res: any = { type: srt.type, before: await seq.getCaptionTrackCount() };
    try { await transact("diag srt ins", () => ed.createInsertProjectItemAction(srt, sec(0), 0, 0, true)); res.insert = await seq.getCaptionTrackCount(); } catch (e: any) { res.insertErr = String(e?.message ?? e); }
    try { await transact("diag srt ins2", () => ed.createInsertProjectItemAction(srt, sec(0), 99, 99, true)); res.insert99 = await seq.getCaptionTrackCount(); } catch (e: any) { res.insert99Err = String(e?.message ?? e); }
    res.v = await seq.getVideoTrackCount();
    for (let t = 0; t < res.v; t++) {
      const items = await trackItems(seq, "video", t);
      res["v" + t] = await Promise.all(items.map((x) => x.getName()));
    }
    return res;
  });
  await tryStep("rebuild (cut 3-5s, 9-12s)", async () => {
    const s2 = await p.createSequenceFromMedia(`CP Rebuild ${Date.now() % 10000}`, [ppro.ClipProjectItem.cast(clip)]);
    await p.setActiveSequence(s2);
    const r = await rebuild(s2, { cuts: [[3, 5], [9, 12]], label: "diag rebuild" });
    return { r, ...(await snap(s2)) };
  });
  await tryStep("clone sequence", async () => {
    const before = (await p.getSequences()).map((s: any) => s.guid.toString());
    await transact("diag seqclone", () => seq.createCloneAction());
    const after = await p.getSequences();
    const n = after.find((s: any) => !before.includes(s.guid.toString()));
    return { newName: n?.name, total: after.length };
  });
  await tryStep("settings", async () => {
    const st = await seq.getSettings();
    const r = await st.getVideoFrameRect();
    return { w: r.width, h: r.height, keys: Object.keys(Object.getPrototypeOf(st)).slice(0, 60) };
  });
  await tryStep("frame size 1080x1920", async () => {
    const st = await seq.getSettings();
    const r = await st.getVideoFrameRect(); r.width = 720; r.height = 1280;
    await st.setVideoFrameRect(r);
    await transact("diag settings", () => seq.createSetSettingsAction(st));
    return await seq.getFrameSize();
  });
  await tryStep("mogrt path", async () => ppro.SequenceEditor.getInstalledMogrtPath());
  await out("done", {});
}

/** Focused test of Motion parameter writes, on the active sequence and on a copy of it. */
export async function runMotionDiag(report: (line: string) => void): Promise<void> {
  const { activeSequence, cloneSequence, findParamRef } = await import("./api");
  const run = Date.now();
  const out = async (step: string, data: unknown) => { report(`${step}: ${JSON.stringify(data)}`.slice(0, 300)); await log("motion", { run, step, data }); };
  const variant = async (label: string, seq: any) => {
    const tries: [string, () => Promise<unknown>][] = [
      ["direct chain[1] Position", async () => {
        const it = (await trackItems(seq, "video", 0))[0]; const chain: any = await it.getComponentChain(); const m = chain.getComponentAtIndex(1);
        let pos: any = null; for (let j = 0; j < m.getParamCount(); j++) if (m.getParam(j).displayName === "Position") pos = m.getParam(j);
        const k = pos.createKeyframe(new (ppro.PointF as any)(0.45, 0.5));
        await transact("motion t1", () => pos.createSetValueAction(k, true));
        return (await pos.getStartValue() as any).value;
      }],
      ["ref Position", async () => {
        const it = (await trackItems(seq, "video", 0))[0]; const ref = await findParamRef(it, "Motion", "Position");
        const k = ref!.param.createKeyframe(new (ppro.PointF as any)(0.46, 0.5));
        await transact("motion t2", () => ref!.param.createSetValueAction(k, true));
        return (await ref!.param.getStartValue() as any).value;
      }],
      ["ref Anchor Point", async () => {
        const it = (await trackItems(seq, "video", 0))[0]; const ref = await findParamRef(it, "Motion", "Anchor Point");
        const k = ref!.param.createKeyframe(new (ppro.PointF as any)(0.5, 0.45));
        await transact("motion t3", () => ref!.param.createSetValueAction(k, true));
        return (await ref!.param.getStartValue() as any).value;
      }],
      ["ref Scale number", async () => {
        const it = (await trackItems(seq, "video", 0))[0]; const ref = await findParamRef(it, "Motion", "Scale");
        const tv = ref!.param.isTimeVarying();
        const k = ref!.param.createKeyframe(105);
        await transact("motion t4", () => ref!.param.createSetValueAction(k, true));
        return { tv, v: (await ref!.param.getStartValue() as any).value };
      }],
      ["two params one transaction", async () => {
        const it = (await trackItems(seq, "video", 0))[0];
        const a = await findParamRef(it, "Motion", "Anchor Point"); const p = await findParamRef(it, "Motion", "Position");
        const acts = [a!.param.createSetValueAction(a!.param.createKeyframe(new (ppro.PointF as any)(0.5, 0.5)), true),
          p!.param.createSetValueAction(p!.param.createKeyframe(new (ppro.PointF as any)(0.5, 0.5)), true)];
        await transact("motion t5", () => acts);
        return "ok";
      }],
      ["scale keyframes", async () => {
        const it = (await trackItems(seq, "video", 0))[0]; let ref = await findParamRef(it, "Motion", "Scale");
        if (!ref!.param.isTimeVarying()) { await transact("motion tv", () => ref!.param.createSetTimeVaryingAction(true)); ref = await findParamRef((await trackItems(seq, "video", 0))[0], "Motion", "Scale"); }
        const k1 = ref!.param.createKeyframe(100); k1.position = sec(1);
        const k2 = ref!.param.createKeyframe(130); k2.position = sec(2);
        await transact("motion kf", () => [ref!.param.createAddKeyframeAction(k1), ref!.param.createAddKeyframeAction(k2)]);
        return ref!.param.getKeyframeListAsTickTimes().map((t: any) => t.seconds);
      }],
    ];
    for (const [name, fn] of tries) {
      try { await out(`${label} / ${name}`, await fn()); } catch (e: any) { await out(`${label} / ${name}`, { error: String(e?.message ?? e), stack: String(e?.stack ?? "").slice(0, 400) }); }
    }
  };
  const seq = await activeSequence();
  await variant("original", seq);
  const copy = await cloneSequence(seq, `${seq.name} - motion test`);
  await variant("copy", copy);
  await out("done", {});
}

/** Native caption probe: insert Premiere/AE MOGRTs into a copy of the active sequence and list what their
 *  component chains expose (looking for MogrtText params), then try setting text. Logs to logs/mogrt.jsonl. */
export async function runMogrtDiag(report: (line: string) => void): Promise<void> {
  const { activeSequence, cloneSequence, project: getProject } = await import("./api");
  const run = Date.now();
  const out = async (step: string, data: unknown) => { report(`${step}: ${JSON.stringify(data)}`.slice(0, 300)); await log("mogrt", { run, step, data }); };
  const tryStep = async (step: string, fn: () => Promise<unknown>) => {
    try { await out(step, await fn()); } catch (e: any) { await out(step, { error: String(e?.message ?? e) }); }
  };
  const dir = (await ppro.SequenceEditor.getInstalledMogrtPath()).replace(/[\\/]+$/, "");
  const files = ["[AE] Sports Package\\Sports Lower Third Center.mogrt"];
  const seq = await cloneSequence(await activeSequence(), "CutPilot mogrt test", true);
  const vt = (await seq.getVideoTrackCount()) - 1;
  const at = async (t0: number) => {
    const its = await trackItems(seq, "video", vt);
    for (let i = 0; i < its.length; i++) { const ci = await clipInfo(its[i], "video", vt, i); if (Math.abs(ci.start - t0) < 0.05) return its[i] as any; }
    return null;
  };
  const dump = async (it: any) => {
    const chain: any = await it.getComponentChain();
    const comps: any[] = []; let textParam: any = null;
    for (let i = 0; i < chain.getComponentCount(); i++) {
      const c = chain.getComponentAtIndex(i); const ps: any[] = [];
      for (let j = 0; j < c.getParamCount(); j++) {
        const pr = c.getParam(j); let v: any = null;
        try { v = await pr.getStartValue(); } catch (e: any) { v = { err: String(e?.message ?? e) }; }
        const val = v?.value ?? v; const isText = val && typeof val.getFontSize === "function";  // MogrtText (comments only have getText)
        if (isText && !textParam) textParam = pr;
        ps.push(isText ? `${pr.displayName}=TEXT:${val.getText()}` : pr.displayName);
      }
      comps.push({ name: c.getDisplayName ? await c.getDisplayName() : (c.displayName ?? c.matchName ?? i), match: c.getMatchName ? await c.getMatchName() : undefined, ps });
    }
    return { comps, textParam };
  };
  let t0 = 1;
  for (const f of files) {
    const path = `${dir}\\${f}`;
    await tryStep(`insert ${f}`, async () => {
      const p = await getProject(); let err: any = null; let n = 0;
      p.lockedAccess(() => { try { n = (ppro.SequenceEditor.getEditor(seq).insertMogrtFromPath(path, sec(t0), vt, 0) as any[])?.length ?? 0; } catch (e) { err = e; } });
      if (err) throw err;
      return { n };
    });
    let tp: any = null;
    for (const wait of [1500, 4000, 8000]) {
      await new Promise((r) => setTimeout(r, wait));
      await tryStep(`chain ${f} +${wait}ms`, async () => { const it = await at(t0); if (!it) return "not found"; const d = await dump(it); tp = d.textParam; return d.comps; });
      if (tp) break;
    }
    await tryStep(`source text ${f}`, async () => {
      const it = await at(t0); if (!it) return "not found";
      const chain: any = await it.getComponentChain();
      for (let i = 0; i < chain.getComponentCount(); i++) {
        const c = chain.getComponentAtIndex(i);
        for (let j = 0; j < c.getParamCount(); j++) {
          const pr = c.getParam(j);
          if (pr.displayName !== "Source Text") continue;
          const res: any = { comp: i, j };
          try { const v: any = await pr.getStartValue(); res.type = typeof v; res.keys = v && Object.keys(v); res.valType = typeof v?.value;
            res.val = typeof v?.value === "string" ? v.value.slice(0, 400) : JSON.stringify(v)?.slice(0, 300);
            res.protoVal = v?.value && Object.getOwnPropertyNames(Object.getPrototypeOf(v.value) || {}).slice(0, 30); } catch (e: any) { res.getErr = String(e?.message ?? e); }
          try { res.tv = pr.isTimeVarying(); } catch { /* */ }
          // a) MogrtText instance
          try { const mt: any = new (ppro as any).MogrtText(); mt.setText("Via MogrtText"); await transact("t a", () => pr.createSetValueAction(pr.createKeyframe(mt), true));
            const v: any = await pr.getStartValue(); res.a = typeof v?.value === "string" ? v.value.slice(0, 120) : (v?.value?.getText?.() ?? JSON.stringify(v)?.slice(0, 120)); } catch (e: any) { res.aErr = String(e?.message ?? e); }
          // b) plain string
          try { await transact("t b", () => pr.createSetValueAction(pr.createKeyframe("Via string"), true));
            const v: any = await pr.getStartValue(); res.b = typeof v?.value === "string" ? v.value.slice(0, 120) : (v?.value?.getText?.() ?? JSON.stringify(v)?.slice(0, 120)); } catch (e: any) { res.bErr = String(e?.message ?? e); }
          return res;
        }
      }
      return "no Source Text";
    });
    if (tp) await tryStep(`set text ${f}`, async () => {
      const res: any = {};
      res.old = {};
      try { const cur: any = await tp.getStartValue(); const old: any = cur?.value ?? cur; res.old.text = old.getText();
        try { res.old.uniform = old.isUniformStyling(); res.old.font = old.getFontName(); res.old.size = old.getFontSize(); } catch (e: any) { res.old.styleErr = String(e?.message ?? e); }
      } catch (e: any) { res.old.err = String(e?.message ?? e); }
      const MT: any = (ppro as any).MogrtText;
      let mt: any = null;
      try { mt = new MT(); } catch (e: any) { res.newErr = String(e?.message ?? e); try { mt = MT(); } catch (e2: any) { res.callErr = String(e2?.message ?? e2); } }
      if (!mt) return res;
      mt.setText("CutPilot native caption");
      try { if (res.old.font) mt.setFontName(res.old.font); if (res.old.size) mt.setFontSize(res.old.size); } catch (e: any) { res.styleErr = String(e?.message ?? e); }
      try { await transact("CutPilot: caption text", () => tp.createSetValueAction(tp.createKeyframe(mt), true)); } catch (e: any) { res.setErr = String(e?.message ?? e); }
      try { const after: any = await tp.getStartValue(); res.after = (after?.value ?? after).getText(); } catch (e: any) { res.afterErr = String(e?.message ?? e); }
      return res;
    });
    t0 += 6;
  }
}

/** Transcript import probe: give a clip a CutPilot transcript (Premiere can then create native captions
 *  from it in the Text panel). Tries the Premiere transcript JSON layout. Logs to logs/mogrt.jsonl. */
export async function runTranscriptDiag(report: (line: string) => void, clipPath = "D:\\atc\\assets\\test\\talk.mp4"): Promise<void> {
  const { importOne, project: getProject } = await import("./api");
  const run = Date.now();
  const out = async (step: string, data: unknown) => { report(`${step}: ${JSON.stringify(data)}`.slice(0, 300)); await log("mogrt", { run, step, data }); };
  const tryStep = async (step: string, fn: () => Promise<unknown>) => {
    try { await out(step, await fn()); } catch (e: any) { await out(step, { error: String(e?.message ?? e) }); }
  };
  const T: any = (ppro as any).Transcript;
  const pi = await importOne(clipPath);
  const clip = ppro.ClipProjectItem.cast(pi);
  await tryStep("before", async () => ({ has: T.hasTranscript(clip), langs: T.querySupportedLanguages().map((l: any) => l.languageCode).join(",") }));
  const words = [["Hello", 0.5, 0.4], ["from", 0.95, 0.3], ["CutPilot", 1.3, 0.6], ["captions.", 1.95, 0.6], ["Second", 3.0, 0.5], ["line", 3.55, 0.4], ["here.", 4.0, 0.5]] as const;
  const seg = (ws: readonly (readonly [string, number, number])[]) => ({
    start: ws[0][1], duration: ws[ws.length - 1][1] + ws[ws.length - 1][2] - ws[0][1], speaker: "6a9a1f2e-0000-4000-8000-000000000001", language: "en-us",
    words: ws.map(([text, start, duration], i) => ({ text, start, duration, confidence: 1, eos: i === ws.length - 1, tags: [], type: "word" })),
  });
  const doc = { language: "en-us", segments: [seg(words.slice(0, 4)), seg(words.slice(4))], speakers: [{ id: "6a9a1f2e-0000-4000-8000-000000000001", name: "Speaker 1" }] };
  await tryStep("import", async () => {
    const segs = T.importFromJSON(JSON.stringify(doc));
    if (!segs) return "importFromJSON returned nothing";
    const p = await getProject(); let err: any = null;
    p.lockedAccess(() => { try { p.executeTransaction((ca: any) => ca.addAction(T.createImportTextSegmentsAction(segs, clip)), "CutPilot: transcript"); } catch (e) { err = e; } });
    if (err) throw err;
    return { has: T.hasTranscript(clip) };
  });
}
