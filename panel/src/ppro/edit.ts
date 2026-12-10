// Timeline edit engine: turns engine results into Premiere edits.
import type { Sequence } from "@adobe/premierepro";
import { log } from "../lib/engine";
import { readSequence,
  ppro, sec, project, transact, trackItems, clipInfo, removeItems, findParamRef, AnyItem, TrackKind,
  importOne, findItemByPath, setFrameSize, cloneSequence, liveSequence, showSequence,
} from "./api";

export type Range = [number, number];

/** Keyframe values come back as a number or as { value: number }. */
export function numValue(v: any): number {
  for (let k = 0; k < 3 && v && typeof v === "object" && "value" in v; k++) v = v.value;
  return Number(v);
}
type Progress = (frac: number, msg?: string) => void;
const EPS = 1e-4;

export function normalize(rs: Range[]): Range[] {
  const s = rs.filter(([a, b]) => b - a > EPS).map(([a, b]) => [a, b] as Range).sort((x, y) => x[0] - y[0]);
  const out: Range[] = [];
  for (const [a, b] of s) {
    if (out.length && a <= out[out.length - 1][1] + EPS) out[out.length - 1][1] = Math.max(out[out.length - 1][1], b);
    else out.push([a, b]);
  }
  return out;
}
export function intersect(a: Range[], b: Range[]): Range[] {
  const A = normalize(a), B = normalize(b), out: Range[] = [];
  let i = 0, j = 0;
  while (i < A.length && j < B.length) {
    const lo = Math.max(A[i][0], B[j][0]), hi = Math.min(A[i][1], B[j][1]);
    if (hi - lo > EPS) out.push([lo, hi]);
    if (A[i][1] < B[j][1]) i++; else j++;
  }
  return out;
}
export function subtract(a: Range[], b: Range[]): Range[] {
  const A = normalize(a);
  if (!A.length) return [];
  const lo = A[0][0], hi = A[A.length - 1][1];
  const inv: Range[] = [];
  let t = lo;
  for (const [x, y] of normalize(b)) { if (x > t) inv.push([t, Math.min(x, hi)]); t = Math.max(t, y); }
  if (t < hi) inv.push([t, hi]);
  return intersect(A, inv);
}
/** Where time t lands after rippling out `cuts`. */
export function mapTime(t: number, cuts: Range[]): number {
  let shift = 0;
  for (const [a, b] of cuts) {
    if (t >= b) shift += b - a;
    else if (t > a) { shift += t - a; break; } else break;
  }
  return t - shift;
}

export type RebuildPlan = {
  /** Ranges removed from every track and closed up (ripple). */
  cuts?: Range[];
  /** Per-track ranges to keep, key "video:1" / "audio:0". Everything else on that track is removed (no ripple). */
  keep?: Record<string, Range[]>;
  /** Optional different cut list for video tracks (same lengths as `cuts`, shifted): J-cuts / L-cuts. */
  videoCuts?: Range[];
  label: string;
};

type Piece = { a: number; b: number; finalStart: number };
type Work = { key: string; kind: TrackKind; track: number; index: number; start: number; end: number; inP: number; speed: number; pieces: Piece[] };

/** Clip timing with as few script objects as possible (Premiere caps live script objects). */
export async function itemTimes(it: AnyItem) {
  return {
    start: (await it.getStartTime()).seconds, end: (await it.getEndTime()).seconds,
    inPoint: (await it.getInPoint()).seconds, outPoint: (await it.getOutPoint()).seconds,
    speed: (await it.getSpeed().catch(() => 1)) || 1,
  };
}

/**
 * Rebuild clips on `seq` according to the plan. Strategy (keeps effects and keyframes):
 *   1. park every affected clip far to the right (they become the last clips on their track, in order),
 *   2. for each kept piece: trim the parked clip to the piece, clone it to its final position,
 *   3. delete the parked originals.
 * Premiere invalidates script objects when too many are alive, so clips are always fetched by index right
 * before use and nothing scans whole tracks inside the loop.
 */
