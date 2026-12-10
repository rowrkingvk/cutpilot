"""CutPilot's built-in caption preset library (original designs).

Families: headline lockups (small / BIG / small, lines matched in width), keyword colour, script + bold mixes,
paper strips & boxes, depth / glow, letters (rainbow, comic, typewriter), curved text, motion, clean subtitles and
one-word punches. Sizes are em heights as a fraction of the frame's short side. Every field not set falls back to
captions_fx.DEFAULT.
"""
from __future__ import annotations

W_ = "#FFFFFF"
Y = "#FFD60A"
GOLD = "#FFC23D"
O = "#FF7A1A"
R = "#FF2D3B"
C = "#2BD9FF"
G = "#3DFF6E"
P = "#FF4FB8"
V = "#8B5CFF"
SOFT = 0.006  # soft shadow distance used by most presets

PRESETS: list[dict] = [
    # ---------------- headline lockups
    {"id": "headline", "name": "Headline", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 6,
     "font": "poppins-xbold", "size": 0.05, "emph": {"pick": "longest", "font": "poppins-black", "size": 2.4},
     "shadow": SOFT, "anim": "pop", "stagger": 70, "sample": "With CutPilot every edit shines"},
    {"id": "headline-gold", "name": "Gold Headline", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 6,
     "case": "upper", "font": "poppins-black", "size": 0.045, "tracking": 0.04,
     "emph": {"pick": "longest", "font": "archivo", "size": 2.2, "color": Y}, "shadow": SOFT, "anim": "rise",
     "stagger": 70, "animMs": 300, "sample": "Ideas pop in amazing ways"},
    {"id": "big-middle", "name": "Big Middle", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 6,
     "font": "poppins-semi", "size": 0.05, "emph": {"pick": "longest", "font": "poppins-black", "size": 2.8},
     "shadow": SOFT, "anim": "block", "animMs": 320, "stagger": 0, "sample": "Make every single moment count"},
    {"id": "red-impact", "name": "Red Impact", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 5,
     "case": "upper", "font": "anton", "size": 0.08, "lead": 0.06,
     "emph": {"pick": "longest", "font": "anton", "size": 1.6, "color": R}, "shadow": SOFT, "anim": "whip",
     "stagger": 70, "animMs": 260, "sample": "Editing has never been this fun"},
    {"id": "blue-stories", "name": "Blue Stories", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 5,
     "font": "poppins-xbold", "size": 0.055, "emph": {"pick": "longest", "font": "poppins-black", "size": 2.3, "color": C},
     "shadow": SOFT, "anim": "bounce", "stagger": 60, "sample": "Bring your stories alive"},
    {"id": "lower-big", "name": "Lower Big", "family": "Stack", "layout": "stack", "maxWords": 4,
     "font": "poppins-semi", "size": 0.055, "emph": {"pick": "last", "font": "poppins-black", "size": 2.5},
     "shadow": SOFT, "anim": "split", "stagger": 80, "animMs": 320, "sample": "These clips look amazing"},
    {"id": "condensed-yellow", "name": "Yellow Condensed", "family": "Stack", "layout": "stack", "lockup": True,
     "maxWords": 5, "font": "poppins-black", "size": 0.05,
     "emph": {"pick": "longest", "font": "anton", "size": 2.6, "color": Y}, "shadow": SOFT, "anim": "pop",
     "stagger": 60, "sample": "Every frame looks incredible"},

    # ---------------- keyword colour
    {"id": "keyword-yellow", "name": "Keyword Yellow", "family": "Keyword", "font": "poppins-black", "size": 0.075,
     "emph": {"pick": "longest", "color": Y}, "active": {"scale": 1.1}, "shadow": SOFT, "anim": "pop", "stagger": 40,
     "reveal": "progressive", "sample": "Put your best words forward"},
    {"id": "word-pop", "name": "Word Pop", "family": "Keyword", "case": "upper", "font": "archivo", "size": 0.07,
     "active": {"color": Y, "scale": 1.14}, "shadow": SOFT, "anim": "pop", "stagger": 45, "maxWords": 4,
     "sample": "Make your words pop"},
    {"id": "green-active", "name": "Green Current", "family": "Keyword", "font": "poppins-black", "size": 0.075,
     "active": {"color": G, "scale": 1.08}, "shadow": SOFT, "anim": "dance", "stagger": 35,
     "sample": "Watch each word light up"},
    {"id": "red-accent", "name": "Red Accent", "family": "Keyword", "font": "poppins-xbold", "size": 0.068,
     "emph": {"pick": "last", "color": R, "font": "pacifico", "size": 1.15}, "shadow": SOFT, "anim": "rise",
     "stagger": 50, "animMs": 280, "sample": "CutPilot feels like magic"},
    {"id": "highlighter", "name": "Highlighter", "family": "Keyword", "font": "poppins-black", "size": 0.072,
     "active": {"color": "#111111", "box": Y, "boxPad": 0.22, "boxRadius": 0.18}, "shadow": SOFT, "anim": "pop",
     "stagger": 40, "sample": "Highlight what really matters"},
    {"id": "pill", "name": "Purple Pill", "family": "Keyword", "font": "poppins-black", "size": 0.07,
     "active": {"box": V, "boxPad": 0.25, "boxRadius": 0.5}, "shadow": SOFT, "anim": "rise", "animMs": 260,
     "sample": "Every word gets its moment"},
    {"id": "karaoke", "name": "Karaoke Fill", "family": "Keyword", "font": "lilita", "size": 0.08,
     "active": {"color": G, "persist": True}, "outline": 0.005, "shadow": 0.004, "anim": "none",
     "sample": "Sing along with every word"},

    # ---------------- script + bold mixes
    {"id": "script-bold", "name": "Script & Bold", "family": "Mix", "layout": "stack", "font": "dancing",
     "size": 0.065, "emph": {"pick": "longest", "font": "poppins-black", "size": 2.0, "color": O}, "shadow": SOFT,
     "anim": "split", "stagger": 60, "animMs": 320, "sample": "With CutPilot stories get magic"},
    {"id": "italic-gold", "name": "Italic Gold", "family": "Mix", "font": "poppins-black", "italic": True, "size": 0.07,
     "color": GOLD, "emph": {"pick": "last", "color": "#FF5A36"}, "shadow": SOFT, "anim": "whip", "stagger": 50,
     "maxWords": 5, "animMs": 260, "sample": "Great edits start right here"},
    {"id": "elegant", "name": "Elegant", "family": "Mix", "layout": "stack", "font": "poppins-med", "size": 0.05,
     "emph": {"pick": "longest", "font": "dancing", "size": 2.6}, "shadow": SOFT, "anim": "blur", "animMs": 360,
     "stagger": 90, "sample": "Turn bold words into art"},
    {"id": "bold-script", "name": "Bold Script", "family": "Mix", "layout": "stack", "lockup": True,
     "font": "poppins-black", "size": 0.055, "emph": {"pick": "longest", "font": "pacifico", "size": 2.0, "color": P},
     "shadow": SOFT, "anim": "pop", "stagger": 60, "reveal": "progressive", "sample": "Pure magic happens here"},

    # ---------------- strips & boxes
    {"id": "paper-strip", "name": "Paper Strip", "family": "Box", "font": "marker", "size": 0.06, "color": "#1E1E1E",
     "box": {"color": "#F6EEDC", "pad": 0.32, "rotate": [-3, 2], "torn": True, "shadow": True}, "reveal": "progressive",
     "anim": "pop", "animMs": 180, "maxWords": 6, "maxWidth": 0.7, "sample": "Give every story some character"},
    {"id": "dark-box", "name": "Dark Box", "family": "Box", "font": "poppins-semi", "size": 0.055,
     "box": {"color": "#000000", "alpha": 0.4, "pad": 0.4, "radius": 0.35}, "anim": "rise",
     "animMs": 280, "sample": "Clear captions for everyone"},
    {"id": "tape", "name": "Tape Label", "family": "Box", "case": "upper", "font": "bebas", "size": 0.085,
     "color": "#111111", "box": {"color": Y, "pad": 0.22, "rotate": [-4, 4], "shadow": True}, "anim": "wipe",
     "maxWords": 4, "animMs": 300, "sample": "Make your message stand out"},
    {"id": "red-label", "name": "Red Label", "family": "Box", "font": "poppins-black", "italic": True, "size": 0.06,
     "box": {"color": R, "pad": 0.25, "radius": 0.12, "rotate": [-2, 1]}, "reveal": "progressive", "anim": "pop",
     "stagger": 0, "maxWords": 4, "sample": "Good edits look gorgeous"},

    # ---------------- depth & glow
    {"id": "depth-blue", "name": "Deep Blue", "family": "Depth", "case": "upper", "font": "archivo", "size": 0.065,
     "color": C, "depth": 0.012, "depthColor": "#0A2A66", "layout": "stack", "lockup": True,
     "emph": {"pick": "longest", "size": 1.7}, "anim": "block", "stagger": 0, "animMs": 320, "sample": "CutPilot adds real depth"},
    {"id": "depth-orange", "name": "Sunset Block", "family": "Depth", "case": "upper", "font": "luckiest", "size": 0.075,
     "color": "#FFB23D", "depth": 0.01, "depthColor": "#B2321E", "anim": "bounce", "stagger": 60, "maxWords": 4,
     "sample": "Make some noise today"},
    {"id": "neon", "name": "Neon Glow", "family": "Glow", "font": "poppins-black", "size": 0.072, "color": W_,
     "glow": 0.02, "glowColor": P, "active": {"color": "#FFC6F0"}, "anim": "rise", "stagger": 40,
     "animMs": 280, "sample": "Let your words light it up"},
    {"id": "cyan-glow", "name": "Cyan Glow", "family": "Glow", "case": "upper", "font": "oswald", "size": 0.085,
     "color": "#E9FDFF", "glow": 0.018, "glowColor": "#00D5FF", "anim": "glitch", "stagger": 40,
     "animMs": 320, "sample": "Energy in every word"},

    # ---------------- letters
    {"id": "rainbow", "name": "Rainbow Letters", "family": "Letters", "font": "lilita", "size": 0.085, "maxWords": 3,
     "letters": {"colors": ["#FF5A5A", "#FFB23D", "#FFE14D", "#5CFF8A", "#3CC8FF", "#B37CFF"], "jitter": 9, "lift": 4},
     "shadow": SOFT, "anim": "drop", "stagger": 30, "sample": "Build with CutPilot"},
    {"id": "comic", "name": "Comic", "family": "Letters", "case": "upper", "font": "bangers", "size": 0.09, "color": Y,
     "letters": {"jitter": 6, "lift": 3}, "outline": 0.005, "depth": 0.006, "depthColor": "#C0392B", "anim": "bounce",
     "stagger": 25, "maxWords": 3, "sample": "Boom goes the edit"},
    {"id": "typewriter", "name": "Typewriter", "family": "Letters", "font": "consolas", "size": 0.06, "color": "#F2F2F2",
     "letters": {}, "anim": "none", "stagger": 45, "shadow": SOFT, "sample": "Every moment looks better"},
    {"id": "cream-spaced", "name": "Retro Cream", "family": "Letters", "case": "upper", "font": "bebas", "size": 0.1,
     "color": "#F5DEB3", "tracking": 0.08, "letters": {}, "anim": "rise", "stagger": 40, "shadow": SOFT,
     "sample": "CutPilot"},

    # ---------------- curves & motion
    {"id": "arc", "name": "Arc", "family": "Curve", "layout": "curve", "curve": 70, "case": "upper", "font": "lilita",
     "size": 0.07, "color": Y, "outline": 0.004, "shadow": SOFT, "anim": "pop", "stagger": 30, "maxWords": 4,
     "sample": "CutPilot steals the show"},
    {"id": "shake", "name": "Shout", "family": "Motion", "case": "upper", "font": "luckiest", "size": 0.085,
     "color": "#C6FF3D", "outline": 0.006, "anim": "shake", "stagger": 40, "maxWords": 3, "sample": "This just works"},
    {"id": "stretch", "name": "Stretch", "family": "Motion", "case": "upper", "font": "anton", "size": 0.09,
     "shadow": SOFT, "anim": "stretch", "stagger": 55, "maxWords": 4, "sample": "Big moves only"},
    {"id": "spin", "name": "Spin In", "family": "Motion", "font": "poppins-black", "size": 0.075, "color": P,
     "shadow": SOFT, "anim": "spin", "stagger": 60, "maxWords": 4, "sample": "Words that spin in"},

    # ---------------- clean & single word
    {"id": "clean", "name": "Clean Subtitle", "family": "Clean", "font": "poppins-semi", "size": 0.055, "shadow": 0.005,
     "anim": "rise", "maxWords": 7, "y": 0.82, "animMs": 260, "sample": "Simple captions that just read well"},
    {"id": "minimal-lower", "name": "Minimal", "family": "Clean", "case": "lower", "font": "poppins-med", "size": 0.06,
     "shadow": 0.004, "anim": "split", "stagger": 40, "animMs": 320, "sample": "Quiet captions for calm videos"},
    {"id": "one-word", "name": "One Word", "family": "Single", "layout": "one", "reveal": "one", "case": "upper",
     "font": "anton", "size": 0.16, "shadow": SOFT, "outline": 0.004, "anim": "zoom", "animMs": 160,
     "sample": "One word at a time"},
    {"id": "one-word-color", "name": "One Word Color", "family": "Single", "layout": "one", "reveal": "one",
     "case": "upper", "font": "poppins-black", "size": 0.13, "color": Y, "shadow": SOFT, "anim": "pop",
     "sample": "Short punchy words win"},
]

