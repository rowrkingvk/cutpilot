import numpy as np
import pytest
import soundfile as sf

from cutpilot_engine import audio, silence
from cutpilot_engine import ranges as R
from cutpilot_engine.jobs import Ctx, Job
from cutpilot_engine.text import sentences
from cutpilot_engine.tools import captions, podcast, profanity, repeats
from cutpilot_engine.tools.library import ensure_sfx


def ctx():
    return Ctx(Job("test", {}))


# ---------- ranges
def test_normalize_merges():
    assert R.normalize([(3, 4), (0, 1), (0.5, 2)]) == [(0, 2), (3, 4)]


def test_invert_and_subtract():
    assert R.invert([(1, 2), (3, 4)], 0, 5) == [(0, 1), (2, 3), (4, 5)]
    assert R.subtract([(0, 10)], [(2, 3), (5, 6)]) == [(0, 2), (3, 5), (6, 10)]


def test_map_time():
    cuts = [(1, 2), (4, 5)]
    assert R.map_time(0.5, cuts) == 0.5
    assert R.map_time(1.5, cuts) == 1.0
    assert R.map_time(3, cuts) == 2
    assert R.map_time(6, cuts) == 4


# ---------- silence
def tone_silence_tone(tmp_path):
    sr = 16000
    t = np.arange(sr) / sr
    tone = 0.3 * np.sin(2 * np.pi * 220 * t)
    sig = np.concatenate([tone, np.zeros(sr), tone]).astype(np.float32)
    p = tmp_path / "tst.wav"
    sf.write(p, sig, sr)
    return str(p)


def test_silence_detect(tmp_path):
    path = tone_silence_tone(tmp_path)
    env = audio.envelope(path)
    res = silence.detect(env, threshold_db=-40, min_silence=0.4, pad_before=0.1, pad_after=0.1)
    assert len(res["cuts"]) == 1
    a, b = res["cuts"][0]
    assert a == pytest.approx(1.1, abs=0.05)
    assert b == pytest.approx(1.9, abs=0.05)


def test_timeline_envelope_places_clips(tmp_path):
    path = tone_silence_tone(tmp_path)
    clips = [{"mediaPath": path, "start": 10.0, "end": 13.0, "inPoint": 0.0, "speed": 1}]
    env = audio.timeline_envelope(clips, 14.0)
    assert env[int(5 / audio.HOP)] == -120  # before the clip
    assert env[int(10.5 / audio.HOP)] > -20  # tone
    assert env[int(11.5 / audio.HOP)] < -60  # silence inside clip


# ---------- transcript tools (synthetic words)
def W(text, s, e, track=0):
    return {"text": text, "start": s, "end": e, "prob": 1.0, "track": track}


def words_from(text, start=0.0, step=0.3):
    out, t = [], start
    for w in text.split():
        out.append(W(w, t, t + step * 0.8))
        t += step
    return out


def test_retake_detection():
    ws = (words_from("So today we are going to", 0)
          + words_from("So today we are going to talk about editing.", 3)
          + words_from("It is really fun.", 8))
    sents = sentences(ws)
    bad = repeats.find_retakes(sents)
    assert len(bad) == 1 and bad[0]["index"] == 0


def test_caption_cues_limits():
    ws = words_from("this is a fairly long sentence that should be split into several readable caption lines okay.")
    cues = captions.build_cues(ws, max_chars=20, max_lines=2)
    for c in cues:
        assert len(c["lines"]) <= 2
        assert all(len(l) <= 20 or " " not in l for l in c["lines"])
    for a, b in zip(cues, cues[1:]):
        assert a["end"] <= b["start"] + 1e-9


def test_profanity():
    assert profanity.is_profane("Fucking")
    assert profanity.is_profane("shit!")
    assert not profanity.is_profane("class")
    assert not profanity.is_profane("assume")
    assert profanity.mask("shit") == "s***"


def test_caption_presets_build_and_render(tmp_path):
    from cutpilot_engine import captions_fx as fx
    from cutpilot_engine.presets_lib import PRESETS
    ws = [{**w, "track": 0} for w in words_from("hello there this is CutPilot making captions pop.")]
    assert len(PRESETS) >= 30
    for p in PRESETS:
        ass = fx.build_ass(fx.resolve(p), ws, 1920, 1080)
        assert ass.count("Dialogue:") >= 3, p["id"]
    out = tmp_path / "o.mov"
    fx.render(fx.build_ass(fx.resolve(PRESETS[0]), ws, 640, 360), out, 640, 360, 30, 2.0)
    v = audio.probe(str(out))["streams"][0]
    assert v["codec_name"] == "qtrle" and v["pix_fmt"] in ("argb", "rgba", "bgra")  # RGBA overlay with alpha