export async function rebuild(seq: Sequence, plan: RebuildPlan, progress: Progress = () => {}): Promise<{ pieces: number; removed: number }> {
  const audioCuts = normalize(plan.cuts ?? []);
  const videoCuts = plan.videoCuts ? normalize(plan.videoCuts) : audioCuts;
  const keep = plan.keep ?? {};
  const work: Work[] = [];
  let duration = 0;
  for (const kind of ["video", "audio"] as TrackKind[]) {
    const count = kind === "video" ? await seq.getVideoTrackCount() : await seq.getAudioTrackCount();
    for (let t = 0; t < count; t++) {
      const key = `${kind}:${t}`;
      const cuts = kind === "video" ? videoCuts : audioCuts;
      const n = (await trackItems(seq, kind, t)).length;
      for (let i = 0; i < n; i++) {
        const ci = await itemTimes((await trackItems(seq, kind, t))[i]);
        duration = Math.max(duration, ci.end);
        if (!cuts.length && !keep[key]) continue; // track untouched
        let pieces: Range[] = [[ci.start, ci.end]];
        if (keep[key]) pieces = intersect(pieces, keep[key]);
        if (cuts.length) pieces = subtract(pieces, cuts);
        const unchanged = pieces.length === 1 && Math.abs(pieces[0][0] - ci.start) < EPS && Math.abs(pieces[0][1] - ci.end) < EPS
          && Math.abs(mapTime(ci.start, cuts) - ci.start) < EPS;
        if (unchanged) continue;
        work.push({
          key, kind, track: t, index: i, start: ci.start, end: ci.end, inP: ci.inPoint, speed: ci.speed,
          pieces: pieces.filter(([x, y]) => y - x > 1 / 120).map(([x, y]) => ({ a: x, b: y, finalStart: mapTime(x, cuts) })),
        });
      }
    }
  }
  if (!work.length) return { pieces: 0, removed: 0 };
  const P = Math.ceil(duration) + 600; // parking offset (s)
  const guid = seq.guid.toString();
  let live: Sequence = seq;
  const refresh = async () => { try { live = await liveSequence(guid); } catch { /* keep */ } };

  progress(0.02, "Preparing clips…");
  // Park later clips first: indices of the clips not moved yet stay valid, nothing overlaps.
  const byStartDesc = [...work].sort((x, y) => y.start - x.start);
  for (const w of byStartDesc) {
    const it = (await trackItems(live, w.kind, w.track))[w.index];
    await transact(`${plan.label}: park`, () => it.createMoveAction(sec(P)));
  }
  // Parked clips are now the last `parkedCount` clips of their track, ordered by original start.
  const parkedCount = new Map<string, number>();
  const rank = new Map<Work, number>();
  for (const w of [...work].sort((x, y) => x.start - y.start)) {
    rank.set(w, parkedCount.get(w.key) ?? 0);
    parkedCount.set(w.key, (parkedCount.get(w.key) ?? 0) + 1);
  }
  const parked = async (w: Work): Promise<AnyItem> => {
    const items = await trackItems(live, w.kind, w.track);
    const it = items[items.length - parkedCount.get(w.key)! + rank.get(w)!];
    if (!it) throw new Error(`Lost track of a clip on ${w.kind} track ${w.track + 1}`);
    return it;
  };

  // Fallback when Premiere refuses a trim or clone: overwrite the piece from the clip's project item. Video
  // pieces also bring their audio onto the same-numbered audio track; it is the same content the audio pass places.
  const placeFromMedia = async (w: Work, pc: Piece, srcIn: number, srcOut: number) => {
    const vCount = await live.getVideoTrackCount(), aCount = await live.getAudioTrackCount();
    const v = w.kind === "video" ? w.track : Math.min(w.track, vCount - 1);
    const a = w.kind === "audio" ? w.track : Math.min(w.track, aCount - 1);
    const pi = await (await parked(w)).getProjectItem();
    const clip = ppro.ClipProjectItem.cast(pi);
    await transact(`${plan.label}: range`, () => clip.createSetInOutPointsAction(sec(srcIn), sec(srcOut)));
    try {
      const ed = ppro.SequenceEditor.getEditor(live);
      await transact(`${plan.label}: place`, () => ed.createOverwriteItemAction(pi, sec(pc.finalStart), v, a));
    } finally {
      await transact(`${plan.label}: range`, () => clip.createClearInOutPointsAction()).catch(() => null);
    }
  };

  const total = work.reduce((n, w) => n + w.pieces.length, 0);
  let done = 0;
  for (const w of work) {
    for (const pc of w.pieces) {
      const srcIn = w.inP + (pc.a - w.start) * w.speed;
      const srcOut = w.inP + (pc.b - w.start) * w.speed;
      let step = "";
      for (let attempt = 0; ; attempt++) {
        try {
          // out first: pieces ascend, so the new in may lie beyond the current out (repeating is harmless)
          step = "trim out"; { const it = await parked(w); await transact(`${plan.label}: trim`, () => it.createSetOutPointAction(sec(srcOut))); }
          step = "trim in"; { const it = await parked(w); await transact(`${plan.label}: trim`, () => it.createSetInPointAction(sec(srcIn))); }
          const offset = ppro.TickTime.createWithSeconds(pc.finalStart - (pc.a + P));
          const editor = ppro.SequenceEditor.getEditor(live);
          step = "clone"; { const it = await parked(w); await transact(`${plan.label}: place`, () => editor.createCloneTrackItemAction(it, offset, 0, 0, false, false)); }
          break;
        } catch (e: any) {
          const msg = String(e?.message ?? e);
          log("rebuild-debug", { step, attempt, kind: w.kind, track: w.track, piece: [pc.a, pc.b], err: msg });
          if (attempt < 8 && /no longer valid/i.test(msg)) {
            await new Promise((r) => setTimeout(r, Math.min(2000, 250 * (attempt + 1))));
            await refresh();
            continue;
          }
          // fallback: place the piece from the clip's media (also retried: Premiere may still be settling)
          let err2: any = null;
          for (let k = 0; k < 4; k++) {
            try { await placeFromMedia(w, pc, srcIn, srcOut); err2 = null; break; } catch (e2: any) {
              err2 = e2;
              log("rebuild-debug", { step: "fallback place", attempt: k, kind: w.kind, track: w.track, piece: [pc.a, pc.b], err: String(e2?.message ?? e2) });
              await new Promise((r) => setTimeout(r, 400 * (k + 1)));
              await refresh();
            }
          }
          if (!err2) break;
          throw new Error(`${String(err2?.message ?? err2)} (step “${step}”, ${w.kind} ${w.track + 1} piece ${pc.a.toFixed(2)}–${pc.b.toFixed(2)} s)`);
        }
      }
      done++;
      if (done % 4 === 0) progress(0.05 + 0.9 * (done / total), `Rebuilding ${done}/${total}…`);
    }
  }
  progress(0.96, "Cleaning up…");
  await refresh();
  for (const [key] of parkedCount) {
    const [kind, t] = key.split(":");
    for (let attempt = 0; ; attempt++) {
      try {
        // everything still in the parking area goes, whatever happened to the order of the track's items
        const items = await trackItems(live, kind as TrackKind, Number(t));
        const left: AnyItem[] = [];
        for (const it of items) if ((await it.getStartTime()).seconds >= P - 1) left.push(it);
        if (left.length) await removeItems(live, left, `${plan.label}: clean up`);
        break;
      } catch (e: any) {
        log("rebuild-debug", { step: "clean up", attempt, key, err: String(e?.message ?? e) });
        if (attempt >= 4) throw e;
        await refresh();
        await new Promise((r) => setTimeout(r, 250 * (attempt + 1)));
      }
    }
  }
  progress(1, "Done");
  return { pieces: total, removed: work.length };
}

