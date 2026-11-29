import os
import sys
import io
import re
import json
import time
import math
import wave
import struct
import base64
import random
import textwrap
import subprocess
import urllib.parse
import requests

for pkg in ("yt-dlp", "numpy"):
    try:
        __import__(pkg.replace("-", "_"))
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", pkg], check=False)

import numpy as np
from groq import Groq
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from moviepy.editor import (
    ImageClip,
    AudioFileClip,
    CompositeVideoClip,
    concatenate_videoclips
)

HISTORY_FILE = "story_history.json"
AUDIO_CACHE_PATH = "assets/indila_love_story_ethereal_inst_v7.mp3"

# Real 2026 Free-Pollen Models on gen.pollinations.ai
GEN_POLLINATIONS_MODELS = [
    "flux",
    "zimage",
    "klein"
]
CURRENT_WORKING_MODEL = "flux"

# ==============================================================================
# LOCKED HUSHPANEL SIGNATURE COUPLE DNA (Matches Channel Avatar & Banner 1:1)
# ==============================================================================
HUSHPANEL_BOY_DNA = (
    "tall handsome Korean manhwa young man, tousled windswept jet-black hair with wispy bangs, "
    "sharp piercing violet-grey eyes, pale skin, defined jawline"
)
HUSHPANEL_GIRL_DNA = (
    "delicate stunning Korean manhwa young woman, long wavy dark espresso-black hair with soft wispy bangs, "
    "large luminous rose-violet eyes, gentle rosy blush, delicate silver teardrop earrings"
)

# Fresh rotating character names every video (same iconic faces, new story names!)
COUPLE_NAMES = [
    ("Jihan", "Sera"),
    ("Doyun", "Haerin"),
    ("Taemin", "Yuna"),
    ("Siwoo", "Chaewon"),
    ("Minjae", "Sooyeon"),
    ("Seojun", "Eunbi"),
    ("Jaehyun", "Mina"),
    ("Hyunjin", "Nari"),
    ("Eunwoo", "Jisoo"),
    ("Dohyun", "Yerin"),
    ("Junho", "Hana"),
    ("Yeonjun", "Seoyun"),
    ("Taeoh", "Lina"),
    ("Ren", "Aria"),
    ("Kael", "Elina"),
    ("Kyung", "Bora")
]

NEGATIVE_TAGS = (
    "3d, cgi, photorealistic, waxy skin, blurry, out of focus, text, numbers, words, letters, "
    "speech bubble, thought bubble, watermark, logo, signature, bad anatomy, extra limbs, "
    "lens flare, chest glow, bright starburst, cropped head, extreme close-up, tiny distant figures, "
    "blonde hair, short hair girl, spiky cartoon hair, chibi, multiple boys, multiple girls"
)

# 100% Adult (18+) Korean Manhwa Romance Plots
ROMANCE_PLOTS = [
    "Uncherished fiancée left in the rain on her birthday is rescued and treasured by her fiancé's older brother",
    "University next-door neighbours grow from bickering rivals into a rainy rooftop confession and marriage proposal",
    "Cold university student council president hides his feelings until jealousy makes him confess in the rain",
    "Contract marriage couple with a strict no-love rule fall deeply in love when he tears up the divorce papers",
    "Two commuters on the 7 AM subway train share an umbrella during a thunderstorm and become soulmates",
    "Quiet university art prodigy secretly sketches the woman ignored by her crush, winning her heart under cherry blossoms",
    "Separated childhood friends reunite in college when she recognizes the red ribbon still tied on his wrist",
    "Time-leap romance where a regretful husband wakes up five years earlier in university to cherish his wife from day one",
    "Overworked young CEO pretends to hate coffee breaks just to talk to the shy bakery owner across the street every morning",
    "Bodyguard hired to protect an adult heiress breaks his own strict rules when she cries alone under night fireworks"
]


def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"used_titles": [], "used_plots": [], "used_dialogues": [], "used_couples": [], "total_runs": 0}


def save_history(history):
    history["used_titles"] = history.get("used_titles", [])[-25:]
    history["used_plots"] = history.get("used_plots", [])[-8:]
    history["used_dialogues"] = history.get("used_dialogues", [])[-30:]
    history["used_couples"] = history.get("used_couples", [])[-10:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def load_font(size):
    for p in (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    ):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def ascii_clean(text):
    cleaned = "".join(c for c in str(text) if 32 <= ord(c) <= 126)
    return " ".join(cleaned.split()) or "..."


def clamp_adult_age(raw_age, default_age=21):
    """Enforces guideline-safe adult ages (19 to 29) for top-corner badges."""
    digits = "".join(c for c in str(raw_age) if c.isdigit())
    val = int(digits) if digits else default_age
    return str(max(19, min(29, val)))


def sanitize_scene_tags(raw_tags, fallback):
    """Strips style words, hair-color overrides, age text, and bloat so character DNA stays locked."""
    if not raw_tags:
        return fallback
    cleaned = str(raw_tags).lower()
    # Strip any numeric age patterns like '21yo', '19 years old' so Flux never paints text in the sky!
    cleaned = re.sub(r"\b\d+\s*(yo|y/o|years?\s*old)\b", "", cleaned)
    for banned in (
        "manhwa style", "korean webtoon", "2d anime illustration", "2d anime",
        "3d", "cgi", "realistic", "close-up", "closeup", "blonde", "brown hair",
        "silver hair", "white hair", "red hair", "blue eyes", "green eyes",
        "amber eyes", "ponytail", "short hair", "lens flare", "sparkle burst",
        "child", "kid", "minor", "loli", "shota"
    ):
        cleaned = cleaned.replace(banned, "")
    parts = [p.strip() for p in cleaned.split(",") if len(p.strip()) >= 2]
    return ", ".join(parts[:8]) if parts else fallback


def extract_json_object(raw_text):
    """Safely extracts a JSON object even when wrapped in markdown fences or preamble text."""
    text = str(raw_text or "").strip()
    if "```" in text:
        blocks = text.split("```")
        for blk in blocks:
            candidate = blk.lstrip("jsonJSON").strip()
            if candidate.startswith("{") and candidate.endswith("}"):
                return json.loads(candidate)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start:end + 1])
    return json.loads(text)


# ==============================================================================
# 1. FREE GROQ STORY ARCHITECT (Fresh Couple Names + 2-3 Bubble Scenes)
# ==============================================================================

def pick_fresh_couple_names(history):
    used = set(history.get("used_couples", []))
    avail = [pair for pair in COUPLE_NAMES if f"{pair[0]}&{pair[1]}" not in used] or COUPLE_NAMES
    return random.choice(avail)


