// Thin wrapper around Premiere's UXP API (`premierepro` module).
// Verified behaviour in Premiere 27 (see Diagnostics):
//  - item.createSetIn/OutPoint/Start/EndAction are anchored trims (content stays put in time)
//  - item.createMoveAction(t) moves BY t (relative)
//  - editor.createCloneTrackItemAction(item, offset, vOff, aOff, ...) copies at a relative offset (overwrite)
//  - TrackItemSelection objects are only valid inside createEmptySelection's callback
//  - keyframe positions are in media (source) time; Motion Position is normalized 0..1
import type { premierepro, Project, Sequence, VideoClipTrackItem, AudioClipTrackItem, TickTime, Action, ProjectItem } from "@adobe/premierepro";

export const ppro = require("premierepro") as premierepro;

export type TrackKind = "video" | "audio";
export type AnyItem = VideoClipTrackItem | AudioClipTrackItem;
export type ClipInfo = {
  kind: TrackKind; track: number; index: number; name: string;
  start: number; end: number; inPoint: number; outPoint: number; speed: number;
  mediaPath: string | null; disabled: boolean;
};
export type SequenceInfo = {
  name: string; guid: string; width: number; height: number; fps: number; duration: number;
  inPoint: number; outPoint: number; videoTracks: number; audioTracks: number; clips: ClipInfo[];
};

export const sec = (s: number): TickTime => ppro.TickTime.createWithSeconds(Math.max(0, s));

export async function project(): Promise<Project> {
  const p = await ppro.Project.getActiveProject();
  if (!p) throw new Error("No project is open in Premiere Pro.");
  return p;
}

export async function activeSequence(): Promise<Sequence> {
  const p = await project();
  const s = await p.getActiveSequence();
  if (!s) throw new Error("Open a sequence in the timeline first.");
  return s;
}

/** Synchronous transaction on a known project (needed inside TrackItemSelection callbacks). */
export function transactSync(p: Project, label: string, build: () => Action[] | Action | null): void {
  let err: unknown = null;
  const ok = p.executeTransaction((ca) => {
    try {
      const acts = build();
      if (acts) for (const a of Array.isArray(acts) ? acts : [acts]) ca.addAction(a);
    } catch (e) { err = e; }
  }, label);
  if (err) throw err;
  if (!ok) throw new Error(`Premiere rejected the edit: ${label}`);
}

/** Run actions as one undoable step. */
export async function transact(label: string, build: () => Action[] | Action | null): Promise<void> {
  const p = await project();
  let err: unknown = null;
  p.lockedAccess(() => {
    try { transactSync(p, label, build); } catch (e) { err = e; }
  });
  if (err) throw err;
}

// Clip handles die when their track wrapper is garbage-collected, so keep recent tracks (and the
// sequence they came from) reachable for a while.
const keepAlive: any[] = [];
export function retain(...objs: any[]) {
  keepAlive.push(...objs);
  if (keepAlive.length > 400) keepAlive.splice(0, keepAlive.length - 400);
}

/** A fresh handle to a sequence: long edit runs make old handles create invalid actions. */
export async function liveSequence(seq: Sequence | string): Promise<Sequence> {
  const guid = typeof seq === "string" ? seq : seq.guid.toString();
  const p = await project();
  const s = await p.getSequence(ppro.Guid.fromString(guid));
  if (!s) throw new Error("The sequence was closed or deleted.");
  return s;
}

export async function trackItems(seq: Sequence, kind: TrackKind, track: number): Promise<AnyItem[]> {
  const t = kind === "video" ? await seq.getVideoTrack(track) : await seq.getAudioTrack(track);
  if (!t) return [];
  return ((t.getTrackItems(1 as any, false) as AnyItem[]) ?? []);
}

export async function fps(seq: Sequence): Promise<number> {
  try {
    const n = Number(await seq.getTimebase());
    if (n > 0) return Math.round((254016000000 / n) * 1000) / 1000;
  } catch { /* ignore */ }
  return 30;
}

export async function clipInfo(item: AnyItem, kind: TrackKind, track: number, index: number): Promise<ClipInfo> {
  let mediaPath: string | null = null;
  try {
    const pi = await item.getProjectItem();
    const clip = ppro.ClipProjectItem.cast(pi);
    mediaPath = clip ? await clip.getMediaFilePath() : null;
  } catch { /* graphics, nested sequences, etc. */ }
  return {
    kind, track, index,
    name: await item.getName(),
    start: (await item.getStartTime()).seconds,
    end: (await item.getEndTime()).seconds,
    inPoint: (await item.getInPoint()).seconds,
    outPoint: (await item.getOutPoint()).seconds,
    speed: await item.getSpeed().catch(() => 1),
    mediaPath: mediaPath || null,
    disabled: await item.isDisabled().catch(() => false),
  };
}