/** Make a working copy of the active sequence and apply a rebuild to it. */
export async function rebuildCopy(seq: Sequence, suffix: string, plan: RebuildPlan, progress?: Progress, open = true,
  fullName?: string): Promise<Sequence> {
  // edit the copy while it is NOT open in a timeline: no redraws invalidating script objects mid-run
  const copy = await cloneSequence(seq, fullName ?? `${seq.name} - ${suffix}`, false);
  const guid = copy.guid.toString();
  await rebuild(copy, plan, progress);
  const done = await liveSequence(guid);
  if (open) await showSequence(done);
  return done;
}

// ---------------- Motion keyframes (zoom / angles / reframe)
// Script objects (items, params) go stale after every transaction, so each step re-fetches them.

export type Move = { start: number; end: number; scale: number; x: number; y: number; ease: "smooth" | "cut" };

async function itemAt(seq: Sequence, track: number, index: number): Promise<AnyItem> {
  const it = (await trackItems(seq, "video", track))[index];
  if (!it) throw new Error(`Clip ${index + 1} on V${track + 1} disappeared`);
  return it;
}

async function paramAt(seq: Sequence, track: number, index: number, name: string): Promise<any> {
  const ref = await findParamRef(await itemAt(seq, track, index), "Motion", name);
  if (!ref) throw new Error(`No Motion > ${name} on clip ${index + 1}`);
  return ref.param;
}