def test_caption_layout_fits_width():
    from cutpilot_engine import captions_fx as fx
    p = fx.resolve({"font": "anton", "size": 0.12})
    glyphs, _ = fx.layout_chunk(p, ["supercalifragilistic", "expialidocious", "wonderful"], 1080, 1920)
    for g in glyphs:
        half = fx.text_width(g.font, g.fs, g.text) / 2
        assert g.x - half >= -2 and g.x + half <= 1082


def test_podcast_switching(tmp_path):
    sr = 16000
    t = np.arange(sr * 4) / sr
    speech = 0.3 * np.sin(2 * np.pi * 200 * t)
    a = np.concatenate([speech, np.zeros(sr * 4)]).astype(np.float32)  # speaker A first 4 s
    b = np.concatenate([np.zeros(sr * 4), speech]).astype(np.float32)  # speaker B next 4 s
    a += 0.001 * np.random.randn(len(a)).astype(np.float32)
    b += 0.001 * np.random.randn(len(b)).astype(np.float32)
    pa, pb = tmp_path / "a.wav", tmp_path / "b.wav"
    sf.write(pa, a, sr)
    sf.write(pb, b, sr)
    clips = [
        {"kind": "audio", "track": 0, "mediaPath": str(pa), "start": 0, "end": 8, "inPoint": 0, "outPoint": 8, "speed": 1},
        {"kind": "audio", "track": 1, "mediaPath": str(pb), "start": 0, "end": 8, "inPoint": 0, "outPoint": 8, "speed": 1},
        {"kind": "video", "track": 0, "mediaPath": str(pa), "start": 0, "end": 8, "inPoint": 0, "outPoint": 8, "speed": 1},
    ]
    seq = {"name": "t", "width": 1920, "height": 1080, "fps": 30, "duration": 8, "clips": clips}
    res = podcast.run({"seq": seq, "speakers": [{"audioTrack": 0, "videoTrack": 1}, {"audioTrack": 1, "videoTrack": 2}],
                       "minShot": 1.0}, ctx())
    tracks = [s["videoTrack"] for s in res["shots"]]
    assert tracks == [1, 2]
    assert res["shots"][0]["end"] == pytest.approx(4.0, abs=0.3)


def test_sfx_library():
    files = ensure_sfx()
    assert len(files) >= 10 and all(f.stat().st_size > 1000 for f in files)


def test_media_outputs_go_beside_project(tmp_path):
    from cutpilot_engine.config import media_dir
    from cutpilot_engine.tools.profanity import bleep_wav
    from cutpilot_engine.tools.captions import write_srt
    proj = tmp_path / "show.prproj"
    d = media_dir({"projectPath": str(proj)})
    assert d == tmp_path / "CutPilot Media" and d.is_dir()
    wav = bleep_wav([(0.1, 0.3)], 1.0, 1000.0, out_dir=d)
    srt = write_srt([{"start": 0.0, "end": 1.0, "lines": ["hi"]}], "seq", d)
    assert wav.startswith(str(d)) and srt.startswith(str(d))


def test_tenglish_romanizer_keeps_timing():
    from cutpilot_engine.translit import romanize_words, split_lang, telugu_to_latin
    assert split_lang("te-Latn") == ("te", True) and split_lang("en") == ("en", False) and split_lang("auto") == (None, False)
    assert [telugu_to_latin(w) for w in ["మీరు", "చాలా", "బాగుంది", "మంచి", "కోసం", "అమ్మ"]] == \
        ["meeru", "chala", "bagundi", "manchi", "kosam", "amma"]
    ws = [{"text": "నేను", "start": 1.0, "end": 1.4}, {"text": "OK", "start": 1.5, "end": 1.7}]
    out = romanize_words(ws, "te")
    assert out[0] == {"text": "nenu", "start": 1.0, "end": 1.4} and out[1] is ws[1]


def test_tenglish_drops_other_script_noise():
    from cutpilot_engine.translit import romanize_words
    ws = [{"text": "੬ੋ", "start": 0, "end": 0.2}, {"text": "మీరు,", "start": 0.3, "end": 0.6}]
    assert romanize_words(ws, "te") == [{"text": "meeru,", "start": 0.3, "end": 0.6}]


def test_tenglish_restores_english_loanwords():
    from cutpilot_engine.translit import tenglish_word as t
    te = "నా పేరు నేను ఫైవ్ ఇయర్స్ వర్క్ చేస్తున్నాను మూవీస్లో ట్రై నెంబర్ కాల్ చికెన్ ఫ్రై రెస్టారెంట్ వీడియో ఎవరో ఏమో మీరు"
    assert " ".join(t(w) for w in te.split()) == ("na peru nenu five years work chestunnanu movies lo try number "
                                                  "call chicken fry restaurant video evaro emo meeru")


