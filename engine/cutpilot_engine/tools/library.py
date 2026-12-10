"""Asset libraries: synthesized SFX (made here with ffmpeg, no third-party assets), caption presets,
effect presets, and user folders."""
from __future__ import annotations

from pathlib import Path

from .. import audio
from ..config import ASSETS_DIR, load_settings
from .styled import all_presets

SFX_DIR = ASSETS_DIR / "sfx"

# name -> ffmpeg lavfi audio graph (all synthesized)
SFX_RECIPES = {
    "whoosh": "anoisesrc=d=0.7:c=pink:a=0.6,bandpass=f=900:t=h:w=1400,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.35",
    "whoosh-low": "anoisesrc=d=0.9:c=brown:a=0.9,lowpass=f=600,afade=t=in:d=0.4,afade=t=out:st=0.4:d=0.5",
    "swoosh-fast": "anoisesrc=d=0.35:c=white:a=0.4,highpass=f=1500,afade=t=in:d=0.12,afade=t=out:st=0.12:d=0.23",
    "pop": "sine=f=520:d=0.09,afade=t=out:st=0.02:d=0.07,volume=0.9",
    "click": "sine=f=2200:d=0.03,afade=t=out:st=0.005:d=0.025",
    "ding": "sine=f=1318:d=1.2,afade=t=out:st=0.05:d=1.15,volume=0.6",
    "ding-double": "sine=f=1046:d=0.6,afade=t=out:st=0.02:d=0.55,volume=0.6[a];sine=f=1568:d=0.8,adelay=180,afade=t=out:st=0.25:d=0.5,volume=0.5[b];[a][b]amix=inputs=2:normalize=0",
    "boom": "sine=f=55:d=1.4,afade=t=out:st=0.05:d=1.3,volume=1.6",
    "riser": "aevalsrc='0.4*sin(2*PI*(200+900*t*t/2)*t)':d=2,afade=t=in:d=1.6,afade=t=out:st=1.9:d=0.1",
    "glitch": "anoisesrc=d=0.25:c=white:a=0.5,acrusher=bits=4:mode=log:aa=1,tremolo=f=30:d=1",
    "bleep": "sine=f=1000:d=0.4,volume=0.5",
    "error": "sine=f=180:d=0.35,volume=0.7,afade=t=out:st=0.25:d=0.1",
    # impacts
    "impact": "sine=f=58:d=1.1,afade=t=out:st=0.03:d=1.05,volume=1.5[a];anoisesrc=d=0.25:c=brown:a=0.9,lowpass=f=900,afade=t=out:st=0.01:d=0.24[b];[a][b]amix=inputs=2:normalize=0",
    "punch": "sine=f=90:d=0.25,afade=t=out:st=0.01:d=0.24,volume=1.3[a];anoisesrc=d=0.08:c=pink:a=0.8,lowpass=f=2500,afade=t=out:st=0.0:d=0.08[b];[a][b]amix=inputs=2:normalize=0",
    "snap": "anoisesrc=d=0.04:c=white:a=0.9,highpass=f=2500,afade=t=out:st=0.005:d=0.035",
    "heartbeat": "sine=f=48:d=0.18,afade=t=out:st=0.02:d=0.16,volume=1.6[a];sine=f=44:d=0.2,adelay=260,afade=t=out:st=0.3:d=0.16,volume=1.3[b];[a][b]amix=inputs=2:normalize=0",
    # sweeps / transitions
    "bass-drop": "aevalsrc='0.9*sin(2*PI*(420*t+(45-420)/(2*1.2)*t*t))':d=1.2,afade=t=out:st=0.9:d=0.3",
    "laser": "aevalsrc='0.4*sin(2*PI*(2200*t+(180-2200)/(2*0.3)*t*t))':d=0.3,afade=t=out:st=0.2:d=0.1",
    "zap": "aevalsrc='0.5*sin(2*PI*(1600*t+(90-1600)/(2*0.16)*t*t))':d=0.16,acrusher=bits=6:mode=log,afade=t=out:st=0.1:d=0.06",
    "bubble": "aevalsrc='0.5*sin(2*PI*(280*t+(950-280)/(2*0.12)*t*t))':d=0.12,afade=t=out:st=0.08:d=0.04",
    "rise-long": "aevalsrc='0.35*sin(2*PI*(120*t+(1400-120)/(2*4)*t*t))':d=4,afade=t=in:d=3.2,afade=t=out:st=3.9:d=0.1",
    "swipe": "anoisesrc=d=0.22:c=white:a=0.5,highpass=f=2500,lowpass=f=9000,afade=t=in:d=0.08,afade=t=out:st=0.08:d=0.14",
    "whoosh-long": "anoisesrc=d=1.4:c=pink:a=0.6,bandpass=f=700:t=h:w=1200,afade=t=in:d=0.8,afade=t=out:st=0.8:d=0.6",
    # UI / notifications
    "notification": "sine=f=880:d=0.12,afade=t=out:st=0.02:d=0.1,volume=0.6[a];sine=f=1320:d=0.25,adelay=110,afade=t=out:st=0.15:d=0.2,volume=0.6[b];[a][b]amix=inputs=2:normalize=0",
    "coin": "sine=f=988:d=0.09,volume=0.5[a];sine=f=1319:d=0.45,adelay=85,afade=t=out:st=0.12:d=0.4,volume=0.5[b];[a][b]amix=inputs=2:normalize=0",
    "tick": "sine=f=3200:d=0.015,afade=t=out:st=0.003:d=0.012,volume=0.8",
    "typing": "anoisesrc=d=1.4:c=white:a=0.6,highpass=f=1800,tremolo=f=11:d=1,afade=t=in:d=0.02,afade=t=out:st=1.25:d=0.15",
    "camera-shutter": "anoisesrc=d=0.05:c=white:a=0.9,highpass=f=1200,afade=t=out:st=0.01:d=0.04[a];anoisesrc=d=0.06:c=white:a=0.7,highpass=f=900,adelay=90,afade=t=out:st=0.1:d=0.05[b];[a][b]amix=inputs=2:normalize=0",
    "sparkle": "sine=f=2637:d=0.6,tremolo=f=18:d=0.9,afade=t=out:st=0.05:d=0.55,volume=0.35[a];sine=f=3520:d=0.5,adelay=120,tremolo=f=22:d=0.9,afade=t=out:st=0.15:d=0.45,volume=0.3[b];[a][b]amix=inputs=2:normalize=0",
    "tada": "sine=f=523:d=0.9,afade=t=out:st=0.2:d=0.7,volume=0.4[a];sine=f=659:d=0.9,adelay=70,afade=t=out:st=0.25:d=0.7,volume=0.4[b];sine=f=784:d=0.9,adelay=140,afade=t=out:st=0.3:d=0.7,volume=0.4[c];[a][b][c]amix=inputs=3:normalize=0",
    "buzzer": "aevalsrc='0.35*sgn(sin(2*PI*140*t))':d=0.6,lowpass=f=2500,afade=t=out:st=0.5:d=0.1",
    "fail": "aevalsrc='0.45*sin(2*PI*(392*t+(262-392)/(2*1.1)*t*t))':d=1.1,tremolo=f=6:d=0.5,afade=t=out:st=0.8:d=0.3",
    "suspense": "sine=f=55:d=3,tremolo=f=0.9:d=0.6,afade=t=in:d=0.8,afade=t=out:st=2.2:d=0.8,volume=1.2[a];sine=f=82.4:d=3,afade=t=in:d=1,afade=t=out:st=2.2:d=0.8,volume=0.5[b];[a][b]amix=inputs=2:normalize=0",
    "record-scratch": "anoisesrc=d=0.35:c=pink:a=0.8,bandpass=f=1800:t=h:w=1500,tremolo=f=28:d=1,afade=t=out:st=0.2:d=0.15",
    "glitch-long": "anoisesrc=d=0.8:c=white:a=0.5,acrusher=bits=3:mode=log:aa=1,tremolo=f=17:d=1,afade=t=out:st=0.6:d=0.2",
}

