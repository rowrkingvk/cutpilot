import { useEffect, useState } from "react";
import {
  SilencesTool, RepeatTool, CaptionsTool, ProfanityTool, PodcastTool, AnglesTool, ZoomTool,
  ChaptersTool, ViralTool, BrollTool, ResizeTool,
} from "./tools";
import { PresetLibraryTool } from "./presets";
import { HomePage } from "./home";
import { LibraryPage, SettingsPage, DiagnosticsPage } from "./pages";
import { health } from "../lib/engine";

declare const __PANEL_VERSION__: string;
const newer = (a: string, b: string) => {
  const x = a.split(".").map(Number), y = b.split(".").map(Number);
  for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  return false;
};

/** Start the engine through the shortcut Setup creates (pythonw: no console window). */
async function startEngine(): Promise<string> {
  const os = require("os");
  const mac = os.platform() === "darwin";
  const lnk = mac
    ? `${os.homedir()}/Library/Application Support/CutPilot/Start CutPilot Engine.command`
    : `${os.homedir()}\\AppData\\Local\\CutPilot\\Start CutPilot Engine.lnk`;
  try {
    await require("uxp").shell.openPath(lnk);
    return "Starting the engine…";
  } catch (e: any) {
    return mac ? "Couldn't start it: run scripts/install_mac.sh once, then try again."
      : "Couldn't start it: run the CutPilot installer once, then try again.";
  }
}

type Page = { id: string; label: string; group: string; el: (props: { go: (p: string) => void }) => any };
const PAGES: Page[] = [
  { id: "home", label: "Home", group: "", el: HomePage },
  { id: "styled", label: "Animated Captions", group: "Text", el: PresetLibraryTool },
  { id: "captions", label: "Captions (SRT)", group: "Text", el: CaptionsTool },
  { id: "chapters", label: "Chapters", group: "Text", el: ChaptersTool },
  { id: "silences", label: "Silences", group: "Cut", el: SilencesTool },
  { id: "repeat", label: "Repeat", group: "Cut", el: RepeatTool },
  { id: "profanity", label: "Profanity", group: "Cut", el: ProfanityTool },
  { id: "podcast", label: "Podcast", group: "Camera", el: PodcastTool },
  { id: "angles", label: "Angles", group: "Camera", el: AnglesTool },
  { id: "zoom", label: "Zoom", group: "Camera", el: ZoomTool },
  { id: "resize", label: "Resize", group: "Camera", el: ResizeTool },
  { id: "viral", label: "Viral Clips", group: "Create", el: ViralTool },
  { id: "broll", label: "B-Roll", group: "Create", el: BrollTool },
  { id: "library", label: "Library", group: "More", el: LibraryPage },
  { id: "settings", label: "Settings", group: "More", el: SettingsPage },
  { id: "diag", label: "Diagnostics", group: "More", el: DiagnosticsPage },
];

export function App() {
  const [page, setPage] = useState("home");
  const [eng, setEng] = useState<{ ok: boolean; text: string }>({ ok: false, text: "Connecting…" });
  const [update, setUpdate] = useState<string | null>(null);
  const [startMsg, setStartMsg] = useState("");
  useEffect(() => {
    const check = () => health()
      .then((h) => {  // set state only when it changes, so the panel doesn't re-render every 8 s
        const text = h.whisper?.cuda ? "GPU" : "CPU";
        setEng((e) => (e.ok && e.text === text ? e : { ok: true, text }));
        setStartMsg((m) => (m ? "" : m));
        const v = h.panel_latest?.version;
        const u = v && newer(v, __PANEL_VERSION__) ? v : null;
        setUpdate((x) => (x === u ? x : u));
      })
      .catch(() => setEng((e) => (!e.ok && e.text === "Engine offline" ? e : { ok: false, text: "Engine offline" })));
    check();
    const id = setInterval(check, 8000);
    return () => clearInterval(id);
  }, []);
  const groups = [...new Set(PAGES.map((p) => p.group))];
  const Cur = PAGES.find((p) => p.id === page)!.el;
  return (
    <div className="app">
      <div className="topbar">
        <div className="logo" onClick={() => setPage("home")} />
        <h1 onClick={() => setPage("home")} style={{ cursor: "pointer" }}>CUTPILOT</h1>
        <div className="grow" />
        {update && <span className="pill" title="Run “Setup CutPilot.cmd” (or reinstall the .ccx) and restart Premiere"
          style={{ marginRight: 6 }} onClick={() => setPage("settings")}>⬆ Update {update}</span>}
        {!eng.ok && eng.text === "Engine offline" && (
          <span className="pill" style={{ marginRight: 6, cursor: "pointer" }}
            onClick={async () => setStartMsg(await startEngine())}>▶ Start engine</span>)}
        {startMsg && <span className="muted" style={{ marginRight: 6 }}>{startMsg}</span>}
        <span className="pill" onClick={() => setPage("settings")}>
          <span className="dot" style={{ background: eng.ok ? "var(--ok)" : "var(--err)" }} />{eng.text}
        </span>
      </div>
      <div className="body">
        <div className="nav">
          {groups.map((g) => (
            <div key={g || "top"}>
              {g && <div className="group">{g}</div>}
              {PAGES.filter((p) => p.group === g).map((p) => (
                <div key={p.id} className={`item ${p.id === page ? "active" : ""}`} onClick={() => setPage(p.id)}>
                  <span className="ico">{p.label[0]}</span>{p.label}
                </div>
              ))}
            </div>
          ))}
        </div>
        <div className="main" key={page}><Cur go={setPage} /></div>
      </div>
    </div>
  );
}