async function setStatic(seq: Sequence, track: number, index: number, values: Record<string, any>) {
  // Looking up a second param invalidates the first one (verified), so: look up, act, repeat.
  for (const [name, v] of Object.entries(values)) {
    for (let attempt = 0; ; attempt++) {
      try {
        const live = await liveSequence(seq.guid.toString()).catch(() => seq);
        const prm = await paramAt(live, track, index, name);
        if (prm.isTimeVarying()) break;
        await transact(`CutPilot: ${name}`, () => prm.createSetValueAction(prm.createKeyframe(v), true));
        break;
      } catch (e: any) {
        if (attempt >= 5 || !stale(e)) throw e;
        await sleep(200 * (attempt + 1));
      }
    }
  }
}

async function addKeys(seq: Sequence, track: number, index: number, name: string, keys: { t: number; v: any }[], hold: boolean, label: string) {
  if (!keys.length) return;
  let step = "lookup";
  try {
    let prm = await paramAt(seq, track, index, name);
    if (!prm.isTimeVarying()) {
      step = "time-varying";
      await transact(`${label}: animate`, () => prm.createSetTimeVaryingAction(true));
      prm = await paramAt(seq, track, index, name);
    }
    // one transaction per keyframe, with a fresh param each time (matches the verified pattern)
    for (let i = 0; i < keys.length; i++) {
      step = `keyframe ${i + 1}/${keys.length}`;
      const p2 = await paramAt(seq, track, index, name);
      const k = p2.createKeyframe(keys[i].v);
      k.position = ppro.TickTime.createWithSeconds(keys[i].t);
      await transact(label, () => p2.createAddKeyframeAction(k));
    }
    if (hold) {
      for (let i = 0; i < keys.length; i++) {
        step = `hold ${i + 1}`;
        const p3 = await paramAt(seq, track, index, name);
        await transact(`${label}: hold`, () => p3.createSetInterpolationAtKeyframeAction(ppro.TickTime.createWithSeconds(keys[i].t), ppro.Constants.InterpolationMode.HOLD));
      }
    }
  } catch (e: any) {
    throw new Error(`${e?.message ?? e} (${name}, ${step}, clip ${index + 1})`);
  }
}

/** Punch-in / alternate-framing keyframes on the clips of one video track. */
export async function applyMoves(seq: Sequence, videoTrack: number, moves: Move[], opts: { faceAnchor: boolean }, progress: Progress = () => {}) {
  const infos = [];
  {
    const items = await trackItems(seq, "video", videoTrack);
    for (let i = 0; i < items.length; i++) infos.push(await clipInfo(items[i], "video", videoTrack, i));
  }
  let n = 0;
  for (let i = 0; i < infos.length; i++) {
    const ci = infos[i];
    const mine = moves.filter((m) => m.start < ci.end && m.end > ci.start);
    if (!mine.length) continue;
    const base = numValue((await (await paramAt(seq, videoTrack, i, "Scale")).getStartValue())?.value) || 100;
    if (opts.faceAnchor) {
      const fx = Math.min(0.8, Math.max(0.2, mine[0].x)), fy = Math.min(0.8, Math.max(0.2, mine[0].y));
      await setStatic(seq, videoTrack, i, { "Anchor Point": new (ppro.PointF as any)(fx, fy), Position: new (ppro.PointF as any)(fx, fy) });
    }
    const mt = (t: number) => ci.inPoint + (t - ci.start) * (ci.speed || 1);
    const keys: { t: number; v: number }[] = [{ t: ci.inPoint, v: base }];
    let hold = true;
    for (const m of mine) {
      const a = Math.max(ci.start, m.start), b = Math.min(ci.end, m.end);
      const z = base * m.scale;
      if (m.ease === "smooth") {
        hold = false;
        const ramp = Math.min(0.35, (b - a) / 3);
        keys.push({ t: mt(a), v: base }, { t: mt(a + ramp), v: z }, { t: mt(b - ramp), v: z }, { t: mt(b), v: base });
      } else {
        keys.push({ t: mt(a), v: z }, { t: mt(b), v: base });
      }
    }
    const uniq = keys.filter((k, j) => keys.findIndex((x) => Math.abs(x.t - k.t) < 1e-3) === j).sort((x, y) => x.t - y.t);
    await addKeys(seq, videoTrack, i, "Scale", uniq, hold, "CutPilot: zoom");
    n++;
    progress(n / infos.length, `Animating clip ${n}…`);
  }
  return n;
}