def get_free_groq_models(client):
    try:
        all_ids = [m.id for m in client.models.list().data]
    except Exception:
        return ["qwen/qwen3.8-27b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]

    blocked = (
        "gpt-oss", "whisper", "orpheus", "canopylabs", "guard", "tts",
        "playai", "embed", "vision", "audio", "speech", "safeguard", "allam"
    )
    valid = [m for m in all_ids if not any(b in m.lower() for b in blocked)]

    priority = [
        "qwen/qwen3.8-27b",
        "qwen/qwen3-32b",
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "gemma2-9b-it",
        "llama3-70b-8192",
        "llama3-8b-8192"
    ]
    ordered = [p for p in priority if p in valid]
    for m in valid:
        if m not in ordered:
            ordered.append(m)
    return ordered or ["qwen/qwen3.8-27b"]


def normalize_scene_bubbles(scene):
    """
    Normalizes scene bubbles into an ordered list of 2-3 bubble dicts:
    [{"speaker": "boy"|"girl", "mode": "speech"|"thought"|"whisper"|"shout", "text": "..."}]
    Also guarantees 'male_line' and 'female_line' exist for upload_script.py compatibility.
    """
    bubbles = []
    raw_list = scene.get("bubbles")
    if isinstance(raw_list, list) and len(raw_list) >= 2:
        for b in raw_list[:3]:
            sp = str(b.get("speaker", "boy")).lower().strip()
            sp = "girl" if sp in ("girl", "female", "her", "she", "right") else "boy"
            md = str(b.get("mode", "speech")).lower().strip()
            if md not in ("speech", "thought", "whisper", "shout"):
                md = "speech"
            txt = ascii_clean(b.get("text", ""))
            if txt and txt != "...":
                bubbles.append({"speaker": sp, "mode": md, "text": txt})

    if len(bubbles) < 2:
        bubbles = []
        if scene.get("male_line"):
            bubbles.append({
                "speaker": "boy",
                "mode": str(scene.get("male_mode", "speech")).lower(),
                "text": ascii_clean(scene["male_line"])
            })
        if scene.get("female_line"):
            bubbles.append({
                "speaker": "girl",
                "mode": str(scene.get("female_mode", "thought")).lower(),
                "text": ascii_clean(scene["female_line"])
            })
        if scene.get("third_line"):
            sp3 = str(scene.get("third_speaker", "girl")).lower().strip()
            sp3 = "girl" if sp3 in ("girl", "female", "her", "right") else "boy"
            bubbles.append({
                "speaker": sp3,
                "mode": str(scene.get("third_mode", "thought")).lower(),
                "text": ascii_clean(scene["third_line"])
            })

    # Sync legacy male_line / female_line fields so upload_script.py works seamlessly
    boy_lines = [b["text"] for b in bubbles if b["speaker"] == "boy"]
    girl_lines = [b["text"] for b in bubbles if b["speaker"] == "girl"]
    if boy_lines and not scene.get("male_line"):
        scene["male_line"] = boy_lines[0]
    if girl_lines and not scene.get("female_line"):
        scene["female_line"] = girl_lines[0]

    scene["bubbles"] = bubbles[:3]
    return scene


def generate_procedural_story(history, chosen_plot, boy_name, girl_name):
    ep = history.get("total_runs", 0) + 1
    used_titles = set(history.get("used_titles", []))

    templates = [
        {
            "trope": "Rescued By His Older Brother",
            "title": f"Left In The Rain… Until {boy_name} Stepped In ☔💔 #Shorts #manhwa #lovestory",
            "scenes": [
                {
                    "male_age": "24", "female_age": "20",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": f"{girl_name}, why are you soaking wet?"},
                        {"speaker": "girl", "mode": "whisper", "text": "Your brother forgot my birthday again..."}
                    ],
                    "scene_tags": "black high-collar trench coat, soft lavender blouse, heavy evening rain, glowing city streetlamps, concerned gaze, teardrops"
                },
                {
                    "male_age": "24", "female_age": "20",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "Take my umbrella. Come with me."},
                        {"speaker": "girl", "mode": "thought", "text": "Why is his gaze so warm?"},
                        {"speaker": "boy", "mode": "thought", "text": "I will never let her cry alone."}
                    ],
                    "scene_tags": "black tailored coat, white blouse, sharing black umbrella, falling rain, neon city bokeh, standing close"
                },
                {
                    "male_age": "24", "female_age": "20",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "I bought the cake he forgot."},
                        {"speaker": "girl", "mode": "thought", "text": "No one ever treasured me like this..."}
                    ],
                    "scene_tags": "crisp dark shirt, pastel cardigan, glowing birthday candles on table, warm penthouse interior, gentle smile"
                },
                {
                    "male_age": "25", "female_age": "21",
                    "bubbles": [
                        {"speaker": "boy", "mode": "shout", "text": "Step back! You lost your chance!"},
                        {"speaker": "girl", "mode": "thought", "text": f"{boy_name} stood right in front of me..."}
                    ],
                    "scene_tags": "tailored black suit, elegant silk dress, grand lobby chandelier light, protective posture, holding her hand"
                },
                {
                    "male_age": "25", "female_age": "21",
                    "bubbles": [
                        {"speaker": "boy", "mode": "whisper", "text": "I loved you in silence for years."},
                        {"speaker": "girl", "mode": "speech", "text": f"Stay with me, {boy_name}. Never let go."},
                        {"speaker": "girl", "mode": "thought", "text": "My heart beats only for him."}
                    ],
                    "scene_tags": "black coat, sheer lavender blouse, midnight balcony, starry sky, glowing skyline, gently cupping her cheek"
                },
                {
                    "male_age": "26", "female_age": "22",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": f"Marry me, {girl_name}. Be my forever."},
                        {"speaker": "girl", "mode": "speech", "text": "Yes! Only you, always."}
                    ],
                    "scene_tags": "dark formal blazer, cream dress, cherry blossom petals drifting, twilight sky, holding velvet ring box, happy tears"
                },
                {
                    "male_age": "27", "female_age": "23",
                    "bubbles": [
                        {"speaker": "boy", "mode": "thought", "text": "I will guard her smile forever."},
                        {"speaker": "girl", "mode": "thought", "text": "Losing the wrong one led me to you."}
                    ],
                    "scene_tags": "black wedding tuxedo, white lace bridal dress and veil, warm golden sunset garden, tender embrace, floating rose petals"
                }
            ]
        },
        {
            "trope": "Contract Marriage to Obsessive Devotion",
            "title": f"She Signed Divorce Papers… {boy_name} Tore Them Apart 💔🔥 #Shorts #manhwa #lovestory",
            "scenes": [
                {
                    "male_age": "25", "female_age": "21",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "Remember our rule. Never fall in love."},
                        {"speaker": "girl", "mode": "thought", "text": "Why does his cold voice hurt so much?"}
                    ],
                    "scene_tags": "black tailored suit, ivory silk blouse, moonlight office window, serious cool expression, quiet tension"
                },
                {
                    "male_age": "25", "female_age": "21",
                    "bubbles": [
                        {"speaker": "boy", "mode": "thought", "text": "She waited up for me again..."},
                        {"speaker": "girl", "mode": "whisper", "text": f"{boy_name}, you're finally home."}
                    ],
                    "scene_tags": "unbuttoned black collar coat, soft knit cardigan, warm living room lamp light, draping coat over her shoulders"
                },
                {
                    "male_age": "25", "female_age": "21",
                    "bubbles": [
                        {"speaker": "girl", "mode": "whisper", "text": "I signed the divorce papers for you."},
                        {"speaker": "boy", "mode": "thought", "text": "She thinks I want her to leave?!"}
                    ],
                    "scene_tags": "dark trench coat, lavender blouse, rain outside tall glass windows, holding white envelope, teary eyes"
                },
                {
                    "male_age": "25", "female_age": "21",
                    "bubbles": [
                        {"speaker": "boy", "mode": "shout", "text": f"I'm tearing this up, {girl_name}!"},
                        {"speaker": "girl", "mode": "thought", "text": "His hands are actually shaking..."},
                        {"speaker": "boy", "mode": "speech", "text": "You are not leaving my side."}
                    ],
                    "scene_tags": "black suit jacket, torn paper drifting in air, dramatic stormy twilight window, pulling her close by the wrist"
                },
                {
                    "male_age": "26", "female_age": "22",
                    "bubbles": [
                        {"speaker": "boy", "mode": "whisper", "text": "The contract was my excuse to keep you."},
                        {"speaker": "girl", "mode": "speech", "text": "You loved me from day one?"}
                    ],
                    "scene_tags": "black coat, white lace blouse, rainy street glow, sharing dark umbrella, tender forehead touch, blushing"
                },
                {
                    "male_age": "26", "female_age": "22",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "No more contracts. Marry me for real."},
                        {"speaker": "girl", "mode": "speech", "text": f"Only if you never let go, {boy_name}."}
                    ],
                    "scene_tags": "midnight rooftop balcony, city bokeh lights, floating rose petals, holding diamond ring, emotional smiles"
                },
                {
                    "male_age": "27", "female_age": "23",
                    "bubbles": [
                        {"speaker": "boy", "mode": "thought", "text": "She was my only weakness from the start."},
                        {"speaker": "girl", "mode": "thought", "text": "His cold mask melted only for me."}
                    ],
                    "scene_tags": "black tuxedo, white wedding gown, night fireworks over balcony, warm romantic embrace, glowing eyes"
                }
            ]
        }
    ]

    picked = random.choice(templates)
    title = picked["title"]
    if title in used_titles:
        title = f"{picked['trope']} ❤️✨ Ep.{ep} #Shorts #manhwa #lovestory"

    scenes = [normalize_scene_bubbles(dict(sc)) for sc in picked["scenes"]]
    return {
        "trope": picked["trope"],
        "plot_used": chosen_plot,
        "boy_name": boy_name,
        "girl_name": girl_name,
        "video_title": title,
        "scenes": scenes
    }


def generate_story(history):
    used_plots = history.get("used_plots", [])[-5:]
    used_titles = history.get("used_titles", [])[-10:]
    used_lines = history.get("used_dialogues", [])[-12:]
    boy_name, girl_name = pick_fresh_couple_names(history)

    custom_topic = os.getenv("CUSTOM_STORY_THEME", "").strip()
    if custom_topic:
        chosen_plot = custom_topic
    else:
        candidates = [p for p in ROMANCE_PLOTS if p not in used_plots] or ROMANCE_PLOTS
        chosen_plot = random.choice(candidates)

    nonce = f"{int(time.time())}-{random.randint(1000, 9999)}"

    sys_msg = (
        "You are an elite Korean Manhwa romance director for HushPanel. "
        "Write an emotional 7-scene adult romance Short (ages 19 to 28) featuring unspoken thoughts vs spoken words. "
        "Output strictly valid, compact JSON."
    )
    usr_msg = f"""Create a brand-new 7-scene Korean Manhwa romance Short (MUST have 7 scenes).
Seed: {nonce} | Couple Names: Male="{boy_name}", Female="{girl_name}"
Plot: "{chosen_plot}"
Avoid titles: {json.dumps(used_titles[-5:])}
Avoid lines: {json.dumps(used_lines[-8:])}

RULES:
1. All ages must be between 19 and 28. Use {boy_name} and {girl_name} naturally in a couple lines.
2. Each scene has a "bubbles" array with 2 bubbles (or 3 bubbles on 2 dramatic climax scenes!) showing spoken words vs inner thoughts:
   - "speaker": "boy" or "girl"
   - "mode": "speech" (spoken), "thought" (unspoken inner thought), "whisper" (shy/soft), or "shout" (intense/jealous)
   - "text": 4 to 7 punchy English words.
3. "scene_tags": 5-7 short tags for outfits, action, location, and mood lighting ONLY.
   DO NOT specify hair color, eye color, age numbers, or style names (the visual leads are already locked).

JSON Schema:
{{
  "trope": "Short 4-word trope title",
  "video_title": "Emotional title with emojis #Shorts #manhwa #lovestory",
  "scenes": [
    {{
      "male_age": "24",
      "female_age": "20",
      "bubbles": [
        {{"speaker": "boy", "mode": "speech", "text": "Take my umbrella right now."}},
        {{"speaker": "girl", "mode": "thought", "text": "He actually came back for me..."}}
      ],
      "scene_tags": "black high-collar trench coat, soft lavender blouse, sharing black umbrella, midnight rain, glowing city bokeh"
    }}
  ]
}}"""

    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            client = Groq(api_key=groq_key)
            for model in get_free_groq_models(client)[:4]:
                try:
                    print(f"[STORY] Requesting 7-scene HushPanel script ({boy_name} & {girl_name}) via Groq ({model})...")
                    res = client.chat.completions.create(
                        model=model,
                        messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": usr_msg}],
                        response_format={"type": "json_object"},
                        max_tokens=940,
                        temperature=0.84
                    )
                    data = extract_json_object(res.choices[0].message.content)
                    if len(data.get("scenes", [])) >= 6:
                        data["plot_used"] = chosen_plot
                        data["boy_name"] = boy_name
                        data["girl_name"] = girl_name
                        data["scenes"] = [normalize_scene_bubbles(sc) for sc in data["scenes"][:8]]
                        print(f"✅ Story Ready ({len(data['scenes'])} scenes, {boy_name} & {girl_name}): {data.get('video_title')}")
                        return data
                except Exception as e:
                    print(f"⚠️ Groq {model} skipped ({e})")
                    time.sleep(2)
        except Exception:
            pass

    return generate_procedural_story(history, chosen_plot, boy_name, girl_name)