export async function frameSize(seq: Sequence): Promise<{ width: number; height: number }> {
  const st = await seq.getSettings();
  const r = await st.getVideoFrameRect();
  return { width: r.width, height: r.height };
}

export async function readSequence(seq?: Sequence): Promise<SequenceInfo> {
  const s = seq ?? (await activeSequence());
  const size = await frameSize(s);
  const vCount = await s.getVideoTrackCount();
  const aCount = await s.getAudioTrackCount();
  const clips: ClipInfo[] = [];
  for (const [kind, count] of [["video", vCount], ["audio", aCount]] as const) {
    for (let t = 0; t < count; t++) {
      const items = await trackItems(s, kind, t);
      for (let i = 0; i < items.length; i++) clips.push(await clipInfo(items[i], kind, t, i));
    }
  }
  let inPoint = 0, outPoint = 0;
  try { inPoint = (await s.getInPoint()).seconds; outPoint = (await s.getOutPoint()).seconds; } catch { /* none */ }
  // the last clip end, not getEndTime(): Premiere keeps a stale, longer end after clips are moved away (rebuild parking)
  const clipEnd = Math.max(0, ...clips.map((c) => c.end));
  const duration = clipEnd > 0 ? clipEnd : Math.max((await s.getEndTime()).seconds, 0);
  return {
    name: s.name, guid: s.guid.toString(), width: size.width, height: size.height, fps: await fps(s),
    duration, inPoint, outPoint, videoTracks: vCount, audioTracks: aCount, clips,
  };
}

export async function playhead(seq?: Sequence): Promise<number> {
  const s = seq ?? (await activeSequence());
  return (await s.getPlayerPosition()).seconds;
}

export async function selectedItems(seq?: Sequence): Promise<AnyItem[]> {
  const s = seq ?? (await activeSequence());
  const sel = await s.getSelection();
  return (await sel.getTrackItems()) ?? [];
}

/** Remove items (not rippled) in one undo step. */
export async function removeItems(seq: Sequence, items: AnyItem[], label = "CutPilot: remove clips"): Promise<void> {
  if (!items.length) return;
  const p = await project();
  let err: unknown = null;
  p.lockedAccess(() => {
    ppro.TrackItemSelection.createEmptySelection((sel) => {
      try {
        for (const it of items) sel.addItem(it, true);
        const ed = ppro.SequenceEditor.getEditor(seq);
        transactSync(p, label, () => ed.createRemoveItemsAction(sel, false, ppro.Constants.MediaType.ANY));
      } catch (e) { err = e; }
    });
  });
  if (err) throw err;
}

/** Duplicate a sequence; returns the copy (made active) renamed to `name`. */
export async function cloneSequence(seq: Sequence, name: string, open = true): Promise<Sequence> {
  const p = await project();
  const before = new Set((await p.getSequences()).map((s) => s.guid.toString()));
  await transact("CutPilot: duplicate sequence", () => seq.createCloneAction());
  const copy = (await p.getSequences()).find((s) => !before.has(s.guid.toString()));
  if (!copy) throw new Error("Couldn't duplicate the sequence.");
  const guid = copy.guid;
  try {
    const pi = await copy.getProjectItem();
    await transact("CutPilot: rename sequence", () => pi.createSetNameAction(name));
  } catch { /* keep default name */ }
  // objects can go stale after edits: re-fetch by guid
  const again = (await p.getSequence(guid)) ?? copy;
  if (open) await showSequence(again);
  return (await p.getSequence(guid)) ?? again;
}

/** Open a sequence in the timeline and make it active. */
export async function showSequence(seq: Sequence): Promise<void> {
  const p = await project();
  await p.openSequence(seq).catch(() => false);
  await p.setActiveSequence(seq).catch(() => false);
}

export async function setFrameSize(seq: Sequence, width: number, height: number): Promise<void> {
  const st = await seq.getSettings();
  const r = await st.getVideoFrameRect();
  r.width = width; r.height = height;
  await st.setVideoFrameRect(r);
  await transact("CutPilot: frame size", () => seq.createSetSettingsAction(st));
}

export type MarkerIn = { time: number; duration?: number; name: string; comment?: string; chapter?: boolean };
export async function addMarkers(seq: Sequence, list: MarkerIn[]): Promise<void> {
  const m = await ppro.Markers.getMarkers(seq);
  await transact("CutPilot: markers", () => list.map((x) => m.createAddMarkerAction(
    x.name, x.chapter ? ppro.Marker.MARKER_TYPE_CHAPTER : ppro.Marker.MARKER_TYPE_COMMENT,
    sec(x.time), sec(x.duration ?? 0), x.comment ?? "")));
}

// ---------------- project items