def test_custom_words_fix_names_and_keep_endings():
    from cutpilot_engine.translit import apply_custom_words
    ws = [{"text": t, "start": i, "end": i + 0.5} for i, t in enumerate("mana sunriselo baga starters stone lo".split())]
    out = apply_custom_words(ws, ["Sunrise", "starters"])
    assert [w["text"] for w in out] == ["mana", "Sunrise lo", "baga", "starters", "stone", "lo"]


def test_parse_srt_tolerant():
    from cutpilot_engine import text
    src = ("﻿```srt\n1\n00:00:01.000 --> 00:00:03,500\nIvala manam <i>chicken</i> biryani\nchesthunnam .\n\n"
           "2\r\n00:00:04,000 --> 00:00:05,000\r\nSuper ga undi!\r\n```\n")
    cues = text.parse_srt(src)
    assert [c["text"] for c in cues] == ["Ivala manam chicken biryani chesthunnam .", "Super ga undi!"]
    assert cues[0]["start"] == 1.0 and cues[0]["end"] == 3.5 and cues[1]["start"] == 4.0


def test_srt_to_words_timing_and_offset():
    from cutpilot_engine import text
    cues = text.parse_srt("1\n00:00:01,000 --> 00:00:03,500\nIvala manam chicken biryani chesthunnam .\n")
    ws = text.srt_to_words(cues)
    assert [w["text"] for w in ws] == ["Ivala", "manam", "chicken", "biryani", "chesthunnam."]
    assert ws[-1].get("cueEnd") and not ws[0].get("cueEnd")
    assert ws[0]["start"] == 1.0 and abs(ws[-1]["end"] - 3.5) < 0.01
    assert all(a["end"] <= b["start"] + 1e-6 and a["start"] < a["end"] for a, b in zip(ws, ws[1:]))
    shifted = text.srt_to_words(cues, offset=2.0)
    assert shifted[0]["start"] == 3.0


def test_gemini_transcribe_pieces_and_cache(tmp_path, monkeypatch):
    import numpy as np, soundfile as sf
    from cutpilot_engine import audio, gemini
    monkeypatch.setattr(gemini, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(gemini, "PIECE", 4.0)
    wav = tmp_path / "a.wav"
    sf.write(str(wav), np.zeros(16000 * 7, dtype=np.float32), 16000)  # 7 s -> two 4 s pieces
    mp3 = tmp_path / "a.mp3"
    audio.run([audio.FFMPEG, "-nostdin", "-y", "-i", str(wav), "-c:a", "libmp3lame", "-b:a", "64k", str(mp3)])
    calls = []
    def fake(body, timeout=300):
        calls.append(body)
        assert body["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "audio/mpeg"
        return {"candidates": [{"content": {"parts": [{"text": "```srt\n1\n00:00:00,500 --> 00:00:02,000\nnaa peru alex\n```"}]}}]}
    monkeypatch.setattr(gemini, "_post", fake)
    ws = gemini.transcribe_words(mp3, 7.0, "te-Latn")
    assert [w["text"] for w in ws] == ["naa", "peru", "alex"] * 2
    assert ws[0]["start"] == 0.5 and abs(ws[3]["start"] - 4.5) < 1e-6  # second piece offset by 4 s
    assert "English letters" in calls[0]["contents"][0]["parts"][1]["text"]
    gemini.transcribe_words(mp3, 7.0, "te-Latn")
    assert len(calls) == 2  # cached: no new requests


def test_gemini_generate_json(monkeypatch):
    from cutpilot_engine import gemini
    seen = {}
    def fake(body, timeout=300):
        seen.update(body)
        return {"candidates": [{"content": {"parts": [{"text": '{"chapters": [{"title": "Intro", "index": 0}]}'}]}}]}
    monkeypatch.setattr(gemini, "_post", fake)
    out = gemini.generate_json("sys", "user", {"type": "object"})
    assert out["chapters"][0]["title"] == "Intro"
    assert seen["generationConfig"]["responseJsonSchema"] == {"type": "object"}


def test_music_get_converts_and_credits(tmp_path, monkeypatch):
    import numpy as np, soundfile as sf
    from cutpilot_engine.tools import music
    src = tmp_path / "src.wav"
    sf.write(str(src), np.zeros(8000, dtype=np.float32), 16000)
    monkeypatch.setattr(music, "download", lambda url, name, base=None, ext="": str(src))
    monkeypatch.setattr(music, "media_dir", lambda params: tmp_path)
    class C:
        def message(self, m): pass
    r = music.get({"url": "https://x/y", "id": "abcdef123", "title": "Lofi: House!", "creator": "Astro",
                   "license": "CC BY 3.0", "page": "https://jamendo.com/t/1"}, C())
    assert r["path"].endswith("Lofi House-abcdef12.wav") and (tmp_path / "music" / "Lofi House-abcdef12.wav").exists()
    assert "Lofi: House! by Astro (CC BY 3.0)" in (tmp_path / "music-credits.txt").read_text("utf-8")