# ==============================================================================
# 2. HUSHPANEL MASTER MANHWA IMAGE ENGINE (Same Boy & Girl + Centered Framing)
# ==============================================================================

def build_hushpanel_manhwa_prompt(scene):
    """
    Locks the exact HushPanel signature couple (avatar + banner leads) in every scene,
    with centered balanced waist-up framing and ZERO numeric age tokens so no stray text is painted.
    """
    clean_scene = sanitize_scene_tags(
        scene.get("scene_tags", ""),
        "black tailored coat, soft lavender blouse, romantic night rain, glowing bokeh, tender gaze"
    )

    tags = [
        "manhwa style",
        "high-end modern Korean romance manhwa illustration",
        "crisp fine black ink lineart",
        "rich painterly cel-shading",
        "subtle cool-blue and warm-rose rim lighting",
        "1boy on left",
        "1girl on right",
        HUSHPANEL_BOY_DNA,
        HUSHPANEL_GIRL_DNA,
        clean_scene,
        "balanced waist-up medium two-shot",
        "both characters centered vertically in middle of frame",
        "natural eye-level composition",
        "clean atmospheric background",
        "sharp focus",
        "masterpiece"
    ]
    return ", ".join(tags)


def measure_sharpness(pil_img):
    """Computes Laplacian edge variance to reject blurry/smeared frames."""
    gray = np.array(pil_img.convert("L").resize((540, 960)), dtype=np.float32)
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1] + gray[2:, 1:-1]
        + gray[1:-1, :-2] + gray[1:-1, 2:]
    )
    return float(np.var(lap))


def evaluate_artwork_bytes(raw_bytes):
    if not raw_bytes or len(raw_bytes) < 16000:
        return False, 0.0, None
    try:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        w, h = im.size
        if w < 450 or h < 600:
            return False, 0.0, None
        arr = np.array(im, dtype=np.float32)
        if np.std(arr) < 22.0:
            return False, 0.0, None
        sharpness = measure_sharpness(im)
        return True, sharpness, im
    except Exception:
        return False, 0.0, None