export type ReframeClip = { track: number; index: number; start: number; end: number; scale: number; keys: { t: number; x: number; y: number }[];
  srcW?: number; srcH?: number };

/** A Motion point param's static value as [x, y] (normalised), or null. */
async function pointAt(seq: Sequence, track: number, index: number, name: string): Promise<[number, number] | null> {
  try {
    let v: any = (await (await paramAt(seq, track, index, name)).getStartValue()) as any;
    for (let k = 0; k < 4 && v && !Array.isArray(v) && typeof v === "object" && "value" in v; k++) v = v.value;
    if (Array.isArray(v) && v.length >= 2) return [Number(v[0]), Number(v[1])];
    if (v && typeof v.x === "number") return [v.x, v.y];
  } catch { /* none */ }
  return null;
}

/** Copy the sequence at a new frame size and follow the speaker with Position keyframes. */
/** True when the sequence already has the plan's shape: reframing it again would stack new Position keys on its
 * existing motion (zoom / angle anchors) and can uncover the frame, so callers leave it as it is. */
export async function sameShape(seq: Sequence, plan: { width: number; height: number }): Promise<boolean> {
  const info = await readSequence(seq);
  return Math.abs(info.width / info.height - plan.width / plan.height) < 0.01;
}

export async function reframe(seq: Sequence, plan: { width: number; height: number; aspect: string; clips: ReframeClip[] }, progress: Progress = () => {}) {
  if (await sameShape(seq, plan)) return seq;
  // reframe the copy before it opens in a timeline (open sequences invalidate script objects as they redraw)
  const first = await cloneSequence(seq, `${seq.name} - ${plan.aspect.replace(":", "x")}`, false);
  const guid = first.guid.toString();
  await setFrameSize(first, plan.width, plan.height);
  let copy = await liveSequence(guid);
  let n = 0;
  for (let c of plan.clips) {
    copy = await liveSequence(guid);
    const ci = await clipInfo(await itemAt(copy, c.track, c.index), "video", c.track, c.index);
    const mt = (t: number) => ci.inPoint + (t - ci.start) * (ci.speed || 1);
    // Zoom / Angles move the Anchor Point onto the face; the planned positions assume a centred anchor, so shift
    // them by the anchor's offset (in frame units) or the picture slides and uncovers an edge
    const anchor = await pointAt(copy, c.track, c.index, "Anchor Point");
    const ox = anchor && c.srcW ? (anchor[0] - 0.5) * c.srcW * (c.scale / 100) / plan.width : 0;
    const oy = anchor && c.srcH ? (anchor[1] - 0.5) * c.srcH * (c.scale / 100) / plan.height : 0;
    c = { ...c, keys: c.keys.map((k) => ({ ...k, x: k.x + ox, y: k.y + oy })) };
    await setStatic(copy, c.track, c.index, { Scale: c.scale });
    if (c.keys.length <= 1) {
      await setStatic(copy, c.track, c.index, { Position: new (ppro.PointF as any)(c.keys[0]?.x ?? 0.5, c.keys[0]?.y ?? 0.5) });
    } else {
      await addKeys(copy, c.track, c.index, "Position", c.keys.map((k) => ({ t: mt(k.t), v: new (ppro.PointF as any)(k.x, k.y) })), false, "CutPilot: reframe");
    }
    n++;
    progress(n / plan.clips.length, `Reframing clip ${n}/${plan.clips.length}…`);
  }
  const done = await liveSequence(guid);
  await showSequence(done);
  return done;
}

// ---------------- placing generated media

/** Index of the first video (or audio) track that is empty over [a, b], creating one above if needed. */
export async function freeTrack(seq: Sequence, kind: TrackKind, a: number, b: number, from = 1): Promise<number> {
  const count = kind === "video" ? await seq.getVideoTrackCount() : await seq.getAudioTrackCount();
  for (let t = from; t < count; t++) {
    const items = await trackItems(seq, kind, t);
    let free = true;
    for (const it of items) {
      const s = (await it.getStartTime()).seconds, e = (await it.getEndTime()).seconds;
      if (s < b && e > a) { free = false; break; }
    }
    if (free) return t;
  }
  return count; // a new track gets created on insert
}

