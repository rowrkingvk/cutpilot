"""Render every caption preset preview and tile one frame of each into a contact sheet.

usage: engine\\.venv\\Scripts\\python scripts\\preset_sheet.py [frame_number] [out.png]
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "engine"))
from PIL import Image, ImageDraw  # noqa: E402

from cutpilot_engine import captions_fx as fx  # noqa: E402
from cutpilot_engine.presets_lib import PRESETS  # noqa: E402

frame = int(sys.argv[1]) if len(sys.argv) > 1 else 22
out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("preset_sheet.png")
cols, tw, th = 4, 360, 270
rows = (len(PRESETS) + cols - 1) // cols
sheet = Image.new("RGB", (cols * tw, rows * (th + 22)), (20, 20, 26))
draw = ImageDraw.Draw(sheet)
t0 = time.time()
for i, p in enumerate(PRESETS):
    d = fx.preview_frames(p["id"], p)
    files = sorted(d.glob("frame_*.jpg"))
    f = files[min(frame, len(files)) - 1]
    im = Image.open(f).resize((tw, th))
    x, y = (i % cols) * tw, (i // cols) * (th + 22)
    sheet.paste(im, (x, y))
    draw.text((x + 6, y + th + 4), f"{p['name']}  ({p['id']})", fill=(220, 220, 230))
sheet.save(out)
print(f"{len(PRESETS)} presets in {time.time() - t0:.1f}s -> {out}")