def finalize_vertical_art(pil_img, out_path):
    """Trims bottom 3.5% watermark margin, center-fits to 1080x1920 cleanly with zero stretching."""
    w, h = pil_img.size
    cropped = pil_img.crop((int(w * 0.018), int(h * 0.005), int(w * 0.982), int(h * 0.965)))
    cw, ch = cropped.size

    target_ratio = 1080.0 / 1920.0
    cur_ratio = cw / float(ch)
    if abs(cur_ratio - target_ratio) > 0.02:
        if cur_ratio > target_ratio:
            nw = int(ch * target_ratio)
            left = (cw - nw) // 2
            cropped = cropped.crop((left, 0, left + nw, ch))
        else:
            nh = int(cw / target_ratio)
            top = max(0, (ch - nh) // 3)
            cropped = cropped.crop((0, top, cw, top + nh))

    fitted = cropped.resize((1080, 1920), Image.LANCZOS)
    fitted = fitted.filter(ImageFilter.UnsharpMask(radius=1.0, percent=112, threshold=3))
    fitted = ImageEnhance.Color(fitted).enhance(1.06)
    fitted.save(out_path, "JPEG", quality=96)
    return out_path


def render_scene_image(session, scene, story_seed, idx, total, out_path):
    """Renders crisp 9:16 HushPanel Manhwa art via gen.pollinations.ai with sharpness gating."""
    global CURRENT_WORKING_MODEL
    pos_prompt = build_hushpanel_manhwa_prompt(scene)
    enc_pos = urllib.parse.quote(pos_prompt)
    enc_neg = urllib.parse.quote(NEGATIVE_TAGS)
    api_key = os.getenv("POLLINATIONS_API_KEY", "").strip()

    if idx > 0:
        time.sleep(5.0)

    trial_models = [CURRENT_WORKING_MODEL] + [m for m in GEN_POLLINATIONS_MODELS if m != CURRENT_WORKING_MODEL]
    print(f"[MANHWA-GEN] Scene {idx + 1}/{total} | Prompt: {pos_prompt[:140]}...")

    best_img = None
    best_sharpness = -1.0
    best_label = ""

    attempts = []
    if api_key:
        for i, m in enumerate(trial_models):
            seed = story_seed + idx if i == 0 else story_seed + (idx * 73) + i
            attempts.append((
                f"gen:{m}",
                f"https://gen.pollinations.ai/image/{enc_pos}"
                f"?model={urllib.parse.quote(m)}&width=768&height=1344"
                f"&seed={seed}&negative_prompt={enc_neg}&nologo=true&enhance=false",
                {"Authorization": f"Bearer {api_key}"}
            ))
        attempts.append((
            f"gen:{trial_models[0]}-retry",
            f"https://gen.pollinations.ai/image/{enc_pos}"
            f"?model={urllib.parse.quote(trial_models[0])}&width=768&height=1344"
            f"&seed={story_seed + (idx * 131) + 19}&negative_prompt={enc_neg}&nologo=true&enhance=false",
            {"Authorization": f"Bearer {api_key}"}
        ))
    else:
        print("   ⚠️ POLLINATIONS_API_KEY missing; falling back to public endpoint.")

    attempts.append((
        "legacy-fallback",
        f"https://image.pollinations.ai/prompt/{enc_pos}"
        f"?width=768&height=1344&seed={story_seed + idx}&negative_prompt={enc_neg}&nologo=true&enhance=false",
        {}
    ))

    for step_idx, (label, url, extra_headers) in enumerate(attempts):
        try:
            res = session.get(url, headers=extra_headers, timeout=85)
            ctype = res.headers.get("Content-Type", "")
            if res.status_code == 200 and "image" in ctype:
                ok, sharpness, pil_im = evaluate_artwork_bytes(res.content)
                if ok and pil_im is not None:
                    print(f"   ↳ Received '{label}' | Sharpness={sharpness:.1f}")
                    if sharpness > best_sharpness:
                        best_sharpness = sharpness
                        best_img = pil_im
                        best_label = label

                    if sharpness >= 65.0:
                        if label.startswith("gen:"):
                            CURRENT_WORKING_MODEL = label.split(":")[1].split("-")[0]
                        finalize_vertical_art(pil_im, out_path)
                        print(f"✅ Scene {idx + 1}/{total} crisp art saved ({label}, sharp={sharpness:.1f}) -> {out_path}")
                        return True
                    else:
                        print(f"   ⚠️ Too blurry (sharp={sharpness:.1f} < 65). Trying sharper model...")
                        time.sleep(4)
                        continue

            wait_s = 10 + (step_idx * 3)
            print(f"   ⏳ '{label}' returned HTTP {res.status_code}. Waiting {wait_s}s...")
            time.sleep(wait_s)
        except Exception as e:
            print(f"   ⏳ Network retry on '{label}' ({e}). Waiting 8s...")
            time.sleep(8)

    if best_img is not None:
        finalize_vertical_art(best_img, out_path)
        print(f"✅ Scene {idx + 1}/{total} saved best take ({best_label}, sharp={best_sharpness:.1f}) -> {out_path}")
        return True

    return False


# ==============================================================================
# 3. SEMANTIC VISION LANDMARKS + 360° MULTI-ZONE INTEGRAL-IMAGE BUBBLE SOLVER
# ==============================================================================

def get_groq_vision_models(client):
    """Finds active free-tier Groq Vision models (Llama-4 Scout / Maverick)."""
    try:
        all_ids = [m.id for m in client.models.list().data]
    except Exception:
        return ["meta-llama/llama-4-scout-17b-16e-instruct"]

    preferred = [
        "meta-llama/llama-4-scout-17b-16e-instruct",
        "meta-llama/llama-4-maverick-17b-128e-instruct"
    ]
    ordered = [p for p in preferred if p in all_ids]
    for m in all_ids:
        if ("vision" in m.lower() or "llama-4" in m.lower()) and "guard" not in m.lower():
            if m not in ordered:
                ordered.append(m)
    return ordered


def infer_body_box_from_head(head_box):
    """Builds a tight anatomical torso keep-out box directly below the detected head."""
    hx1, hy1, hx2, hy2 = head_box
    hw = hx2 - hx1
    cx = (hx1 + hx2) * 0.5
    half_shoulder = max(95, int(hw * 0.72))
    bx1 = max(0, int(cx - half_shoulder))
    bx2 = min(1080, int(cx + half_shoulder))
    by1 = max(0, hy2 - 10)
    by2 = 1920
    return (bx1, by1, bx2, by2)


def detect_landmarks_with_vision_ai(img_path):
    """
    Uses Groq Vision LLM (WITHOUT restrictive json_object flag that breaks multimodal calls)
    to locate exact head boxes, body boxes, and mouth points for both the male and female lead.
    """
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not groq_key:
        return None

    try:
        with Image.open(img_path) as im:
            thumb = im.convert("RGB").resize((360, 640), Image.LANCZOS)
            buf = io.BytesIO()
            thumb.save(buf, format="JPEG", quality=82)
            b64_str = base64.b64encode(buf.getvalue()).decode("utf-8")

        client = Groq(api_key=groq_key)
        vision_models = get_groq_vision_models(client)
        if not vision_models:
            return None

        prompt = (
            "Look carefully at this 9:16 Korean manhwa illustration showing ONE male character and ONE female character. "
            "Identify which character is the male (short black hair, masculine jawline) and which is the female (long wavy hair). "
            "Return their bounding boxes in normalized 0..1000 coordinates where (0,0) is top-left and (1000,1000) is bottom-right. "
            "Include full hair & chin inside head boxes, and shoulders/torso inside body boxes. "
            "Output ONLY raw JSON with no extra text:\n"
            '{"boy_head":[x1,y1,x2,y2],"boy_body":[x1,y1,x2,y2],"boy_mouth":[mx,my],'
            '"girl_head":[x1,y1,x2,y2],"girl_body":[x1,y1,x2,y2],"girl_mouth":[mx,my]}'
        )

        for v_model in vision_models[:2]:
            try:
                res = client.chat.completions.create(
                    model=v_model,
                    messages=[{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_str}"}}
                        ]
                    }],
                    max_tokens=280,
                    temperature=0.0
                )
                data = extract_json_object(res.choices[0].message.content)

                bh = data.get("boy_head")
                gh = data.get("girl_head")
                if not (isinstance(bh, list) and len(bh) == 4 and isinstance(gh, list) and len(gh) == 4):
                    continue

                def to_px_box(b, min_w=70, min_h=80):
                    # Handle either 0..1000 normalized OR 0..1 normalized gracefully
                    vals = [float(v) for v in b]
                    scale_x = 1080.0 if max(vals) <= 1.5 else 1.08
                    scale_y = 1920.0 if max(vals) <= 1.5 else 1.92
                    x1 = max(0, min(1060, int(round(vals[0] * scale_x))))
                    y1 = max(0, min(1880, int(round(vals[1] * scale_y))))
                    x2 = max(x1 + min_w, min(1080, int(round(vals[2] * scale_x))))
                    y2 = max(y1 + min_h, min(1920, int(round(vals[3] * scale_y))))
                    return (x1, y1, x2, y2)

                def to_px_pt(pt, box):
                    if isinstance(pt, list) and len(pt) == 2:
                        vals = [float(v) for v in pt]
                        sx = 1080.0 if max(vals) <= 1.5 else 1.08
                        sy = 1920.0 if max(vals) <= 1.5 else 1.92
                        mx = max(box[0], min(box[2], int(round(vals[0] * sx))))
                        my = max(box[1], min(box[3], int(round(vals[1] * sy))))
                        return (mx, my)
                    return ((box[0] + box[2]) // 2, int(box[1] + (box[3] - box[1]) * 0.72))

                b_head = to_px_box(bh)
                g_head = to_px_box(gh)
                b_cx = (b_head[0] + b_head[2]) // 2
                g_cx = (g_head[0] + g_head[2]) // 2

                # Reject degenerate collapsed detections
                if abs(b_cx - g_cx) < 95:
                    continue

                bb_raw = data.get("boy_body")
                gb_raw = data.get("girl_body")
                b_body = to_px_box(bb_raw, 120, 200) if (isinstance(bb_raw, list) and len(bb_raw) == 4) else infer_body_box_from_head(b_head)
                g_body = to_px_box(gb_raw, 120, 200) if (isinstance(gb_raw, list) and len(gb_raw) == 4) else infer_body_box_from_head(g_head)

                return {
                    "boy_box": b_head,
                    "boy_body": b_body,
                    "boy_mouth": to_px_pt(data.get("boy_mouth"), b_head),
                    "girl_box": g_head,
                    "girl_body": g_body,
                    "girl_mouth": to_px_pt(data.get("girl_mouth"), g_head),
                    "source": f"vision:{v_model}"
                }
            except Exception as ve:
                print(f"   ⚠️ Vision model {v_model} skipped ({ve})")
                continue
    except Exception as e:
        print(f"   ⚠️ Vision setup skipped ({e})")
    return None


def detect_landmarks_cv_fallback(img_path):
    """
    Upper-Face-Cluster CV Detector (ignores lower hands/arms by locating the highest dense
    face band in each half of the frame).
    """
    b_def = (175, 420, 415, 760)
    g_def = (655, 470, 895, 810)
    fallback = {
        "boy_box": b_def,
        "boy_body": infer_body_box_from_head(b_def),
        "boy_mouth": (320, 675),
        "girl_box": g_def,
        "girl_body": infer_body_box_from_head(g_def),
        "girl_mouth": (740, 725),
        "source": "cv-default"
    }
    try:
        with Image.open(img_path) as im:
            rgb = np.array(im.convert("RGB").resize((1080, 1920)), dtype=np.float32)

        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        skin_mask = (
            (r > 155) & (g > 110) & (b > 85) &
            ((r - g) > 8) & ((r - b) > 16) & ((r - b) < 125) &
            (g > b)
        )
        y_min, y_max = 100, 1200

        def scan_upper_face(x_start, x_end, is_left):
            sub = skin_mask[y_min:y_max, x_start:x_end]
            row_counts = np.sum(sub, axis=1)
            # Find the uppermost contiguous dense skin band (face, not hands!)
            dense_rows = np.where(row_counts >= 22)[0]
            if len(dense_rows) < 25:
                return None

            face_top_rel = int(dense_rows[0])
            face_bot_rel = min(y_max - y_min - 1, face_top_rel + 290)
            face_patch = sub[face_top_rel:face_bot_rel, :]
            ys, xs = np.where(face_patch)
            if len(ys) < 300:
                return None

            fx1 = int(x_start + np.percentile(xs, 10))
            fx2 = int(x_start + np.percentile(xs, 90))
            fy1 = int(y_min + face_top_rel + np.percentile(ys, 8))
            fy2 = int(y_min + face_top_rel + np.percentile(ys, 88))

            fw = max(130, min(310, fx2 - fx1))
            fh = max(140, min(320, fy2 - fy1))
            cx = int(x_start + np.median(xs))

            hx1 = max(20, cx - int(fw * 0.65))
            hx2 = min(1060, cx + int(fw * 0.65))
            hy1 = max(20, fy1 - int(fh * 0.48))
            hy2 = min(1400, fy2 + int(fh * 0.12))

            shift = int(fw * 0.14) if is_left else -int(fw * 0.14)
            mx = max(hx1 + 10, min(hx2 - 10, cx + shift))
            my = max(hy1 + 20, min(hy2 - 10, fy1 + int(fh * 0.72)))
            hbox = (hx1, hy1, hx2, hy2)
            return hbox, infer_body_box_from_head(hbox), (mx, my)

        left_res = scan_upper_face(30, 535, True)
        right_res = scan_upper_face(545, 1050, False)
        if left_res:
            fallback["boy_box"], fallback["boy_body"], fallback["boy_mouth"] = left_res
            fallback["source"] = "cv-face-cluster"
        if right_res:
            fallback["girl_box"], fallback["girl_body"], fallback["girl_mouth"] = right_res
            fallback["source"] = "cv-face-cluster"
    except Exception:
        pass
    return fallback


def align_couple_full_bleed(img_path):
    """
    1. Detects exact Boy & Girl head + body landmarks via Vision AI (with CV fallback).
    2. If Boy was generated on the right side, mirrors the clean text-free artwork horizontally
       so Boy is ALWAYS Left (Blue Age) and Girl ALWAYS Right (Pink Age) — zero speaker swaps!
    3. NEVER pastes an artificial top color bar seam; keeps full-bleed art 100% crisp & natural.
    """
    lm = detect_landmarks_with_vision_ai(img_path) or detect_landmarks_cv_fallback(img_path)

    boy_cx = (lm["boy_box"][0] + lm["boy_box"][2]) * 0.5
    girl_cx = (lm["girl_box"][0] + lm["girl_box"][2]) * 0.5

    if lm["source"].startswith("vision:"):
        should_flip = boy_cx > girl_cx
    else:
        # In CV fallback, taller head is typically the male lead
        should_flip = lm["girl_box"][1] < lm["boy_box"][1] - 32

    if should_flip:
        with Image.open(img_path) as im:
            im.transpose(Image.FLIP_LEFT_RIGHT).save(img_path, "JPEG", quality=96)

        def flip_box(b):
            return (1080 - b[2], b[1], 1080 - b[0], b[3])

        def flip_pt(p):
            return (1080 - p[0], p[1])

        if lm["source"].startswith("vision:"):
            lm["boy_box"] = flip_box(lm["boy_box"])
            lm["boy_body"] = flip_box(lm["boy_body"])
            lm["boy_mouth"] = flip_pt(lm["boy_mouth"])
            lm["girl_box"] = flip_box(lm["girl_box"])
            lm["girl_body"] = flip_box(lm["girl_body"])
            lm["girl_mouth"] = flip_pt(lm["girl_mouth"])
        else:
            ob, obd, om = lm["boy_box"], lm["boy_body"], lm["boy_mouth"]
            lm["boy_box"], lm["boy_body"], lm["boy_mouth"] = flip_box(lm["girl_box"]), flip_box(lm["girl_body"]), flip_pt(lm["girl_mouth"])
            lm["girl_box"], lm["girl_body"], lm["girl_mouth"] = flip_box(ob), flip_box(obd), flip_pt(om)
        print("   🔄 Mirrored artwork cleanly (Boy -> Left, Girl -> Right)")

    return lm


def build_integral_image(grid):
    """2D Summed-Area Table for O(1) rectangular cost integration across all pixels."""
    padded = np.pad(grid, ((1, 0), (1, 0)), mode="constant", constant_values=0.0)
    return np.cumsum(np.cumsum(padded, axis=0), axis=1)


def build_visual_energy_grid(img_path, landmarks, grid_scale=4):
    """
    Constructs a 270x480 Visual Importance & Exclusion Energy Field E(y, x):
    - Sobel gradient |∇I| + Local Variance (avoids detailed scenery, umbrellas, lights)
    - Hard Exclusion (E = 1e6) over:
      * Both Character Heads (+24px safety halo)
      * Both Character Torso/Body silhouettes (using exact body boxes, leaving open side/chin pockets usable!)
      * Top-left & Top-right Age Badges
      * YouTube Shorts Mobile UI Safe Zones (bottom caption bar y > 1470 AND right-side buttons x > 900, y > 860!)
    """
    GW = 1080 // grid_scale  # 270
    GH = 1920 // grid_scale  # 480

    with Image.open(img_path) as im:
        gray = np.array(im.convert("L").resize((GW, GH), Image.BILINEAR), dtype=np.float64)

    # 1. Sobel Gradient Magnitude |∇I|
    gx = (
        -gray[:-2, :-2] + gray[:-2, 2:]
        - 2.0 * gray[1:-1, :-2] + 2.0 * gray[1:-1, 2:]
        - gray[2:, :-2] + gray[2:, 2:]
    )
    gy = (
        -gray[:-2, :-2] - 2.0 * gray[:-2, 1:-1] - gray[:-2, 2:]
        + gray[2:, :-2] + 2.0 * gray[2:, 1:-1] + gray[2:, 2:]
    )
    grad = np.pad(np.hypot(gx, gy), ((1, 1), (1, 1)), mode="edge")
    grad_norm = np.clip(grad / 160.0, 0.0, 1.5) * 42.0

    # 2. Local Variance via Integral Image (9x9 window)
    k = 9
    r = k // 2
    g_pad = np.pad(gray, ((r, r), (r, r)), mode="edge")
    s1 = build_integral_image(g_pad)
    s2 = build_integral_image(g_pad * g_pad)
    mean_v = (s1[k:, k:] - s1[:-k, k:] - s1[k:, :-k] + s1[:-k, :-k]) / float(k * k)
    sq_v = (s2[k:, k:] - s2[:-k, k:] - s2[k:, :-k] + s2[:-k, :-k]) / float(k * k)
    local_std = np.sqrt(np.maximum(0.0, sq_v - mean_v * mean_v))
    var_norm = np.clip(local_std / 55.0, 0.0, 1.5) * 32.0

    glare_pen = np.where(gray > 246.0, 26.0, 0.0)
    energy = grad_norm + var_norm + glare_pen

    def forbid_rect(x1, y1, x2, y2, weight=1e6):
        gx1 = max(0, min(GW, int(math.floor(x1 / grid_scale))))
        gy1 = max(0, min(GH, int(math.floor(y1 / grid_scale))))
        gx2 = max(0, min(GW, int(math.ceil(x2 / grid_scale))))
        gy2 = max(0, min(GH, int(math.ceil(y2 / grid_scale))))
        if gx2 > gx1 and gy2 > gy1:
            energy[gy1:gy2, gx1:gx2] += weight

    # Frame safe borders
    forbid_rect(0, 0, 1080, 38, 1e6)
    forbid_rect(0, 0, 22, 1920, 1e6)
    forbid_rect(1058, 0, 1080, 1920, 1e6)

    # YouTube Shorts Mobile UI Safe Exclusion (bottom title/caption + right Like/Comment/Share icons)
    forbid_rect(0, 1470, 1080, 1920, 1e6)
    forbid_rect(900, 860, 1080, 1920, 1e6)

    # Top-Left & Top-Right Glowing Age Badges
    forbid_rect(0, 0, 188, 142, 1e6)
    forbid_rect(892, 0, 1080, 142, 1e6)

    # Both Character Heads (Hard Keep-Out Halo)
    for hkey in ("boy_box", "girl_box"):
        hx1, hy1, hx2, hy2 = landmarks[hkey]
        forbid_rect(hx1 - 24, hy1 - 24, hx2 + 24, hy2 + 18, 1e6)

    # Both Character Bodies (Tight anatomical body protection so faces & chests stay clean
    # while leaving open air beside shoulders or below chins legally usable!)
    for bkey in ("boy_body", "girl_body"):
        bx1, by1, bx2, by2 = landmarks[bkey]
        forbid_rect(bx1 - 12, by1, bx2 + 12, by2, 8e5)

    return energy


def measure_bubble_geometry(text):
    """Computes compact, high-readability comic wrapping and oval radii (rx, ry) in 1080p pixels."""
    clean_t = ascii_clean(text)
    wrap_w = 14 if len(clean_t) <= 26 else 17
    wrapped = "\n".join(textwrap.wrap(clean_t, width=wrap_w)[:3])

    font = load_font(29 * 2)  # measured at 2x resolution
    tmp = ImageDraw.Draw(Image.new("L", (8, 8)))
    bbox = tmp.multiline_textbbox((0, 0), wrapped, font=font, align="center", spacing=7 * 2)
    tw = (bbox[2] - bbox[0]) / 2.0
    th = (bbox[3] - bbox[1]) / 2.0

    rx = max(124, min(216, int(round(tw * 0.5 + 42))))
    ry = max(62, min(108, int(round(th * 0.5 + 32))))
    return wrapped, rx, ry


def solve_360_bubble_placement(energy_grid, rx, ry, speaker_box, other_box, speaker_side, bubble_order=0, grid_scale=4):
    """
    360° Multi-Zone Radial Energy-Minimization Solver:
    Simultaneously evaluates ALL ~100,000 candidate positions (above, diagonal, beside, OR below
    the speaker's head!) and picks the globally optimal spot that:
    1. NEVER overlaps heads, bodies, age badges, Shorts UI, or previous bubbles.
    2. Enforces a tight edge-to-edge radial air gap (~40..115px) from the speaker's head so NO bubble
       ever floats away in empty sky far from the speaker!
    3. Naturally allows bubbles BELOW or BESIDE a character's head when the top is tight or when
       multiple bubbles appear in the same panel—with tails launching from the top/side of the bubble!
    """
    GH, GW = energy_grid.shape
    bw = max(6, min(GW - 4, int(round((2 * rx + 16) / grid_scale))))
    bh = max(6, min(GH - 4, int(round((2 * ry + 16) / grid_scale))))

    S = build_integral_image(energy_grid)
    occ = S[bh:, bw:] - S[:-bh, bw:] - S[bh:, :-bw] + S[:-bh, :-bw]
    mean_occ = occ / float(bw * bh)

    ny, nx = mean_occ.shape
    cx_px = (np.arange(nx, dtype=np.float64)[None, :] + bw * 0.5) * grid_scale
    cy_px = (np.arange(ny, dtype=np.float64)[:, None] + bh * 0.5) * grid_scale

    hx1, hy1, hx2, hy2 = speaker_box
    ox1, oy1, ox2, oy2 = other_box
    hcx = (hx1 + hx2) * 0.5
    hcy = (hy1 + hy2) * 0.5
    ocx = (ox1 + ox2) * 0.5
    ocy = (oy1 + oy2) * 0.5

    # Exact closest point on speaker's head box to every candidate bubble center (cx_px, cy_px)
    px = np.clip(cx_px, float(hx1), float(hx2))
    py = np.clip(cy_px, float(hy1), float(hy2))
    vx = px - cx_px
    vy = py - cy_px
    dist_center = np.hypot(vx, vy)
    safe_dist = np.maximum(dist_center, 1e-6)
    ux = vx / safe_dist
    uy = vy / safe_dist

    # Bubble radius along direction (ux, uy)
    r_dir = 1.0 / np.maximum(1e-6, np.hypot(ux / float(rx), uy / float(ry)))
    # Exact air gap between bubble border and speaker's head border
    air_gap = dist_center - r_dir

    # Tight radial proximity band: ideal air gap = 58px; steep penalty if too close (<26px) or floating far (>110px)
    ideal_gap = 58.0
    gap_cost = np.where(
        air_gap < 26.0,
        6500.0 + (26.0 - air_gap) * 120.0,
        np.where(
            air_gap <= 115.0,
            0.008 * (air_gap - ideal_gap) ** 2,
            0.008 * (115.0 - ideal_gap) ** 2 + 0.045 * (air_gap - 115.0) ** 2
        )
    )
    # Hard anti-floating-in-empty-air wall beyond 215px
    gap_cost = gap_cost + np.where(air_gap > 215.0, 4000.0, 0.0)

    # 360° Zone Preferences (all 3 zones legally open—top, outer-side, AND below-chin!)
    # Top/Diagonal-Above: 0 penalty | Side: +16 | Below-Chin (tail pointing UP): +22
    zone_cost = np.where(
        cy_px < hy1,
        0.0,
        np.where(cy_px <= hy2 + 40.0, 16.0, 22.0)
    )

    # Prefer staying closer to the speaker than to the OTHER character (prevents confusing attribution)
    dist_to_self = np.hypot(cx_px - hcx, cy_px - hcy)
    dist_to_other = np.hypot(cx_px - ocx, cy_px - ocy)
    attribution_pen = np.where(dist_to_other < dist_to_self * 0.92, 420.0, 0.0)

    # Gentle comic reading-order rhythm:
    # First speaker prefers slightly upper-left; later bubbles get slight natural vertical rhythm
    order_bias = np.zeros_like(cx_px)
    if speaker_side == "left":
        order_bias = np.where(cx_px > 575.0, (cx_px - 575.0) * 0.45, 0.0)
    else:
        order_bias = np.where(cx_px < 505.0, (505.0 - cx_px) * 0.45, 0.0)

    # Slight extra bonus for lower/side placement on a character's 2nd bubble (e.g. Bubble 3)
    if bubble_order >= 2:
        zone_cost = np.where(cy_px > hy2, zone_cost - 18.0, zone_cost)

    total_cost = mean_occ + gap_cost + zone_cost + attribution_pen + order_bias
    best_flat = int(np.argmin(total_cost))
    best_iy, best_ix = divmod(best_flat, nx)

    best_cx = int(round((best_ix + bw * 0.5) * grid_scale))
    best_cy = int(round((best_iy + bh * 0.5) * grid_scale))

    best_cx = max(rx + 24, min(1056 - rx, best_cx))
    best_cy = max(ry + 44, min(1450 - ry, best_cy))
    return best_cx, best_cy


def compute_smart_360_tail_target(cx, cy, rx, ry, speaker_box, mouth_pt):
    """
    360° Smart Anatomical Tail Router:
    Automatically selects the exact anatomical target on the speaker's head based on where
    the bubble sits (above, beside, or below) and stops cleanly 15px outside the head contour:
    - Bubble BELOW head (cy > hy2): aims UPWARD from the top of the bubble to the speaker's CHIN / JAW!
    - Bubble ABOVE head (cy < hy1): aims DOWNWARD from the bottom of the bubble to the UPPER HEAD / TEMPLE!
    - Bubble BESIDE head: aims INWARD from the side of the bubble to the CHEEK / MOUTH / BACK OF HEAD!
    """
    hx1, hy1, hx2, hy2 = speaker_box
    hw = max(60.0, float(hx2 - hx1))
    hh = max(70.0, float(hy2 - hy1))
    hcx = (hx1 + hx2) * 0.5
    hcy = (hy1 + hy2) * 0.5

    # Pick natural anatomical aim point inside the head box
    if cy > hy2 - 15:
        # Bubble is BELOW head -> target the CHIN / lower jawline (tail goes UP from top of bubble!)
        aim_x = mouth_pt[0] * 0.60 + hcx * 0.40
        aim_y = hy2 - hh * 0.08
        placement_zone = "below->chin"
    elif cy < hy1 + 15:
        # Bubble is ABOVE head -> target upper head/temple biased toward the bubble's side
        aim_x = hcx * 0.55 + max(hx1 + hw * 0.2, min(hx2 - hw * 0.2, float(cx))) * 0.45
        aim_y = hy1 + hh * 0.28
        placement_zone = "above->head"
    else:
        # Bubble is BESIDE head -> target mouth/cheek or back-of-head
        aim_x = mouth_pt[0] * 0.55 + hcx * 0.45
        aim_y = mouth_pt[1] * 0.65 + hcy * 0.35
        placement_zone = "side->cheek/head"

    # Ray from bubble center (cx, cy) to aim point (aim_x, aim_y)
    vx = aim_x - cx
    vy = aim_y - cy
    dist = math.hypot(vx, vy)
    if dist < 1.0:
        return cx, cy + ry + 55, placement_zone

    ux, uy = vx / dist, vy / dist
    d_bubble = 1.0 / max(1e-6, math.hypot(ux / max(1.0, float(rx)), uy / max(1.0, float(ry))))

    # Intersect ray with speaker's head safety ellipse (+15px clearance outside hair/chin/cheek)
    hrx = hw * 0.5 + 15.0
    hry = hh * 0.5 + 15.0
    ox = (cx - hcx) / hrx
    oy = (cy - hcy) / hry
    dux = ux / hrx
    duy = uy / hry

    A = dux * dux + duy * duy
    B = 2.0 * (ox * dux + oy * duy)
    C = ox * ox + oy * oy - 1.0
    disc = B * B - 4.0 * A * C

    if disc >= 0.0 and A > 1e-8:
        t_hit = (-B - math.sqrt(disc)) / (2.0 * A)
        if t_hit > d_bubble + 22.0:
            t_tip = min(t_hit, d_bubble + 195.0)
        else:
            t_tip = d_bubble + 38.0
    else:
        t_tip = min(dist * 0.78, d_bubble + 140.0)

    t_tip = max(d_bubble + 34.0, min(d_bubble + 195.0, t_tip))
    tx = int(round(max(24, min(1056, cx + ux * t_tip))))
    ty = int(round(max(45, min(1870, cy + uy * t_tip))))
    return tx, ty, placement_zone


def mark_bubble_occupied(energy_grid, cx, cy, rx, ry, tx, ty, grid_scale=4):
    """Stamps placed bubble + entire tail corridor into exclusion grid so bubbles never cross."""
    GH, GW = energy_grid.shape

    def block(x1, y1, x2, y2):
        gx1 = max(0, min(GW, int(math.floor(x1 / grid_scale))))
        gy1 = max(0, min(GH, int(math.floor(y1 / grid_scale))))
        gx2 = max(0, min(GW, int(math.ceil(x2 / grid_scale))))
        gy2 = max(0, min(GH, int(math.ceil(y2 / grid_scale))))
        if gx2 > gx1 and gy2 > gy1:
            energy_grid[gy1:gy2, gx1:gx2] += 1e6

    block(cx - rx - 24, cy - ry - 24, cx + rx + 24, cy + ry + 24)
    for f in (0.25, 0.50, 0.75, 0.95):
        px = cx + (tx - cx) * f
        py = cy + (ty - cy) * f
        block(px - 26, py - 26, px + 26, py + 26)


def draw_age_layer(male_age, female_age, out_path):
    """Crisp glowing Blue (Boy Left) and Rose-Pink (Girl Right) top-corner age badges."""
    scale = 2
    W, H = 1080 * scale, 155 * scale
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = load_font(56 * scale)

    def draw_num(cx, cy, val, main_col, glow_col):
        txt = clamp_adult_age(val, 21)
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        gdraw.text(
            (cx, cy), txt, font=font, fill=glow_col + (155,), anchor="mm",
            stroke_width=10 * scale, stroke_fill=glow_col + (155,)
        )
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(6 * scale)))
        draw.text(
            (cx, cy), txt, font=font, fill=main_col + (255,), anchor="mm",
            stroke_width=5 * scale, stroke_fill=(14, 16, 24, 255)
        )

    draw_num(88 * scale, 66 * scale, male_age, (75, 190, 255), (25, 125, 255))
    draw_num(992 * scale, 66 * scale, female_age, (255, 90, 140), (255, 40, 105))
    img.resize((1080, 155), Image.LANCZOS).save(out_path, "PNG")
    return out_path