/** Put a file on the timeline at `time` on a free track (video files on video, audio files on audio). */
export async function placeFile(seq: Sequence, path: string, time: number, opts: { duration?: number; kind?: TrackKind; videoFrom?: number } = {}) {
  await importOne(path);
  const item = async () => (await findItemByPath(path))!; // fresh object per transaction
  const kind: TrackKind = opts.kind ?? (/\.(wav|mp3|aif|aiff|m4a|flac)$/i.test(path) ? "audio" : "video");
  const dur = opts.duration ?? 0;
  const vCount = await seq.getVideoTrackCount(), aCount = await seq.getAudioTrackCount();
  const v = kind === "video" ? await freeTrack(seq, "video", time, time + (dur || 1), opts.videoFrom ?? 1) : vCount;
  const a = await freeTrack(seq, "audio", time, time + (dur || 1), kind === "audio" ? 1 : aCount);
  if (dur) { const it = await item(); await transact("CutPilot: clip range", () => ppro.ClipProjectItem.cast(it).createSetInOutPointsAction(sec(0), sec(dur))); }
  try {
    const it = await item();
    const ed = ppro.SequenceEditor.getEditor(seq);
    if (v >= vCount || a >= aCount) await transact("CutPilot: add clip", () => ed.createInsertProjectItemAction(it, sec(time), v, a, true));
    else await transact("CutPilot: place clip", () => ed.createOverwriteItemAction(it, sec(time), v, a));
  } finally {
    if (dur) { const it = await item(); await transact("CutPilot: clear range", () => ppro.ClipProjectItem.cast(it).createClearInOutPointsAction()).catch(() => null); }
  }
  return { videoTrack: v, audioTrack: a };
}

/** Apply a built-in video effect (by match name) to clips, in one undo step. */
export async function applyVideoEffect(items: AnyItem[], matchName: string) {
  const acts: any[] = [];
  const keep: any[] = []; // chains/components must stay reachable until the transaction runs
  for (const it of items) {
    const chain: any = await it.getComponentChain();
    if (!chain?.createAppendComponentAction) continue;
    const comp = await ppro.VideoFilterFactory.createComponent(matchName);
    keep.push(it, chain, comp);
    acts.push(chain.createAppendComponentAction(comp));
  }
  if (acts.length) await transact(`CutPilot: ${matchName}`, () => acts);
  void keep;
  return acts.length;
}

export async function videoEffects(): Promise<{ name: string; match: string }[]> {
  const names = await ppro.VideoFilterFactory.getDisplayNames();
  const matches = await ppro.VideoFilterFactory.getMatchNames();
  return matches.map((m, i) => ({ match: m, name: names[i] ?? m })).sort((a, b) => a.name.localeCompare(b.name));
}

export { project };

// ---------------------------------------------------------------- cut transitions (Silences)

/**
 * Shift cut ranges by `d` seconds for the picture only: d > 0 = J-cut (next clip's audio starts before its
 * video), d < 0 = L-cut (previous clip's audio continues over the next video). Cut lengths stay identical so
 * audio and video still line up after rippling. Cuts touching the start or end of `bounds` are not shifted,
 * and each shift is limited so it never crosses into a neighbouring cut.
 */
export function shiftCuts(cuts: Range[], d: number, bounds: [number, number]): Range[] {
  const cs = normalize(cuts);
  return cs.map(([a, b], i) => {
    if (a <= bounds[0] + EPS || b >= bounds[1] - EPS) return [a, b] as Range;
    const prevEnd = i > 0 ? cs[i - 1][1] : bounds[0];
    const nextStart = i + 1 < cs.length ? cs[i + 1][0] : bounds[1];
    const room = d > 0 ? (nextStart - b) / 2 : (a - prevEnd) / 2;
    const s = Math.sign(d) * Math.min(Math.abs(d), Math.max(0, room));
    return [a + s, b + s] as Range;
  });
}