# ---------------- v0.7 additions
PRESETS += [
    # stack lockups
    {"id": "mint-stack", "name": "Mint Stack", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 6,
     "font": "poppins-xbold", "size": 0.05, "emph": {"pick": "longest", "font": "poppins-black", "size": 2.4,
     "color": "#3DFFC0"}, "shadow": SOFT, "anim": "rise", "animMs": 280, "stagger": 60, "sample": "Fresh ideas every single day"},
    {"id": "purple-impact", "name": "Purple Impact", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 5,
     "case": "upper", "font": "anton", "size": 0.08, "lead": 0.06, "emph": {"pick": "longest", "font": "anton",
     "size": 1.6, "color": V}, "shadow": SOFT, "anim": "whip", "animMs": 260, "stagger": 70, "sample": "This changes everything forever"},
    {"id": "orange-hero", "name": "Orange Hero", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 6,
     "font": "poppins-semi", "size": 0.05, "emph": {"pick": "longest", "font": "luckiest", "size": 2.4, "color": O},
     "shadow": SOFT, "anim": "bounce", "stagger": 55, "sample": "Cook something amazing tonight"},
    {"id": "white-giant", "name": "White Giant", "family": "Stack", "layout": "stack", "lockup": True, "maxWords": 6,
     "case": "upper", "font": "bebas", "size": 0.06, "tracking": 0.05, "emph": {"pick": "longest", "font": "anton",
     "size": 2.5}, "shadow": SOFT, "anim": "block", "animMs": 320, "stagger": 0, "sample": "The biggest moment of the year"},
    # keyword
    {"id": "pink-active", "name": "Pink Current", "family": "Keyword", "font": "poppins-black", "size": 0.075,
     "active": {"color": P, "scale": 1.1}, "shadow": SOFT, "anim": "pop", "stagger": 40, "sample": "Every word pops in pink"},
    {"id": "cyan-box", "name": "Cyan Box", "family": "Keyword", "case": "upper", "font": "archivo", "size": 0.065,
     "active": {"color": "#062A33", "box": C, "boxPad": 0.2, "boxRadius": 0.14}, "shadow": SOFT, "anim": "pop",
     "stagger": 40, "maxWords": 4, "sample": "Follow each word here"},
    {"id": "red-pill", "name": "Red Pill", "family": "Keyword", "font": "poppins-black", "size": 0.07,
     "active": {"box": R, "boxPad": 0.25, "boxRadius": 0.5}, "shadow": SOFT, "anim": "rise", "animMs": 240,
     "sample": "Words light up in red"},
    {"id": "gold-karaoke", "name": "Gold Karaoke", "family": "Keyword", "font": "luckiest", "size": 0.08,
     "active": {"color": GOLD, "persist": True}, "outline": 0.005, "shadow": 0.004, "anim": "none",
     "sample": "Sing it word by word"},
    {"id": "underline-yellow", "name": "Yellow Keyword", "family": "Keyword", "case": "upper", "font": "poppins-black",
     "size": 0.07, "emph": {"pick": "longest", "color": Y, "size": 1.15}, "shadow": SOFT, "anim": "split",
     "animMs": 300, "stagger": 40, "sample": "The secret ingredient is love"},
    # mix
    {"id": "caveat-mix", "name": "Handwritten Mix", "family": "Mix", "layout": "stack", "lockup": True,
     "font": "caveat", "size": 0.07, "emph": {"pick": "longest", "font": "poppins-black", "size": 1.8, "color": "#FFFFFF"},
     "color": "#FFE7A3", "shadow": SOFT, "anim": "blur", "animMs": 320, "stagger": 70, "sample": "Little notes about big ideas"},
    {"id": "marker-mix", "name": "Marker Mix", "family": "Mix", "layout": "stack", "font": "poppins-semi", "size": 0.05,
     "emph": {"pick": "longest", "font": "marker", "size": 2.2, "color": G}, "shadow": SOFT, "anim": "drop",
     "stagger": 60, "sample": "Draw attention to the point"},
    # boxes
    {"id": "white-strip", "name": "White Strip", "family": "Box", "font": "poppins-black", "size": 0.06, "color": "#111111",
     "box": {"color": "#FFFFFF", "pad": 0.3, "radius": 0.12, "shadow": True}, "reveal": "progressive", "anim": "pop",
     "animMs": 180, "maxWords": 5, "sample": "Clean white strips for every line"},
    {"id": "glass-box", "name": "Glass Box", "family": "Box", "font": "poppins-semi", "size": 0.055,
     "color": "#141414", "box": {"color": "#FFFFFF", "alpha": 0.22, "pad": 0.4, "radius": 0.4, "shadow": True}, "anim": "rise", "animMs": 260,
     "sample": "Soft glass behind your words"},
    {"id": "yellow-tape", "name": "Yellow Tape", "family": "Box", "case": "upper", "font": "bebas", "size": 0.085,
     "color": "#111111", "box": {"color": Y, "pad": 0.25, "rotate": [-3, 3], "torn": True, "shadow": True},
     "reveal": "progressive", "anim": "pop", "animMs": 180, "maxWords": 4, "sample": "Do not miss this part"},
    # depth & glow
    {"id": "depth-pink", "name": "Pink Depth", "family": "Depth", "case": "upper", "font": "luckiest", "size": 0.075,
     "color": "#FFD1EC", "depth": 0.01, "depthColor": "#8E1D5A", "anim": "bounce", "stagger": 60, "maxWords": 4,
     "sample": "Big fun energy"},
    {"id": "green-glow", "name": "Green Glow", "family": "Glow", "font": "poppins-black", "size": 0.072,
     "color": "#F2FFF4", "glow": 0.02, "glowColor": "#2BFF6A", "anim": "glitch", "animMs": 320, "stagger": 40,
     "sample": "Glowing words for night shots"},
    {"id": "gold-glow", "name": "Gold Glow", "family": "Glow", "case": "upper", "font": "bebas", "size": 0.09,
     "color": "#FFF6DA", "glow": 0.018, "glowColor": GOLD, "tracking": 0.06, "anim": "blur", "animMs": 320,
     "stagger": 40, "sample": "Luxury in every word"},
    # letters & motion
    {"id": "pastel-letters", "name": "Pastel Letters", "family": "Letters", "font": "lilita", "size": 0.085,
     "maxWords": 3, "letters": {"colors": ["#FFB3BA", "#FFDFBA", "#FFFFBA", "#BAFFC9", "#BAE1FF", "#D7BAFF"],
     "jitter": 6, "lift": 3}, "shadow": SOFT, "anim": "pop", "stagger": 30, "sample": "Sweet little moments"},
    {"id": "wave-words", "name": "Wave", "family": "Motion", "font": "poppins-black", "size": 0.075, "color": "#FFFFFF",
     "emph": {"pick": "longest", "color": C}, "shadow": SOFT, "anim": "dance", "stagger": 50, "maxWords": 4,
     "sample": "Words that ride the wave"},
    {"id": "glitch-red", "name": "Glitch", "family": "Motion", "case": "upper", "font": "oswald", "size": 0.085,
     "color": "#FFFFFF", "anim": "glitch", "animMs": 340, "stagger": 50, "maxWords": 4, "shadow": SOFT,
     "sample": "Signal lost and found"},
    # clean & single
    {"id": "clean-bold", "name": "Clean Bold", "family": "Clean", "font": "poppins-black", "size": 0.055,
     "shadow": 0.005, "anim": "rise", "animMs": 240, "maxWords": 6, "y": 0.8, "sample": "Bold captions that read fast"},
    {"id": "one-word-glow", "name": "One Word Glow", "family": "Single", "layout": "one", "reveal": "one",
     "case": "upper", "font": "anton", "size": 0.15, "color": "#FFFFFF", "glow": 0.02, "glowColor": P, "anim": "zoom",
     "animMs": 160, "sample": "Every single word glows"},
]

BY_ID = {p["id"]: p for p in PRESETS}