def super_ellipse_pt(cx, cy, rx, ry, theta, exp=2.35):
    ct, st = math.cos(theta), math.sin(theta)
    x = cx + rx * (1.0 if ct >= 0 else -1.0) * (abs(ct) ** (2.0 / exp))
    y = cy + ry * (1.0 if st >= 0 else -1.0) * (abs(st) ** (2.0 / exp))
    return (x, y)


def quad_bezier_points(p0, p1, p2, steps=28):
    pts = []
    for i in range(steps + 1):
        t = i / float(steps)
        inv = 1.0 - t
        pts.append((
            inv * inv * p0[0] + 2.0 * inv * t * p1[0] + t * t * p2[0],
            inv * inv * p0[1] + 2.0 * inv * t * p1[1] + t * t * p2[1]
        ))
    return pts


def render_master_comic_bubble(wrapped, rx, ry, cx, cy, tx, ty, bubble_mode, out_path):
    """
    2x Supersampled (2160x3840) True-360° Manhwa Bubble Renderer:
    - Launches tails/thought-dots seamlessly from ANY 360° perimeter angle (top, bottom, left,
      right, or diagonal!) straight to (tx, ty).
    - 'speech'  -> Crisp white Manhwa super-ellipse + curved Bezier wedge tail.
    - 'thought' -> Fluffy scalloped cloud + 4 detached shrinking circular thought bubbles.
    - 'whisper' -> Soft dashed-border oval + slender tail.
    - 'shout'   -> Expressive comic starburst + crisp pointed tail.
    """
    scale = 2
    W, H = 1080 * scale, 1920 * scale
    cx_s, cy_s = cx * scale, cy * scale
    rx_s, ry_s = rx * scale, ry * scale
    tx_s, ty_s = tx * scale, ty * scale

    mode = str(bubble_mode or "speech").lower().strip()
    if mode not in ("speech", "thought", "whisper", "shout"):
        mode = "speech"

    theta0 = math.atan2((ty_s - cy_s) / max(1.0, ry_s), (tx_s - cx_s) / max(1.0, rx_s))
    perp_x = -(ty_s - cy_s)
    perp_y = (tx_s - cx_s)
    plen = max(1.0, math.hypot(perp_x, perp_y))
    perp_x /= plen
    perp_y /= plen
    bow_sign = 1.0 if tx_s >= cx_s else -1.0

    mask = Image.new("L", (W, H), 0)
    mdraw = ImageDraw.Draw(mask)

    if mode == "thought":
        # Scalloped cloud body (zero solid wedge tail!)
        mdraw.ellipse(
            [cx_s - rx_s + 14 * scale, cy_s - ry_s + 12 * scale,
             cx_s + rx_s - 14 * scale, cy_s + ry_s - 12 * scale],
            fill=255
        )
        num_puffs = 16
        for i in range(num_puffs):
            ang = (2.0 * math.pi * i) / num_puffs
            px = cx_s + (rx_s - 10 * scale) * math.cos(ang)
            py = cy_s + (ry_s - 8 * scale) * math.sin(ang)
            pr = (25 if i % 2 == 0 else 20) * scale
            mdraw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=255)

        # Start 4 detached shrinking circular bubbles right outside cloud perimeter along theta0
        perim = super_ellipse_pt(cx_s, cy_s, rx_s + 18 * scale, ry_s + 18 * scale, theta0, exp=2.0)
        sx, sy = perim
        ctrl_x = (sx + tx_s) * 0.5 + perp_x * (12 * scale * bow_sign)
        ctrl_y = (sy + ty_s) * 0.5 + perp_y * (12 * scale * bow_sign)

        curve_pts = quad_bezier_points((sx, sy), (ctrl_x, ctrl_y), (tx_s, ty_s), steps=40)
        arc = [0.0]
        for i in range(1, len(curve_pts)):
            arc.append(arc[-1] + math.hypot(curve_pts[i][0] - curve_pts[i - 1][0], curve_pts[i][1] - curve_pts[i - 1][1]))
        total_arc = max(1.0, arc[-1])

        # Use 3 dots for compact short gaps, 4 dots for medium gaps so dots NEVER collide
        if total_arc < 85 * scale:
            dot_specs = [(0.12, 11.5 * scale), (0.55, 8.0 * scale), (0.95, 5.0 * scale)]
        else:
            dot_specs = [(0.06, 12.5 * scale), (0.37, 9.5 * scale), (0.69, 6.8 * scale), (0.96, 4.6 * scale)]

        for frac, r_dot in dot_specs:
            target_len = frac * total_arc
            idx_a = 0
            while idx_a < len(arc) - 2 and arc[idx_a + 1] < target_len:
                idx_a += 1
            dx, dy = curve_pts[idx_a]
            mdraw.ellipse([dx - r_dot, dy - r_dot, dx + r_dot, dy + r_dot], fill=255)

    elif mode == "shout":
        poly_burst = []
        spikes = 28
        for i in range(spikes * 2):
            th = (math.pi * i) / spikes
            mult = 1.09 if i % 2 == 0 else 0.90
            poly_burst.append((cx_s + rx_s * mult * math.cos(th), cy_s + ry_s * mult * math.sin(th)))
        mdraw.polygon(poly_burst, fill=255)

        p_l = super_ellipse_pt(cx_s, cy_s, rx_s * 0.84, ry_s * 0.84, theta0 - 0.16, exp=2.0)
        p_r = super_ellipse_pt(cx_s, cy_s, rx_s * 0.84, ry_s * 0.84, theta0 + 0.16, exp=2.0)
        mdraw.polygon([p_l, (tx_s, ty_s), p_r], fill=255)

    else:
        poly = [super_ellipse_pt(cx_s, cy_s, rx_s, ry_s, (2.0 * math.pi * i) / 96, exp=2.35) for i in range(96)]
        mdraw.polygon(poly, fill=255)

        half_ang = 0.11 if mode == "whisper" else 0.16
        p_l = super_ellipse_pt(cx_s, cy_s, rx_s * 0.88, ry_s * 0.88, theta0 - half_ang, exp=2.35)
        p_r = super_ellipse_pt(cx_s, cy_s, rx_s * 0.88, ry_s * 0.88, theta0 + half_ang, exp=2.35)

        ctrl_l = (
            (p_l[0] + tx_s) * 0.5 + perp_x * (12 * scale * bow_sign),
            (p_l[1] + ty_s) * 0.5 + perp_y * (12 * scale * bow_sign)
        )
        ctrl_r = (
            (p_r[0] + tx_s) * 0.5 + perp_x * (7 * scale * bow_sign),
            (p_r[1] + ty_s) * 0.5 + perp_y * (7 * scale * bow_sign)
        )
        tail_poly = quad_bezier_points(p_l, ctrl_l, (tx_s, ty_s)) + quad_bezier_points((tx_s, ty_s), ctrl_r, p_r)
        mdraw.polygon(tail_poly, fill=255)

    outer = mask.filter(ImageFilter.MaxFilter(7))
    shadow = outer.filter(ImageFilter.GaussianBlur(7 * scale))

    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.paste(Image.new("RGBA", (W, H), (12, 15, 24, 52)), (0, 6 * scale), mask=shadow)
    canvas.paste(Image.new("RGBA", (W, H), (24, 24, 30, 255)), (0, 0), mask=outer)
    canvas.paste(Image.new("RGBA", (W, H), (254, 254, 255, 255)), (0, 0), mask=mask)

    cdraw = ImageDraw.Draw(canvas)
    if mode == "whisper":
        for i in range(0, 36, 2):
            ang = (2.0 * math.pi * i) / 36
            diff = abs(math.atan2(math.sin(ang - theta0), math.cos(ang - theta0)))
            if diff < 0.30:
                continue
            gx, gy = super_ellipse_pt(cx_s, cy_s, rx_s, ry_s, ang, exp=2.35)
            rg = 5 * scale
            cdraw.ellipse([gx - rg, gy - rg, gx + rg, gy + rg], fill=(254, 254, 255, 255))

    font = load_font(29 * scale)
    txt_col = (44, 48, 58, 255) if mode in ("thought", "whisper") else (18, 20, 26, 255)
    cdraw.multiline_text((cx_s, cy_s), wrapped, font=font, fill=txt_col, align="center", anchor="mm", spacing=7 * scale)

    canvas.resize((1080, 1920), Image.LANCZOS).save(out_path, "PNG")
    return out_path