/** Short volume fades in and out on every audio clip (removes clicks at cut points). */
export async function addAudioFades(seq: Sequence, fade: number, progress: Progress = () => {}) {
  const guid = seq.guid.toString();
  const count = await seq.getAudioTrackCount();
  let done = 0;
  for (let t = 0; t < count; t++) {
    const n = (await trackItems(seq, "audio", t)).length;
    for (let i = 0; i < n; i++) {
      const item = (await trackItems(seq, "audio", t))[i];
      if (!item) continue;
      const ci = await itemTimes(item);
      const len = (ci.outPoint - ci.inPoint);
      const f = Math.min(fade, len / 3);
      if (f <= 0.005) continue;
      // hold the whole ref (item + chain + component): the param dies when its parents are collected
      const getRef = async () => findParamRef((await trackItems(await liveSequence(guid), "audio", t))[i], "Volume", "Level");
      let ok = false;
      for (let attempt = 0; attempt < 3 && !ok; attempt++) try {
        let ref = await getRef();
        if (!ref) { log("rebuild-debug", { step: "fade: no Level param", track: t, clip: i }); continue; }
        const v0 = numValue((await ref.param.getStartValue())?.value);
        if (!Number.isFinite(v0)) continue;
        // Premiere's Level is a linear gain (0.178 = 0 dB): fade to silence (0)
        const silent = v0 > 0 ? 0 : v0 - 60;
        ref = await getRef();
        if (ref && !ref.param.isTimeVarying()) { const r0 = ref; await transact("CutPilot: fades", () => r0.param.createSetTimeVaryingAction(true)); }
        const keys = [{ t: ci.inPoint, v: silent }, { t: ci.inPoint + f, v: v0 }, { t: ci.outPoint - f, v: v0 }, { t: ci.outPoint, v: silent }];
        for (const k of keys) {
          const r1 = await getRef();
          if (!r1) break;
          const kf = r1.param.createKeyframe(k.v);
          kf.position = ppro.TickTime.createWithSeconds(k.t);
          await transact("CutPilot: fades", () => r1.param.createAddKeyframeAction(kf));
        }
        ok = true;
      } catch (e: any) {
        log("rebuild-debug", { step: "fade", attempt, track: t, clip: i, err: String(e?.message ?? e) });
        await new Promise((r) => setTimeout(r, 250 * (attempt + 1)));
      }
      if (!ok) continue;
      done++;
      if (done % 3 === 0) progress(0.5, `Fading audio clip ${done}…`);
    }
  }
  return done;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const stale = (e: any) => /no longer valid|invalid|not valid/i.test(String(e?.message ?? e));

/**
 * Run `work` on each cut point; the ones Premiere refuses (stale script objects) are retried with growing
 * back-off, then in up to two later passes after a longer pause, when Premiere has settled.
 */
async function eachCut(cuts: { t: number; i: number }[], label: string, work: (t: number, i: number) => Promise<boolean>, progress: (n: number) => void) {
  let done = 0;
  let todo = cuts;
  for (let pass = 0; pass < 3 && todo.length; pass++) {
    if (pass > 0) await sleep(1200 * pass);
    const failed: typeof cuts = [];
    for (const c of todo) {
      let ok = false, last: any = null;
      for (let attempt = 0; attempt < 5 && !ok; attempt++) {
        try { if (await work(c.t, c.i)) done++; ok = true; }
        catch (e: any) { last = e; if (!stale(e)) break; await sleep(200 * (attempt + 1)); }
      }
      if (!ok) { failed.push(c); log("rebuild-debug", { step: label, pass, track: c.t, cut: c.i, err: String(last?.message ?? last) }); }
      progress(done);
    }
    todo = failed;
  }
  return { done, failed: todo.length };
}

async function cutPoints(seq: Sequence) {
  const out: { t: number; i: number }[] = [];
  const count = await seq.getVideoTrackCount();
  for (let t = 0; t < count; t++) {
    const n = (await trackItems(seq, "video", t)).length;
    for (let i = 1; i < n; i++) out.push({ t, i });
  }
  return out;
}

/** Premiere's video transitions with readable names ("AE.ADBE Cross Dissolve New" -> "Cross Dissolve"). */
export async function videoTransitions(): Promise<{ name: string; match: string }[]> {
  const names = await ppro.TransitionFactory.getVideoTransitionMatchNames();
  const label = (m: string) => m.replace(/^(AE\.)?ADBE\s*/i, "").replace(/\s*(New|CC|2)$/i, "").replace(/([a-z])([A-Z])/g, "$1 $2").trim();
  return names.map((m) => ({ match: m, name: label(m) || m })).sort((a, b) => a.name.localeCompare(b.name));
}

/** Put a transition at the start of each given clip (where it meets the clip before it). */
export async function addTransitionToItems(seq: Sequence, items: AnyItem[], match: string, dur: number) {
  let n = 0;
  for (const it of items) {
    const tr = ppro.TransitionFactory.createVideoTransition(match);
    const opts = new (ppro.AddTransitionOptions as any)();
    opts.setApplyToStart(true);
    opts.setDuration(sec(dur));
    opts.setTransitionAlignment(0.5);
    try { await transact("CutPilot: transition", () => (it as any).createAddVideoTransitionAction(tr, opts)); n++; } catch { /* audio clip, etc. */ }
  }
  return n;
}

/** Cross dissolve (or any transition `match`) between neighbouring clips on the video tracks. */
export async function addCrossDissolves(seq: Sequence, dur: number, progress: Progress = () => {}, matchName?: string) {
  const names = await ppro.TransitionFactory.getVideoTransitionMatchNames();
  const match = matchName ?? names.find((n) => /cross dissolve/i.test(n)) ?? names.find((n) => /dissolve/i.test(n));
  if (!match) throw new Error("Premiere has no Cross Dissolve transition available.");
  const guid = seq.guid.toString();
  const r = await eachCut(await cutPoints(seq), "dissolve", async (t, i) => {
    const items = await trackItems(await liveSequence(guid), "video", t);
    const prev = items[i - 1], it = items[i];
    if (!prev || !it) return false;
    // only where two clips touch
    if (Math.abs((await prev.getEndTime()).seconds - (await it.getStartTime()).seconds) > 0.02) return false;
    const tr = ppro.TransitionFactory.createVideoTransition(match);
    const opts = new (ppro.AddTransitionOptions as any)();
    opts.setApplyToStart(true);
    opts.setDuration(sec(dur));
    opts.setTransitionAlignment(0.5);
    const target = (await trackItems(await liveSequence(guid), "video", t))[i];
    await transact("CutPilot: cross dissolve", () => (target as any).createAddVideoTransitionAction(tr, opts));
    return true;
  }, (n) => { if (n % 3 === 0) progress(0.8, `Adding dissolve ${n}…`); });
  return r.done;
}

/**
 * J-cut / L-cut as rolling edits on the picture after a normal (matched) cut: at every point where two
 * video clips touch, the video cut moves by `d` seconds while the audio cut stays put.
 *   J-cut: picture switches d later (next clip's audio is heard first).
 *   L-cut: picture switches d earlier (previous clip's audio carries over).
 */
export async function rollVideoCuts(seq: Sequence, kind: "j" | "l", d: number, progress: Progress = () => {}) {
  const guid = seq.guid.toString();
  const sign = kind === "j" ? 1 : -1;
  // remember each cut's original trim so a retry after a half-done roll never applies it twice
  const orig = new Map<string, { prevOut: number; nextIn: number; dd: number }>();
  const r = await eachCut(await cutPoints(seq), `roll ${kind}`, async (t, i) => {
    const itemNow = async (k: number) => (await trackItems(await liveSequence(guid), "video", t))[k];
    const items = await trackItems(await liveSequence(guid), "video", t);
    if (!items[i - 1] || !items[i]) return false;
    const prev = await itemTimes(items[i - 1]), next = await itemTimes(items[i]);
    const key = `${t}:${i}`;
    let o = orig.get(key);
    if (!o) {
      if (Math.abs(prev.end - next.start) > 0.02) return false; // only where two clips touch
      const dd = Math.min(d, (prev.end - prev.start) / 3, (next.end - next.start) / 3);
      if (dd < 1 / 60) return false;
      o = { prevOut: prev.outPoint, nextIn: next.inPoint, dd };
      orig.set(key, o);
    }
    const wantIn = o.nextIn + sign * o.dd * (next.speed || 1);
    const wantOut = o.prevOut + sign * o.dd * (prev.speed || 1);
    const headDone = Math.abs(next.inPoint - wantIn) < 0.002;
    const tailDone = Math.abs(prev.outPoint - wantOut) < 0.002;
    const label = kind === "j" ? "CutPilot: J-cut" : "CutPilot: L-cut";
    // J: shorten the next head first, then extend the previous tail into the gap. L: the reverse.
    const head = async () => { if (!headDone) { const it = await itemNow(i); await transact(label, () => it.createSetInPointAction(sec(wantIn))); } };
    const tail = async () => { if (!tailDone) { const it = await itemNow(i - 1); await transact(label, () => it.createSetOutPointAction(sec(wantOut))); } };
    if (kind === "j") { await head(); await tail(); } else { await tail(); await head(); }
    return true;
  }, (n) => { if (n % 3 === 0) progress(0.9, `Rolling cut ${n}…`); });
  return r.done;
}