export async function importFiles(paths: string[], bin?: ProjectItem): Promise<boolean> {
  const p = await project();
  const target = bin ?? ((await p.getRootItem()) as unknown as ProjectItem);
  return p.importFiles(paths, true, target, false);
}

async function walk(folder: any, visit: (item: ProjectItem) => Promise<boolean>): Promise<boolean> {
  const items: ProjectItem[] = await folder.getItems();
  for (const it of items) {
    if (await visit(it)) return true;
    if (it.type === ppro.ProjectItem.TYPE_BIN && (await walk(ppro.FolderItem.cast(it as any), visit))) return true;
  }
  return false;
}

const norm = (p: string) => p.toLowerCase().replace(/\//g, "\\").replace(/^\\\\\?\\/, "");
const baseName = (p: string) => p.split(/[\\/]/).pop()!.toLowerCase();

/** Find the newest project item whose media path is `path` (falls back to the file name). */
export async function findItemByPath(path: string, nameHint?: string): Promise<ProjectItem | null> {
  const p = await project();
  const want = norm(path);
  const byName: ProjectItem[] = [];
  let found: ProjectItem | null = null;
  await walk(await p.getRootItem(), async (it) => {
    if (it.type === ppro.ProjectItem.TYPE_BIN) return false;
    try {
      const mp = await ppro.ClipProjectItem.cast(it)?.getMediaFilePath();
      if (mp && norm(mp) === want) found = it;
    } catch { /* not a clip */ }
    const n = it.name.toLowerCase();
    const b = baseName(path);
    if (n === b || n === b.replace(/\.[^.]+$/, "") || (nameHint && n.includes(nameHint.toLowerCase()))) byName.push(it);
    return false;
  });
  return found ?? byName[byName.length - 1] ?? null;
}

export async function ensureBin(name: string): Promise<ProjectItem> {
  const p = await project();
  const root = await p.getRootItem();
  const find = async () => (await root.getItems()).find((i) => i.type === ppro.ProjectItem.TYPE_BIN && i.name === name) ?? null;
  let bin = await find();
  if (!bin) {
    await transact(`CutPilot: bin ${name}`, () => root.createBinAction(name, false));
    bin = await find();
  }
  if (!bin) throw new Error(`Couldn't create bin ${name}`);
  return bin;
}

/** Import a file (if needed) into the CutPilot bin and return its project item. */
export async function importOne(path: string, binName = "CutPilot"): Promise<ProjectItem> {
  const existing = await findItemByPath(path);
  if (existing) return existing;
  const bin = await ensureBin(binName);
  await importFiles([path], bin);
  const it = await findItemByPath(path);
  if (!it) throw new Error(`Premiere didn't import ${path}`);
  return it;
}

/** Overwrite a project item (or a range of it) onto the timeline. */
export async function placeItem(seq: Sequence, item: ProjectItem, time: number, vTrack: number, aTrack: number,
  range?: { in: number; out: number }): Promise<void> {
  const ed = ppro.SequenceEditor.getEditor(seq);
  const clip = ppro.ClipProjectItem.cast(item);
  if (range) await transact("CutPilot: set clip range", () => clip.createSetInOutPointsAction(sec(range.in), sec(range.out)));
  try {
    await transact("CutPilot: place clip", () => ed.createOverwriteItemAction(item, sec(time), vTrack, aTrack));
  } finally {
    if (range) await transact("CutPilot: clear clip range", () => clip.createClearInOutPointsAction()).catch(() => null);
  }
}

// ---------------- components / keyframes

/** A component parameter plus the parent objects it depends on: Premiere invalidates a param
 * once its item / chain / component wrappers are garbage-collected, so callers hold the bundle. */
export type ParamRef = { param: any; keep: any[] };

export async function findParamRef(item: AnyItem, matchIncludes: string, paramName: string): Promise<ParamRef | null> {
  const chain: any = await item.getComponentChain();
  for (let i = 0; i < chain.getComponentCount(); i++) {
    const c = chain.getComponentAtIndex(i);
    if (!(await c.getMatchName()).includes(matchIncludes)) continue;
    for (let j = 0; j < c.getParamCount(); j++) {
      const prm = c.getParam(j);
      if (prm.displayName === paramName) return { param: prm, keep: [item, chain, c] };
    }
  }
  return null;
}

export async function findParam(item: AnyItem, matchIncludes: string, paramName: string): Promise<any | null> {
  return (await findParamRef(item, matchIncludes, paramName))?.param ?? null;
}

/** Convert sequence time to the item's media time (what keyframes use). */
export async function mediaTime(item: AnyItem, t: number): Promise<number> {
  const start = (await item.getStartTime()).seconds;
  const inP = (await item.getInPoint()).seconds;
  const speed = (await item.getSpeed().catch(() => 1)) || 1;
  return inP + (t - start) * speed;
}
