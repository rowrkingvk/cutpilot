import { ENGINE } from "../lib/engine";

type Go = (page: string) => void;
type Tool = { id: string; name: string; sub: string; color: string };

export const TOOLS: Tool[] = [
  { id: "styled", name: "Animated Captions", sub: "Style and animate captions", color: "linear-gradient(135deg, #ff9a3d, #e85a05)" },
  { id: "silences", name: "Silences", sub: "Remove dead air", color: "linear-gradient(135deg, #ffb35c, #ff7a1a)" },
  { id: "repeat", name: "Repeat", sub: "Drop bad takes & ums", color: "linear-gradient(135deg, #ff7a1a, #b8420a)" },
  { id: "podcast", name: "Podcast", sub: "Switch cameras", color: "linear-gradient(135deg, #ffc96b, #f08a24)" },
  { id: "zoom", name: "Zoom", sub: "Punch-in zooms", color: "linear-gradient(135deg, #ff9a3d, #e85a05)" },
  { id: "captions", name: "Captions", sub: "Subtitle file", color: "linear-gradient(135deg, #ffb35c, #ff7a1a)" },
  { id: "viral", name: "Viral Clips", sub: "Find shareable clips", color: "linear-gradient(135deg, #ff7a1a, #b8420a)" },
  { id: "broll", name: "B-Roll", sub: "Stock footage", color: "linear-gradient(135deg, #ffc96b, #f08a24)" },
  { id: "angles", name: "Angles", sub: "One camera, two angles", color: "linear-gradient(135deg, #ff9a3d, #e85a05)" },
  { id: "resize", name: "Resize", sub: "9:16, 1:1, 4:5", color: "linear-gradient(135deg, #ffb35c, #ff7a1a)" },
  { id: "chapters", name: "Chapters", sub: "Markers + YouTube", color: "linear-gradient(135deg, #ff7a1a, #b8420a)" },
  { id: "profanity", name: "Profanity", sub: "Bleep swear words", color: "linear-gradient(135deg, #ffc96b, #f08a24)" },
];

function Tile({ t, go, big }: { t: Tool; go: Go; big?: boolean }) {
  return (
    <div className={`tile ${big ? "big" : ""}`} onClick={() => go(t.id)}>
      <div className="tile-art" style={{ background: t.color }}>
        {t.id === "styled" && <img src={`${ENGINE}/captions/preview/headline-gold/24.jpg`} style={{ width: "100%", height: "100%", borderRadius: 8 }} />}
        {t.id === "silences" && <div className="bars">{[30, 70, 45, 8, 6, 8, 60, 85, 40, 7, 5, 55, 75, 35].map((h, i) =>
          <div key={i} style={{ height: `${h}%`, background: h < 10 ? "rgba(255,255,255,.25)" : "#fff" }} />)}</div>}
        {t.id !== "styled" && t.id !== "silences" && <div className="tile-letter">{t.name[0]}</div>}
      </div>
      <div className="tile-name">{t.name}</div>
      <div className="tile-sub">{t.sub}</div>
    </div>
  );
}

function Grid({ items, cols, go }: { items: Tool[]; cols: number; go: Go }) {
  const rows: Tool[][] = [];
  for (let i = 0; i < items.length; i += cols) rows.push(items.slice(i, i + cols));
  return <div>{rows.map((r, i) => (
    <div key={i} style={{ display: "flex", flexDirection: "row", marginBottom: 8 }}>
      {Array.from({ length: cols }, (_, k) => <div key={k} style={{ flex: 1, marginRight: k < cols - 1 ? 8 : 0 }}>{r[k] ? <Tile t={r[k]} go={go} big={cols === 2} /> : null}</div>)}
    </div>))}</div>;
}

export function HomePage({ go }: { go: Go }) {
  return (
    <div>
      <div className="hero">
        <div style={{ fontSize: 15, fontWeight: 700 }}>Edit faster with CutPilot</div>
        <div className="muted">Everything runs on this PC: GPU transcription and a local AI.</div>
      </div>
      <Grid items={TOOLS.slice(0, 2)} cols={2} go={go} />
      <div className="section">All tools</div>
      <Grid items={TOOLS.slice(2)} cols={3} go={go} />
      <div className="section">Libraries</div>
      <Grid items={[{ id: "library", name: "Sound & Effects", sub: "SFX, effects, your folders", color: "linear-gradient(135deg, #ff9a3d, #e85a05)" }]} cols={3} go={go} />
    </div>
  );
}