# ==============================================================================
# 4. STEREO-VERIFIED CONTINUOUS ETHEREAL AUDIO ENGINE
# ==============================================================================

def probe_audio_info(path):
    """Returns (duration_sec, channels) via ffprobe."""
    if not os.path.exists(path) or os.path.getsize(path) < 70000:
        return 0.0, 0
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=channels:format=duration",
            "-of", "json", path
        ], timeout=10).decode("utf-8")
        info = json.loads(out)
        dur = float(info.get("format", {}).get("duration", 0.0))
        ch = int(info.get("streams", [{}])[0].get("channels", 0))
        return dur, ch
    except Exception:
        return 0.0, 0


def synthesize_cinematic_waltz_fallback(out_mp3, duration_sec=75):
    """Lush stereo D-minor piano & warm strings fallback (saved ONLY to workspace/, never corrupts assets!)."""
    wav_p = "workspace/cinematic_fallback.wav"
    sr = 44100
    bars = [
        (146.83, [293.66, 349.23, 440.00], [440.00, 587.33, 523.25]),
        (116.54, [233.08, 293.66, 349.23], [466.16, 440.00, 392.00]),
        (98.00,  [196.00, 293.66, 349.23], [349.23, 440.00, 392.00]),
        (110.00, [220.00, 277.18, 329.63], [349.23, 329.63, 293.66])
    ]
    beat_s = 0.64
    bar_s = beat_s * 3.0
    n_samples = int(sr * duration_sec)
    t = np.arange(n_samples, dtype=np.float32) / float(sr)

    left = np.zeros(n_samples, dtype=np.float32)
    right = np.zeros(n_samples, dtype=np.float32)

    bar_idx_arr = (t / bar_s).astype(np.int32) % len(bars)
    in_bar = np.mod(t, bar_s)
    beat_idx_arr = np.minimum(2, (in_bar / beat_s).astype(np.int32))
    note_t = np.maximum(0.0, in_bar - beat_idx_arr * beat_s)

    for b_i, (bass_f, arp_list, mel_list) in enumerate(bars):
        m_bar = (bar_idx_arr == b_i)
        if not np.any(m_bar):
            continue
        tb = t[m_bar]
        ib = in_bar[m_bar]
        bass_env = np.exp(-ib * 1.1) * np.minimum(1.0, ib * 30.0)
        bass = 0.24 * (np.sin(2 * np.pi * bass_f * tb) + 0.35 * np.sin(4 * np.pi * bass_f * tb)) * bass_env
        left[m_bar] += bass
        right[m_bar] += bass

        for bt in range(3):
            m_bt = m_bar & (beat_idx_arr == bt)
            if not np.any(m_bt):
                continue
            tt = t[m_bt]
            nt = note_t[m_bt]
            af, mf = arp_list[bt], mel_list[bt]
            a_env = np.exp(-nt * 2.6) * np.minimum(1.0, nt * 45.0)
            m_env = np.exp(-nt * 1.3) * np.minimum(1.0, nt * 18.0)
            arp = 0.25 * (np.sin(2 * np.pi * af * tt) + 0.22 * np.sin(4 * np.pi * af * tt)) * a_env
            mel = 0.35 * (np.sin(2 * np.pi * mf * tt) + 0.35 * np.sin(4 * np.pi * mf * tt)) * m_env
            left[m_bt] += arp * 0.9 + mel * 1.05
            right[m_bt] += arp * 1.1 + mel * 0.95

    interleaved = np.empty(n_samples * 2, dtype=np.int16)
    interleaved[0::2] = np.clip(left * 0.65, -1.0, 1.0) * 32767
    interleaved[1::2] = np.clip(right * 0.65, -1.0, 1.0) * 32767

    with wave.open(wav_p, "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(interleaved.tobytes())

    subprocess.run([
        "ffmpeg", "-y", "-i", wav_p,
        "-af", "aecho=0.8:0.88:65|130:0.35|0.22,lowpass=f=3800,loudnorm=I=-14:TP=-1.5:LRA=11",
        "-b:a", "192k", out_mp3
    ], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_mp3


def get_indila_audio(needed_sec):
    """
    1. Checks cached assets/indila_love_story_ethereal_inst_v7.mp3; automatically purges it
       if it is the old mono robotic synth (channels < 2).
    2. Downloads real stereo Indila Ethereal Instrumental from SoundCloud or Piped/Invidious mirrors.
    3. Saves emergency fallback ONLY to workspace/fallback_ost.mp3 so assets/ is never polluted!
    """
    os.makedirs("assets", exist_ok=True)
    os.makedirs("workspace", exist_ok=True)

    dur, ch = probe_audio_info(AUDIO_CACHE_PATH)
    if dur >= needed_sec and ch >= 2:
        print(f"✅ Using verified stereo Indila Ethereal Instrumental ({dur:.1f}s): {AUDIO_CACHE_PATH}")
        return AUDIO_CACHE_PATH
    elif os.path.exists(AUDIO_CACHE_PATH) and ch < 2:
        print("🧹 Purging old mono synthetic cache so real stereo Indila instrumental can download...")
        try:
            os.remove(AUDIO_CACHE_PATH)
        except Exception:
            pass

    raw_mp3 = "workspace/raw_indila.mp3"
    slice_len = max(75, int(needed_sec) + 8)

    for q, offset in [
        ("scsearch5:Love Story Indila Ethereal Instrumental Slowed Reverb", 20),
        ("scsearch5:Indila Love Story Extended Instrumental Slowed", 20),
        ("scsearch5:Indila Love Story Piano Violin Instrumental", 10)
    ]:
        try:
            if os.path.exists(raw_mp3):
                os.remove(raw_mp3)
            subprocess.run([
                sys.executable, "-m", "yt_dlp", q,
                "--extract-audio", "--audio-format", "mp3", "--audio-quality", "192K",
                "--match-filter", "duration > 90", "--max-downloads", "1",
                "--no-playlist", "--quiet", "--output", raw_mp3
            ], timeout=65, check=False)
            if os.path.exists(raw_mp3) and os.path.getsize(raw_mp3) > 90000:
                subprocess.run([
                    "ffmpeg", "-y", "-ss", str(offset), "-t", str(slice_len), "-i", raw_mp3,
                    "-ac", "2",
                    "-af", "aecho=0.8:0.86:48:0.18,loudnorm=I=-14:TP=-1.5:LRA=11",
                    "-b:a", "192k", AUDIO_CACHE_PATH
                ], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                d2, c2 = probe_audio_info(AUDIO_CACHE_PATH)
                if d2 >= needed_sec and c2 >= 2:
                    print(f"🎉 Locked real stereo Indila Instrumental ({d2:.1f}s) -> {AUDIO_CACHE_PATH}")
                    return AUDIO_CACHE_PATH
        except Exception:
            continue

    # Backup stream mirrors for 1NBnN0IAljQ
    for video_id, start_sec in [("1NBnN0IAljQ", 20), ("e4KMz7PdAmE", 0)]:
        for api_url in (
            f"https://pipedapi.kavin.rocks/streams/{video_id}",
            f"https://inv.nadeko.net/api/v1/videos/{video_id}"
        ):
            try:
                r = requests.get(api_url, timeout=15)
                if r.status_code == 200:
                    j = r.json()
                    for st in (j.get("audioStreams") or j.get("adaptiveFormats") or []):
                        s_url = st.get("url")
                        if s_url and "audio" in (st.get("mimeType") or st.get("type") or "audio"):
                            ar = requests.get(s_url, timeout=40)
                            if ar.status_code == 200 and len(ar.content) > 80000:
                                with open(raw_mp3, "wb") as f:
                                    f.write(ar.content)
                                subprocess.run([
                                    "ffmpeg", "-y", "-ss", str(start_sec), "-t", str(slice_len), "-i", raw_mp3,
                                    "-ac", "2",
                                    "-af", "aecho=0.8:0.86:48:0.18,loudnorm=I=-14:TP=-1.5:LRA=11",
                                    "-b:a", "192k", AUDIO_CACHE_PATH
                                ], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                                d2, c2 = probe_audio_info(AUDIO_CACHE_PATH)
                                if d2 >= needed_sec and c2 >= 2:
                                    print(f"🎉 Locked stereo Indila Instrumental via mirror -> {AUDIO_CACHE_PATH}")
                                    return AUDIO_CACHE_PATH
            except Exception:
                continue

    print("[AUDIO-FALLBACK] Rendering temporary lush stereo waltz (does not overwrite assets cache)...")
    return synthesize_cinematic_waltz_fallback("workspace/fallback_ost.mp3", duration_sec=slice_len)


# ==============================================================================
# 5. MAIN HUSHPANEL PIPELINE ASSEMBLER
# ==============================================================================

def build_pipeline():
    print("=== STARTING HUSHPANEL 360° VISION-SOLVER MANHWA PIPELINE ===")
    os.makedirs("workspace", exist_ok=True)
    os.makedirs("videos", exist_ok=True)

    history = load_history()
    story = generate_story(history)

    history.setdefault("used_titles", []).append(story.get("video_title", ""))
    history.setdefault("used_plots", []).append(story.get("plot_used", ""))
    if story.get("boy_name") and story.get("girl_name"):
        history.setdefault("used_couples", []).append(f"{story['boy_name']}&{story['girl_name']}")
    for sc in story.get("scenes", []):
        for b in sc.get("bubbles", []):
            if b.get("text"):
                history.setdefault("used_dialogues", []).append(b["text"])
    history["total_runs"] = history.get("total_runs", 0) + 1
    save_history(history)

    with open("workspace/video_metadata.json", "w", encoding="utf-8") as f:
        json.dump(story, f, indent=2, ensure_ascii=False)

    scenes = story.get("scenes", [])[:8]
    story_seed = random.randint(10000, 999999)

    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0.0.0"})

    clips = []

    for idx, sc in enumerate(scenes):
        art_path = f"workspace/art_{idx}.jpg"
        if not render_scene_image(session, sc, story_seed, idx, len(scenes), art_path):
            continue

        # 1. Semantic Vision + CV Landmarks & Horizontal Boy-Left / Girl-Right Alignment (Full Bleed)
        lm = align_couple_full_bleed(art_path)
        print(
            f"[LANDMARKS:{lm['source']}] Scene {idx + 1}: "
            f"BoyHead={lm['boy_box']} Mouth={lm['boy_mouth']} | "
            f"GirlHead={lm['girl_box']} Mouth={lm['girl_mouth']}"
        )

        # 2. Build 2D Saliency + Character + Shorts UI Exclusion Energy Grid
        energy_grid = build_visual_energy_grid(art_path, lm, grid_scale=4)

        bubbles = sc.get("bubbles", [])[:3]
        scene_dur = 6.0 if len(bubbles) >= 3 else 5.2

        base = ImageClip(art_path).set_duration(scene_dur).resize((1080, 1920))
        layers = [base]

        age_path = f"workspace/age_{idx}.png"
        draw_age_layer(sc.get("male_age", "24"), sc.get("female_age", "20"), age_path)
        layers.append(ImageClip(age_path).set_position(("center", 10)).set_duration(scene_dur))

        # 3. Solve 360° Optimal Placement for Every Bubble (2 or 3 bubbles per scene!)
        start_times = [0.0, 1.65, 3.30]
        for b_idx, b_item in enumerate(bubbles):
            sp = b_item.get("speaker", "boy")
            mode = b_item.get("mode", "speech")
            txt = b_item.get("text", "")
            if not txt:
                continue

            if sp == "boy":
                sp_box, ot_box, sp_mouth, sp_side = lm["boy_box"], lm["girl_box"], lm["boy_mouth"], "left"
            else:
                sp_box, ot_box, sp_mouth, sp_side = lm["girl_box"], lm["boy_box"], lm["girl_mouth"], "right"

            wrapped, rx, ry = measure_bubble_geometry(txt)
            cx, cy = solve_360_bubble_placement(
                energy_grid, rx, ry, sp_box, ot_box, sp_side, bubble_order=b_idx
            )
            tx, ty, zone = compute_smart_360_tail_target(cx, cy, rx, ry, sp_box, sp_mouth)
            mark_bubble_occupied(energy_grid, cx, cy, rx, ry, tx, ty)

            b_png = f"workspace/bubble_{idx}_{b_idx}.png"
            render_master_comic_bubble(wrapped, rx, ry, cx, cy, tx, ty, mode, b_png)
            print(f"   💬 B{b_idx + 1} [{sp}/{mode}/{zone}]: Center=({cx},{cy}) -> TailTip=({tx},{ty})")

            st_t = start_times[min(b_idx, len(start_times) - 1)]
            b_clip = ImageClip(b_png).set_position((0, 0)).set_start(st_t).set_duration(scene_dur - st_t)
            if b_idx > 0:
                b_clip = b_clip.crossfadein(0.16)
            layers.append(b_clip)

        comp = CompositeVideoClip(layers, size=(1080, 1920)).set_duration(scene_dur)
        if idx % 2 == 0:
            zoomed = comp.resize(lambda t: 1.0 + (0.011 * t))
        else:
            zoomed = comp.resize(lambda t: 1.062 - (0.011 * t))

        # Exact even 1080x1920 lock so libx264 never hits odd dimensions
        scene_clip = (
            CompositeVideoClip([zoomed.set_position("center")], size=(1080, 1920))
            .set_duration(scene_dur)
        )
        clips.append(scene_clip)

    if len(clips) < 5:
        raise RuntimeError(f"❌ Aborted: only {len(clips)} scenes generated.")

    final_video = concatenate_videoclips(clips, method="compose")
    total_dur = final_video.duration

    audio_file = get_indila_audio(total_dur)
    if audio_file and os.path.exists(audio_file):
        aclip = AudioFileClip(audio_file)
        aclip = aclip.subclip(0, min(total_dur, aclip.duration)).audio_fadein(0.8).audio_fadeout(1.8).volumex(0.95)
        final_video = final_video.set_audio(aclip)

    out_mp4 = "videos/final_manhwa_short.mp4"
    final_video.write_videofile(
        out_mp4, fps=24, codec="libx264", audio_codec="aac",
        preset="medium", ffmpeg_params=["-crf", "18", "-pix_fmt", "yuv420p"]
    )
    print(f"🎉 HUSHPANEL SHORT COMPLETE ({total_dur:.1f}s): {out_mp4}")


if __name__ == "__main__":
    build_pipeline()