# library grouping (name -> category); anything not listed is "Other"
SFX_GROUPS = {
    "Whooshes": ["whoosh", "whoosh-low", "whoosh-long", "swoosh-fast", "swipe"],
    "Impacts": ["impact", "boom", "punch", "snap", "heartbeat", "bass-drop"],
    "Risers & FX": ["riser", "rise-long", "laser", "zap", "glitch", "glitch-long", "record-scratch", "suspense"],
    "UI & pops": ["pop", "bubble", "click", "tick", "typing", "camera-shutter", "notification", "coin"],
    "Reactions": ["ding", "ding-double", "sparkle", "tada", "fail", "buzzer", "error", "bleep"],
}


SFX_VERSION = 2  # bump to regenerate every effect (recipes or levels changed)


def _normalize(p: Path, peak_db: float = -3.0) -> None:
    """Same peak level for every effect, so they sit at a predictable volume on the timeline."""
    import numpy as np
    import soundfile as sf
    data, sr = sf.read(str(p), dtype="float32")
    m = float(np.max(np.abs(data))) if data.size else 0.0
    if m > 1e-6:
        sf.write(str(p), data * (10 ** (peak_db / 20) / m), sr, subtype="PCM_16")


def ensure_sfx() -> list[Path]:
    stamp = SFX_DIR / f".v{SFX_VERSION}"
    if SFX_DIR.exists() and not stamp.exists():
        for old in SFX_DIR.glob("*.wav"):
            old.unlink(missing_ok=True)
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for name, graph in SFX_RECIPES.items():
        p = SFX_DIR / f"{name}.wav"
        if not p.exists():
            try:
                audio.run([audio.FFMPEG, "-nostdin", "-y", "-f", "lavfi", "-i", graph, "-ar", "48000", "-ac", "2", str(p)])
                _normalize(p)
            except Exception:
                continue
        out.append(p)
    stamp.touch()
    return out


