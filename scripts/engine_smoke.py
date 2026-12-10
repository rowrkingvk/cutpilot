"""End-to-end smoke test of every engine tool on a clip, through the HTTP API (engine must be running).

usage: engine\\.venv\\Scripts\\python scripts\\engine_smoke.py [media.mp4] [tool ...]
"""
import json
import subprocess
import sys
import time

import httpx

E = "http://127.0.0.1:47800"
media = sys.argv[1] if len(sys.argv) > 1 else r"D:\atc\assets\test\talk.mp4"
only = set(sys.argv[2:])
dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", media]).strip())
clip = {"track": 0, "index": 0, "name": "talk", "start": 0, "end": dur, "inPoint": 0, "outPoint": dur, "speed": 1,
        "mediaPath": media, "disabled": False}
seq = {"name": "smoke", "guid": "x", "width": 1920, "height": 1080, "fps": 30, "duration": dur, "inPoint": 0, "outPoint": 0,
       "videoTracks": 1, "audioTracks": 1, "clips": [{**clip, "kind": "video"}, {**clip, "kind": "audio"}]}

JOBS = [
    ("silences", {}), ("repeats", {"fillers": True}), ("captions", {}), ("profanity", {"mode": "bleep"}),
    ("styled_captions", {"preset": "pop"}), ("zoom", {"every": 6}), ("angles", {}), ("reframe", {"aspect": "9:16"}),
    ("chapters", {"minChapter": 8}), ("viral", {"count": 2, "minLength": 8, "maxLength": 30}),
]


def run(tool, params):
    j = httpx.post(f"{E}/jobs", json={"tool": tool, "params": {**params, "seq": seq}}).json()
    t0 = time.time()
    while True:
        s = httpx.get(f"{E}/jobs/{j['id']}").json()
        if s["state"] in ("done", "error", "cancelled"):
            return s, time.time() - t0
        time.sleep(0.5)


def summary(tool, r):
    if tool == "silences":
        return f"{r['count']} cuts, {r['removed']}s removed, thr {r['threshold']} -> {r['cuts']}"
    if tool == "repeats":
        return f"retakes={[(x['text'], round(x['start'], 2), round(x['end'], 2)) for x in r['retakes']]} fillers={[f['text'] for f in r['fillers']]}"
    if tool == "captions":
        return f"{r['count']} cues; first: {r['cues'][:3]}"
    if tool == "profanity":
        return f"hits={[(h['text'], h['start']) for h in r['hits']]} bleep={r.get('bleepWav')}"
    if tool == "styled_captions":
        return f"overlay={r['overlay']} start={r['start']} dur={r['duration']}"
    if tool in ("zoom", "angles"):
        return f"{r['count']} moves {r['moves'][:3]}"
    if tool == "reframe":
        return f"{r['width']}x{r['height']} clips={[(c['scale'], len(c['keys'])) for c in r['clips']]}"
    if tool == "chapters":
        return r["youtube"]
    if tool == "viral":
        return json.dumps([(c["title"], c["start"], c["end"], c["score"]) for c in r["clips"]])
    return str(r)[:300]


for tool, params in JOBS:
    if only and tool not in only:
        continue
    s, took = run(tool, params)
    if s["state"] != "done":
        print(f"[FAIL] {tool} ({took:.1f}s): {s['error']}")
    else:
        print(f"[ok]   {tool} ({took:.1f}s): {summary(tool, s['result'])}")