EFFECTS = [
    {"id": "bw", "label": "Black & White", "matchName": "AE.ADBE Black&White"},
    {"id": "blur", "label": "Gaussian Blur", "matchName": "AE.ADBE Gaussian Blur 2"},
    {"id": "mosaic", "label": "Mosaic (censor)", "matchName": "AE.ADBE Mosaic"},
    {"id": "vignette", "label": "Lumetri (vignette/look)", "matchName": "AE.ADBE Lumetri"},
    {"id": "mirror", "label": "Horizontal Flip", "matchName": "AE.ADBE HFlip"},
    {"id": "glow", "label": "Glow", "matchName": "AE.ADBE Glo2"},
    {"id": "sharpen", "label": "Sharpen", "matchName": "AE.ADBE Sharpen"},
]

MEDIA_EXT = {".wav", ".mp3", ".aif", ".aiff", ".mp4", ".mov", ".png", ".jpg", ".jpeg", ".gif", ".mogrt", ".webm"}


def catalog() -> dict:
    group = {n: g for g, ns in SFX_GROUPS.items() for n in ns}
    sfx = [{"name": p.stem, "path": str(p), "group": group.get(p.stem, "Other")} for p in ensure_sfx()]
    user = []
    for folder in load_settings().get("library_folders", []) or []:
        f = Path(folder)
        if f.is_dir():
            for p in sorted(f.rglob("*")):
                if p.suffix.lower() in MEDIA_EXT:
                    user.append({"name": p.stem, "path": str(p), "type": p.suffix.lower()[1:]})
    graphics = [{"name": p.stem, "path": str(p)} for p in sorted((ASSETS_DIR / "graphics").glob("*.mov"))]
    return {"sfx": sfx, "captions": [{"id": p["id"], "name": p["name"]} for p in all_presets()], "effects": EFFECTS, "graphics": graphics, "user": user}
