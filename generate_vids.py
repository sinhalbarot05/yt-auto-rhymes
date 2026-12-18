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

# STRICTLY 2D-Capable Pollinations Models ONLY (zimage & legacy SANA permanently banned!)
GEN_POLLINATIONS_MODELS = [
    "flux",
    "klein"
]
CURRENT_WORKING_MODEL = "flux"

# ==============================================================================
# LOCKED HUSHPANEL SIGNATURE COUPLE (Crisp 2D Black-Ink Manhwa Edition)
# ==============================================================================
HUSHPANEL_BOY_LOOK = (
    "tall handsome young man, short messy windswept jet-black hair, sharp violet-grey anime eyes, "
    "clean masculine jawline"
)
HUSHPANEL_GIRL_LOOK = (
    "beautiful slender young woman, long wavy black hair reaching past her shoulders, "
    "bright expressive rose-violet anime eyes, soft blush, delicate silver teardrop earrings"
)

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
    "3d, cgi, semi-realistic, painterly, oil painting, airbrushed, plastic skin, waxy face, "
    "photorealistic, real person, douyin style, chinese 3d, blurry, soft focus, "
    "merged bodies, fused clothing, stacked characters, standing behind, three people, extra head, "
    "deformed hands, extra fingers, text, numbers, words, letters, speech bubble, thought bubble, "
    "watermark, logo, signature, cropped head, blonde hair, short hair girl, chibi, multiple boys, multiple girls"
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


def sanitize_fragment(raw_text, fallback, max_parts=6):
    """Strips style overrides, hair-color overrides, age numbers, and 3D words."""
    if not raw_text:
        return fallback
    cleaned = str(raw_text).lower()
    cleaned = re.sub(r"\b\d+\s*(yo|y/o|years?\s*old)\b", "", cleaned)
    for banned in (
        "manhwa style", "korean webtoon", "2d anime illustration", "2d anime",
        "painterly", "3d", "cgi", "realistic", "close-up", "closeup",
        "blonde", "brown hair", "silver hair", "white hair", "red hair",
        "blue eyes", "green eyes", "amber eyes", "ponytail", "short hair",
        "lens flare", "sparkle burst", "hugging tightly", "from behind",
        "child", "kid", "minor", "loli", "shota"
    ):
        cleaned = cleaned.replace(banned, "")
    parts = [p.strip() for p in cleaned.split(",") if len(p.strip()) >= 2]
    return ", ".join(parts[:max_parts]) if parts else fallback


def extract_json_object(raw_text):
    """Safely extracts a JSON object even when wrapped in markdown fences or text."""
    text = str(raw_text or "").strip()
    if "```" in text:
        for blk in text.split("```"):
            candidate = blk.lstrip("jsonJSON").strip()
            if candidate.startswith("{") and candidate.endswith("}"):
                return json.loads(candidate)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start:end + 1])
    return json.loads(text)


# ==============================================================================
# 1. FREE GROQ STORY ARCHITECT (Separate Outfits + 2-3 Bubble Scenes)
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


def normalize_scene(scene):
    """
    Normalizes bubbles (2-3 per scene) and ensures compatibility keys
    (male_line, female_line, scene_tags) exist for upload_script.py.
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

    boy_lines = [b["text"] for b in bubbles if b["speaker"] == "boy"]
    girl_lines = [b["text"] for b in bubbles if b["speaker"] == "girl"]
    if boy_lines:
        scene["male_line"] = boy_lines[0]
    if girl_lines:
        scene["female_line"] = girl_lines[0]

    scene["boy_outfit"] = sanitize_fragment(scene.get("boy_outfit", ""), "tailored black coat over dark shirt", 3)
    scene["girl_outfit"] = sanitize_fragment(scene.get("girl_outfit", ""), "soft ivory blouse and pastel cardigan", 3)
    scene["setting_and_mood"] = sanitize_fragment(
        scene.get("setting_and_mood") or scene.get("scene_tags", ""),
        "evening city street, soft rain, warm streetlamp glow, looking at each other",
        6
    )
    scene["scene_tags"] = f"{scene['boy_outfit']}, {scene['girl_outfit']}, {scene['setting_and_mood']}"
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
                    "boy_outfit": "black tailored trench coat over white shirt",
                    "girl_outfit": "soft lavender knit cardigan over white dress",
                    "setting_and_mood": "rainy night sidewalk, glowing warm streetlamps, concerned expression, teardrops",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": f"{girl_name}, why are you soaking wet?"},
                        {"speaker": "girl", "mode": "whisper", "text": "Your brother forgot my birthday again..."}
                    ]
                },
                {
                    "boy_outfit": "black tailored trench coat",
                    "girl_outfit": "soft lavender cardigan",
                    "setting_and_mood": "sharing a black umbrella in falling rain, glowing city lights, tender gaze, blushing",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "Take my umbrella. Come with me."},
                        {"speaker": "girl", "mode": "thought", "text": "Why is his gaze so warm?"},
                        {"speaker": "boy", "mode": "thought", "text": "I will never let her cry alone."}
                    ]
                },
                {
                    "boy_outfit": "crisp dark navy shirt with rolled sleeves",
                    "girl_outfit": "pastel pink blouse",
                    "setting_and_mood": "warm lit cafe table with small birthday cake, gentle smile, surprised blush",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "I bought the cake he forgot."},
                        {"speaker": "girl", "mode": "thought", "text": "No one ever treasured me like this..."}
                    ]
                },
                {
                    "boy_outfit": "sharp black suit and charcoal tie",
                    "girl_outfit": "elegant pale blue evening dress",
                    "setting_and_mood": "bright grand hotel lobby with chandeliers, serious protective gaze, soft emotion",
                    "bubbles": [
                        {"speaker": "boy", "mode": "shout", "text": "Step back! You lost your chance!"},
                        {"speaker": "girl", "mode": "thought", "text": f"{boy_name} stood right in front of me..."}
                    ]
                },
                {
                    "boy_outfit": "dark charcoal blazer over black turtleneck",
                    "girl_outfit": "soft cream silk blouse",
                    "setting_and_mood": "night rooftop balcony, starry sky, glowing city skyline, heartfelt eye contact",
                    "bubbles": [
                        {"speaker": "boy", "mode": "whisper", "text": "I loved you in silence for years."},
                        {"speaker": "girl", "mode": "speech", "text": f"Stay with me, {boy_name}. Never let go."},
                        {"speaker": "girl", "mode": "thought", "text": "My heart beats only for him."}
                    ]
                },
                {
                    "boy_outfit": "navy formal suit jacket",
                    "girl_outfit": "soft white sundress",
                    "setting_and_mood": "cherry blossom park at golden sunset, drifting pink petals, holding velvet ring box, happy tears",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": f"Marry me, {girl_name}. Be my forever."},
                        {"speaker": "girl", "mode": "speech", "text": "Yes! Only you, always."}
                    ]
                },
                {
                    "boy_outfit": "classic black wedding tuxedo",
                    "girl_outfit": "white lace bridal gown and veil",
                    "setting_and_mood": "sunlit flower garden, floating white petals, bright joyful smiles looking at each other",
                    "bubbles": [
                        {"speaker": "boy", "mode": "thought", "text": "I will guard her smile forever."},
                        {"speaker": "girl", "mode": "thought", "text": "Losing the wrong one led me to you."}
                    ]
                }
            ]
        },
        {
            "trope": "Contract Marriage to Obsessive Devotion",
            "title": f"She Signed Divorce Papers… {boy_name} Tore Them Apart 💔🔥 #Shorts #manhwa #lovestory",
            "scenes": [
                {
                    "boy_outfit": "black tailored suit and white dress shirt",
                    "girl_outfit": "ivory silk blouse",
                    "setting_and_mood": "modern bright office window, cool serious expression, quiet tension",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "Remember our rule. Never fall in love."},
                        {"speaker": "girl", "mode": "thought", "text": "Why does his cold voice hurt so much?"}
                    ]
                },
                {
                    "boy_outfit": "unbuttoned dark coat over grey sweater",
                    "girl_outfit": "soft cream knit cardigan",
                    "setting_and_mood": "cozy living room evening lamp light, soft worried gaze, gentle blush",
                    "bubbles": [
                        {"speaker": "boy", "mode": "thought", "text": "She waited up for me again..."},
                        {"speaker": "girl", "mode": "whisper", "text": f"{boy_name}, you're finally home."}
                    ]
                },
                {
                    "boy_outfit": "dark trench coat",
                    "girl_outfit": "pale lavender blouse",
                    "setting_and_mood": "rainy glass hallway, holding white paper envelope, downcast teary eyes, shocked gaze",
                    "bubbles": [
                        {"speaker": "girl", "mode": "whisper", "text": "I signed the divorce papers for you."},
                        {"speaker": "boy", "mode": "thought", "text": "She thinks I want her to leave?!"}
                    ]
                },
                {
                    "boy_outfit": "black tailored blazer",
                    "girl_outfit": "pale lavender blouse",
                    "setting_and_mood": "torn white paper falling in the air, dramatic twilight window, intense emotional gaze",
                    "bubbles": [
                        {"speaker": "boy", "mode": "shout", "text": f"I'm tearing this up, {girl_name}!"},
                        {"speaker": "girl", "mode": "thought", "text": "His hands are actually shaking..."},
                        {"speaker": "boy", "mode": "speech", "text": "You are not leaving my side."}
                    ]
                },
                {
                    "boy_outfit": "black coat over white shirt",
                    "girl_outfit": "pastel pink coat",
                    "setting_and_mood": "rainy city street under warm streetlamps, sharing umbrella, soft loving smile",
                    "bubbles": [
                        {"speaker": "boy", "mode": "whisper", "text": "The contract was my excuse to keep you."},
                        {"speaker": "girl", "mode": "speech", "text": "You loved me from day one?"}
                    ]
                },
                {
                    "boy_outfit": "sharp navy tuxedo",
                    "girl_outfit": "ivory evening gown",
                    "setting_and_mood": "starry rooftop garden with city lights, holding diamond ring, radiant happy smiles",
                    "bubbles": [
                        {"speaker": "boy", "mode": "speech", "text": "No more contracts. Marry me for real."},
                        {"speaker": "girl", "mode": "speech", "text": f"Only if you never let go, {boy_name}."}
                    ]
                },
                {
                    "boy_outfit": "black formal suit",
                    "girl_outfit": "white bridal lace dress",
                    "setting_and_mood": "bright sunset balcony with glowing sky and flower petals, warm loving smiles",
                    "bubbles": [
                        {"speaker": "boy", "mode": "thought", "text": "She was my only weakness from the start."},
                        {"speaker": "girl", "mode": "thought", "text": "His cold mask melted only for me."}
                    ]
                }
            ]
        }
    ]

    picked = random.choice(templates)
    title = picked["title"]
    if title in used_titles:
        title = f"{picked['trope']} ❤️✨ Ep.{ep} #Shorts #manhwa #lovestory"

    scenes = [normalize_scene(dict(sc)) for sc in picked["scenes"]]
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
        "You are an elite Korean Manhwa romance writer for HushPanel. "
        "Write an emotional 7-scene adult romance Short (all characters are adults in university or careers) "
        "contrasting spoken words vs silent inner thoughts. Output strictly valid, compact JSON."
    )
    usr_msg = f"""Create a brand-new 7-scene Korean Manhwa romance Short (MUST have 7 scenes).
Seed: {nonce} | Couple Names: Male="{boy_name}", Female="{girl_name}"
Plot: "{chosen_plot}"
Avoid titles: {json.dumps(used_titles[-5:])}
Avoid lines: {json.dumps(used_lines[-8:])}

RULES:
1. Characters are adults. Use {boy_name} and {girl_name} naturally in a couple lines. Do NOT output age numbers.
2. Each scene has a "bubbles" array with 2 bubbles (or 3 bubbles on 2 dramatic climax scenes):
   - "speaker": "boy" or "girl"
   - "mode": "speech", "thought", "whisper", or "shout"
   - "text": 4 to 7 punchy English words.
3. Keep outfits strictly separate so colors never bleed between characters:
   - "boy_outfit": short dark/tailored clothing phrase (e.g., "black trench coat over grey sweater")
   - "girl_outfit": short light/pastel clothing phrase (e.g., "ivory knit cardigan over white blouse")
   - "setting_and_mood": 4-6 short tags for background location, weather/lighting, and facial expressions ONLY (NO hair/eye colors, NO hugging-from-behind poses).

JSON Schema:
{{
  "trope": "Short 4-word trope title",
  "video_title": "Emotional title with emojis #Shorts #manhwa #lovestory",
  "scenes": [
    {{
      "boy_outfit": "black tailored coat over white shirt",
      "girl_outfit": "soft lavender cardigan over cream blouse",
      "setting_and_mood": "rainy night street, glowing streetlamps, sharing umbrella, gentle gaze",
      "bubbles": [
        {{"speaker": "boy", "mode": "speech", "text": "Take my umbrella right now."}},
        {{"speaker": "girl", "mode": "thought", "text": "He actually came back for me..."}}
      ]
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
                        data["scenes"] = [normalize_scene(sc) for sc in data["scenes"][:8]]
                        print(f"✅ Story Ready ({len(data['scenes'])} scenes, {boy_name} & {girl_name}): {data.get('video_title')}")
                        return data
                except Exception as e:
                    print(f"⚠️ Groq {model} skipped ({e})")
                    time.sleep(2)
        except Exception:
            pass

    return generate_procedural_story(history, chosen_plot, boy_name, girl_name)


# ==============================================================================
# 2. CRISP 2D BLACK-INK MANHWA GENERATOR + VISION AI QUALITY & ANATOMY GATE
# ==============================================================================

def build_hushpanel_manhwa_prompt(scene):
    """
    Replicates the exact crisp 2D black-ink Korean Manhwa look of 7ZeSploaKYo while locking
    the HushPanel signature couple in distinct, clearly separated left/right spatial slots.
    Zero 'painterly', zero age numbers, zero outfit bleeding.
    """
    boy_outfit = scene.get("boy_outfit", "black tailored coat over dark shirt")
    girl_outfit = scene.get("girl_outfit", "ivory blouse and pastel cardigan")
    setting = scene.get("setting_and_mood", "evening street, warm streetlamp glow, looking at each other")

    prompt = (
        f"2D Korean manhwa comic panel, flat cel shading, crisp black ink outlines, clean bold lineart, "
        f"vibrant webtoon colors, sharp 2D illustration. "
        f"Medium waist-up two-shot of two separate people standing side by side with clear space between them, "
        f"centered in frame: "
        f"On the left side stands one {HUSHPANEL_BOY_LOOK}, wearing {boy_outfit}; "
        f"On the right side stands one {HUSHPANEL_GIRL_LOOK}, wearing {girl_outfit}. "
        f"Scene: {setting}. "
        f"Both characters facing each other cleanly, crisp 2D comic aesthetic."
    )
    return prompt


def measure_2d_ink_and_sharpness(pil_img):
    """
    Computes (sharpness_laplacian, ink_edge_density) to distinguish crisp 2D black-ink manhwa
    from blurry or waxy airbrushed plastic CGI even before Vision AI inspection.
    """
    gray = np.array(pil_img.convert("L").resize((540, 960)), dtype=np.float32)
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1] + gray[2:, 1:-1]
        + gray[1:-1, :-2] + gray[1:-1, 2:]
    )
    sharpness = float(np.var(lap))

    gx = np.abs(gray[1:-1, 2:] - gray[1:-1, :-2])
    gy = np.abs(gray[2:, 1:-1] - gray[:-2, 1:-1])
    grad = np.hypot(gx, gy)
    # Dark ink pixels sitting on crisp high-contrast edges (hallmark of 2D comic lineart!)
    ink_pixels = (gray[1:-1, 1:-1] < 85.0) & (grad > 48.0)
    ink_density = float(np.mean(ink_pixels)) * 100.0
    return sharpness, ink_density


def evaluate_artwork_bytes(raw_bytes):
    if not raw_bytes or len(raw_bytes) < 18000:
        return False, 0.0, 0.0, None
    try:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        w, h = im.size
        if w < 450 or h < 600:
            return False, 0.0, 0.0, None
        arr = np.array(im, dtype=np.float32)
        if np.std(arr) < 22.0:
            return False, 0.0, 0.0, None
        sharpness, ink_density = measure_2d_ink_and_sharpness(im)
        return True, sharpness, ink_density, im
    except Exception:
        return False, 0.0, 0.0, None


def finalize_vertical_art(pil_img, out_path):
    """Trims bottom 3.5% margin, center-fits to 1080x1920 cleanly with crisp 2D line polish."""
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
    fitted = fitted.filter(ImageFilter.UnsharpMask(radius=1.0, percent=115, threshold=3))
    fitted = ImageEnhance.Color(fitted).enhance(1.06)
    fitted.save(out_path, "JPEG", quality=96)
    return out_path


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
    hx1, hy1, hx2, hy2 = head_box
    hw = hx2 - hx1
    cx = (hx1 + hx2) * 0.5
    half_shoulder = max(95, int(hw * 0.72))
    return (max(0, int(cx - half_shoulder)), max(0, hy2 - 10), min(1080, int(cx + half_shoulder)), 1920)


def inspect_frame_with_vision_ai(img_path):
    """
    Single-Call Semantic Vision Quality Gate + Exact Landmark Detector:
    Simultaneously verifies:
    1. Art style is crisp 2D inked manhwa/anime (REJECTS waxy plastic 3D/Chinese CG!)
    2. Exactly 2 characters (1 male + 1 female) standing side-by-side with clean non-merged bodies
    3. Exact left/right gender identification + head boxes, body boxes, and mouth coordinates
    """
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not groq_key:
        return None

    try:
        with Image.open(img_path) as im:
            thumb = im.convert("RGB").resize((360, 640), Image.LANCZOS)
            buf = io.BytesIO()
            thumb.save(buf, format="JPEG", quality=84)
            b64_str = base64.b64encode(buf.getvalue()).decode("utf-8")

        client = Groq(api_key=groq_key)
        vision_models = get_groq_vision_models(client)
        if not vision_models:
            return None

        prompt = (
            "Inspect this 9:16 illustration strictly as a Manhwa Art Director.\n"
            "1. Check art_style: true ONLY if it has crisp 2D black ink outlines and flat 2D anime/manhwa cel shading. "
            "Set is_crisp_2d_manhwa to false if it looks 3D, semi-realistic, waxy, plastic, airbrushed, or blurry.\n"
            "2. Count total visible people (character_count). Check if the two characters stand cleanly side-by-side "
            "(side_by_side: true) vs merged into one jacket/torso or stacked vertically one behind the other (false).\n"
            "3. Check clean_anatomy: false if bodies/clothes fuse weirdly, hands look deformed, or there are extra heads.\n"
            "4. Identify the LEFT character and RIGHT character separately: their gender ('male' or 'female'), "
            "head box [x1,y1,x2,y2] (including full hair & chin), body box [x1,y1,x2,y2], and mouth [mx,my] "
            "in normalized 0..1000 coordinates (0,0 top-left to 1000,1000 bottom-right).\n"
            "Output ONLY raw JSON:\n"
            '{"is_crisp_2d_manhwa":true,"character_count":2,"side_by_side":true,"clean_anatomy":true,'
            '"reject_reason":"","left_gender":"male","right_gender":"female",'
            '"left_head":[x1,y1,x2,y2],"left_body":[x1,y1,x2,y2],"left_mouth":[mx,my],'
            '"right_head":[x1,y1,x2,y2],"right_body":[x1,y1,x2,y2],"right_mouth":[mx,my]}'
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
                    max_tokens=360,
                    temperature=0.0
                )
                data = extract_json_object(res.choices[0].message.content)

                lh = data.get("left_head")
                rh = data.get("right_head")
                if not (isinstance(lh, list) and len(lh) == 4 and isinstance(rh, list) and len(rh) == 4):
                    continue

                def to_px_box(b, min_w=70, min_h=80):
                    vals = [float(v) for v in b]
                    sx = 1080.0 if max(vals) <= 1.5 else 1.08
                    sy = 1920.0 if max(vals) <= 1.5 else 1.92
                    x1 = max(0, min(1060, int(round(vals[0] * sx))))
                    y1 = max(0, min(1880, int(round(vals[1] * sy))))
                    x2 = max(x1 + min_w, min(1080, int(round(vals[2] * sx))))
                    y2 = max(y1 + min_h, min(1920, int(round(vals[3] * sy))))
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

                l_head = to_px_box(lh)
                r_head = to_px_box(rh)
                lb_raw, rb_raw = data.get("left_body"), data.get("right_body")
                l_body = to_px_box(lb_raw, 120, 200) if (isinstance(lb_raw, list) and len(lb_raw) == 4) else infer_body_box_from_head(l_head)
                r_body = to_px_box(rb_raw, 120, 200) if (isinstance(rb_raw, list) and len(rb_raw) == 4) else infer_body_box_from_head(r_head)
                l_mouth = to_px_pt(data.get("left_mouth"), l_head)
                r_mouth = to_px_pt(data.get("right_mouth"), r_head)

                # Ensure left_head actually has smaller X than right_head
                if (l_head[0] + l_head[2]) > (r_head[0] + r_head[2]):
                    l_head, r_head = r_head, l_head
                    l_body, r_body = r_body, l_body
                    l_mouth, r_mouth = r_mouth, l_mouth
                    lg = str(data.get("right_gender", "male")).lower().strip()
                    rg = str(data.get("left_gender", "female")).lower().strip()
                else:
                    lg = str(data.get("left_gender", "male")).lower().strip()
                    rg = str(data.get("right_gender", "female")).lower().strip()

                is_2d = bool(data.get("is_crisp_2d_manhwa", False))
                cnt = int(data.get("character_count", 2))
                sbs = bool(data.get("side_by_side", False))
                anat = bool(data.get("clean_anatomy", False))
                valid_pair = {lg, rg} == {"male", "female"}
                horiz_sep = abs(((l_head[0] + l_head[2]) * 0.5) - ((r_head[0] + r_head[2]) * 0.5))

                reasons = []
                if not is_2d:
                    reasons.append("plastic/3D/non-2D style")
                if cnt != 2:
                    reasons.append(f"character_count={cnt}")
                if not sbs or horiz_sep < 115:
                    reasons.append(f"not side-by-side (dx={horiz_sep:.0f})")
                if not anat:
                    reasons.append("bad/merged anatomy")
                if not valid_pair:
                    reasons.append(f"invalid gender pair ({lg}/{rg})")
                if data.get("reject_reason") and reasons:
                    reasons.append(str(data["reject_reason"])[:50])

                # Compute composite quality score for best-candidate tie-breaking
                qc_score = (
                    (40 if is_2d else 0)
                    + (25 if cnt == 2 else 0)
                    + (15 if valid_pair else 0)
                    + (10 if (sbs and horiz_sep >= 115) else 0)
                    + (10 if anat else 0)
                )

                return {
                    "passed": (len(reasons) == 0),
                    "qc_score": qc_score,
                    "is_2d": is_2d,
                    "reasons": reasons,
                    "left_gender": lg,
                    "right_gender": rg,
                    "left_head": l_head,
                    "left_body": l_body,
                    "left_mouth": l_mouth,
                    "right_head": r_head,
                    "right_body": r_body,
                    "right_mouth": r_mouth,
                    "source": f"vision:{v_model}"
                }
            except Exception as ve:
                print(f"   ⚠️ Vision QC {v_model} skipped ({ve})")
                time.sleep(3)
                continue
    except Exception as e:
        print(f"   ⚠️ Vision QC setup error ({e})")
    return None


def detect_landmarks_cv_fallback(img_path):
    """Backup face-cluster landmark detector if Groq Vision is temporarily offline."""
    b_def = (175, 420, 415, 760)
    g_def = (655, 470, 895, 810)
    res = {
        "boy_box": b_def, "boy_body": infer_body_box_from_head(b_def), "boy_mouth": (320, 675),
        "girl_box": g_def, "girl_body": infer_body_box_from_head(g_def), "girl_mouth": (740, 725),
        "source": "cv-default"
    }
    try:
        with Image.open(img_path) as im:
            rgb = np.array(im.convert("RGB").resize((1080, 1920)), dtype=np.float32)

        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        skin = (r > 155) & (g > 110) & (b > 85) & ((r - g) > 8) & ((r - b) > 16) & ((r - b) < 125) & (g > b)
        y_min, y_max = 100, 1200

        def scan_half(x0, x1, is_left):
            sub = skin[y_min:y_max, x0:x1]
            dense_rows = np.where(np.sum(sub, axis=1) >= 22)[0]
            if len(dense_rows) < 25:
                return None
            top_rel = int(dense_rows[0])
            bot_rel = min(y_max - y_min - 1, top_rel + 290)
            ys, xs = np.where(sub[top_rel:bot_rel, :])
            if len(ys) < 300:
                return None
            fx1, fx2 = int(x0 + np.percentile(xs, 10)), int(x0 + np.percentile(xs, 90))
            fy1, fy2 = int(y_min + top_rel + np.percentile(ys, 8)), int(y_min + top_rel + np.percentile(ys, 88))
            fw, fh = max(130, min(310, fx2 - fx1)), max(140, min(320, fy2 - fy1))
            cx = int(x0 + np.median(xs))
            hbox = (max(20, cx - int(fw * 0.65)), max(20, fy1 - int(fh * 0.48)),
                    min(1060, cx + int(fw * 0.65)), min(1400, fy2 + int(fh * 0.12)))
            shift = int(fw * 0.14) if is_left else -int(fw * 0.14)
            mouth = (max(hbox[0] + 10, min(hbox[2] - 10, cx + shift)),
                     max(hbox[1] + 20, min(hbox[3] - 10, fy1 + int(fh * 0.72))))
            return hbox, infer_body_box_from_head(hbox), mouth

        lr = scan_half(30, 535, True)
        rr = scan_half(545, 1050, False)
        if lr:
            res["boy_box"], res["boy_body"], res["boy_mouth"] = lr
            res["source"] = "cv-face-cluster"
        if rr:
            res["girl_box"], res["girl_body"], res["girl_mouth"] = rr
            res["source"] = "cv-face-cluster"
    except Exception:
        pass
    return res


def finalize_alignment_from_qc(img_path, qc):
    """
    Guarantees Boy is ALWAYS on the LEFT and Girl is ALWAYS on the RIGHT:
    If Vision detected female on left & male on right, mirrors the clean text-free artwork
    horizontally and transforms every single coordinate cleanly!
    """
    if not qc:
        return detect_landmarks_cv_fallback(img_path)

    def flip_box(b):
        return (1080 - b[2], b[1], 1080 - b[0], b[3])

    def flip_pt(p):
        return (1080 - p[0], p[1])

    if qc["left_gender"] == "female" and qc["right_gender"] == "male":
        with Image.open(img_path) as im:
            im.transpose(Image.FLIP_LEFT_RIGHT).save(img_path, "JPEG", quality=96)
        print("   🔄 Guaranteed Alignment: Mirrored swapped frame so Boy -> LEFT, Girl -> RIGHT")
        return {
            "boy_box": flip_box(qc["right_head"]),
            "boy_body": flip_box(qc["right_body"]),
            "boy_mouth": flip_pt(qc["right_mouth"]),
            "girl_box": flip_box(qc["left_head"]),
            "girl_body": flip_box(qc["left_body"]),
            "girl_mouth": flip_pt(qc["left_mouth"]),
            "source": qc["source"]
        }

    return {
        "boy_box": qc["left_head"],
        "boy_body": qc["left_body"],
        "boy_mouth": qc["left_mouth"],
        "girl_box": qc["right_head"],
        "girl_body": qc["right_body"],
        "girl_mouth": qc["right_mouth"],
        "source": qc["source"]
    }


def render_verified_manhwa_scene(session, scene, story_seed, idx, total, out_path):
    """
    Zero-Plastic Guaranteed 2D Manhwa Renderer:
    - Calls ONLY gen.pollinations.ai ('flux' -> 'klein') with POLLINATIONS_API_KEY.
    - Runs both Mathematical 2D Ink-Outline check AND Groq Vision AI QC on every candidate.
    - Automatically rejects & regenerates any plastic/3D image, merged torso, 3-person glitch,
      or same-gender frame!
    Returns (True, aligned_landmarks) or (False, None).
    """
    global CURRENT_WORKING_MODEL
    api_key = os.getenv("POLLINATIONS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "❌ POLLINATIONS_API_KEY is missing! Refusing to fall back to blurry plastic legacy servers. "
            "Add your free key from enter.pollinations.ai to GitHub Secrets."
        )

    pos_prompt = build_hushpanel_manhwa_prompt(scene)
    enc_pos = urllib.parse.quote(pos_prompt)
    enc_neg = urllib.parse.quote(NEGATIVE_TAGS)

    if idx > 0:
        time.sleep(5.0)

    trial_models = [CURRENT_WORKING_MODEL] + [m for m in GEN_POLLINATIONS_MODELS if m != CURRENT_WORKING_MODEL]
    print(f"[MANHWA-GEN] Scene {idx + 1}/{total} | Boy: {scene['boy_outfit']} | Girl: {scene['girl_outfit']}")

    # Up to 4 clean generation attempts per scene (alternating seeds & flux/klein only)
    attempt_plan = [
        (trial_models[0], story_seed + idx),
        (trial_models[0], story_seed + (idx * 73) + 19),
        (trial_models[1 % len(trial_models)], story_seed + (idx * 131) + 41),
        (trial_models[0], story_seed + (idx * 197) + 89),
    ]

    tmp_path = f"workspace/tmp_cand_{idx}.jpg"
    best_cand = None  # (score, pil_img, qc, model_used)

    for step_idx, (model_name, seed) in enumerate(attempt_plan):
        url = (
            f"https://gen.pollinations.ai/image/{enc_pos}"
            f"?model={urllib.parse.quote(model_name)}&width=768&height=1344"
            f"&seed={seed}&negative_prompt={enc_neg}&nologo=true&enhance=false"
        )
        try:
            res = session.get(url, headers={"Authorization": f"Bearer {api_key}"}, timeout=85)
            ctype = res.headers.get("Content-Type", "")
            if res.status_code == 200 and "image" in ctype:
                ok, sharpness, ink_dens, pil_im = evaluate_artwork_bytes(res.content)
                if not ok or pil_im is None:
                    print(f"   ⚠️ Invalid/blank bytes from '{model_name}'. Retrying...")
                    time.sleep(6)
                    continue

                finalize_vertical_art(pil_im, tmp_path)
                qc = inspect_frame_with_vision_ai(tmp_path)

                if qc:
                    print(
                        f"   ↳ '{model_name}' (seed={seed}) | Sharp={sharpness:.0f} Ink={ink_dens:.2f}% "
                        f"| VisionQC={qc['qc_score']}/100 ({qc['left_gender']}/{qc['right_gender']})"
                    )
                    # Hard pass: crisp 2D manhwa, 2 characters, side-by-side, clean anatomy, 1M+1F
                    if qc["passed"] and sharpness >= 45.0:
                        CURRENT_WORKING_MODEL = model_name
                        os.replace(tmp_path, out_path)
                        lm = finalize_alignment_from_qc(out_path, qc)
                        print(f"✅ Scene {idx + 1}/{total} PASSED 2D Manhwa QC ({model_name}) -> {out_path}")
                        return True, lm

                    print(f"   ❌ Rejected take: {', '.join(qc['reasons'])} — regenerating...")
                    # Keep as fallback ONLY if it is genuinely 2D Manhwa (never keep plastic 3D!)
                    if qc["is_2d"] and qc["qc_score"] >= 65:
                        rank = qc["qc_score"] + min(15.0, ink_dens * 3.0)
                        if best_cand is None or rank > best_cand[0]:
                            best_cand = (rank, pil_im.copy(), qc, model_name)
                    time.sleep(5)
                    continue
                else:
                    # If Groq Vision is temporarily offline, enforce mathematical 2D ink-outline threshold
                    print(f"   ↳ '{model_name}' (Vision offline) | Sharp={sharpness:.0f} Ink={ink_dens:.2f}%")
                    if sharpness >= 65.0 and ink_dens >= 1.2:
                        CURRENT_WORKING_MODEL = model_name
                        os.replace(tmp_path, out_path)
                        lm = finalize_alignment_from_qc(out_path, None)
                        print(f"✅ Scene {idx + 1}/{total} accepted via 2D Ink Gate ({model_name}) -> {out_path}")
                        return True, lm
                    time.sleep(5)
                    continue

            if res.status_code == 402:
                print(f"   ⚠️ '{model_name}' returned HTTP 402 (Pollen limit). Trying alternate 2D model...")
            else:
                print(f"   ⏳ '{model_name}' returned HTTP {res.status_code}. Waiting {10 + step_idx * 3}s...")
            time.sleep(10 + step_idx * 3)
        except Exception as e:
            print(f"   ⏳ Network retry on '{model_name}' ({e}). Waiting 8s...")
            time.sleep(8)

    # Use best verified 2D candidate ONLY if it passed the 2D Manhwa style check
    if best_cand is not None:
        _, pil_im, qc, model_name = best_cand
        finalize_vertical_art(pil_im, out_path)
        lm = finalize_alignment_from_qc(out_path, qc)
        print(f"✅ Scene {idx + 1}/{total} saved best verified 2D take ({model_name}, QC={qc['qc_score']}/100)")
        return True, lm

    print(f"⚠️ Scene {idx + 1}/{total} skipped (refusing to publish plastic/glitched artwork).")
    return False, None


# ==============================================================================
# 3. 360° MULTI-ZONE INTEGRAL-IMAGE BUBBLE SOLVER (ZERO AGE BADGES!)
# ==============================================================================

def build_integral_image(grid):
    padded = np.pad(grid, ((1, 0), (1, 0)), mode="constant", constant_values=0.0)
    return np.cumsum(np.cumsum(padded, axis=0), axis=1)


def build_visual_energy_grid(img_path, landmarks, grid_scale=4):
    """
    270x480 Visual Importance & Hard Exclusion Grid (NO age badges -> full clean top headroom!):
    Protects both heads, both bodies, outer borders, and YouTube Shorts mobile UI safe zones.
    """
    GW = 1080 // grid_scale  # 270
    GH = 1920 // grid_scale  # 480

    with Image.open(img_path) as im:
        gray = np.array(im.convert("L").resize((GW, GH), Image.BILINEAR), dtype=np.float64)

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

    # Clean screen safe margins (NO top-corner age badges anymore!)
    forbid_rect(0, 0, 1080, 36, 1e6)
    forbid_rect(0, 0, 22, 1920, 1e6)
    forbid_rect(1058, 0, 1080, 1920, 1e6)

    # YouTube Shorts Mobile UI Safe Exclusion (bottom title/caption + right Like/Comment/Share column)
    forbid_rect(0, 1470, 1080, 1920, 1e6)
    forbid_rect(900, 860, 1080, 1920, 1e6)

    # Both Character Heads (Hard Keep-Out Halo)
    for hkey in ("boy_box", "girl_box"):
        hx1, hy1, hx2, hy2 = landmarks[hkey]
        forbid_rect(hx1 - 22, hy1 - 22, hx2 + 22, hy2 + 16, 1e6)

    # Both Character Bodies (Protects chests/shoulders while leaving clean side/chin pockets open)
    for bkey in ("boy_body", "girl_body"):
        bx1, by1, bx2, by2 = landmarks[bkey]
        forbid_rect(bx1 - 10, by1, bx2 + 10, by2, 8e5)

    return energy


def measure_bubble_geometry(text):
    clean_t = ascii_clean(text)
    wrap_w = 14 if len(clean_t) <= 26 else 17
    wrapped = "\n".join(textwrap.wrap(clean_t, width=wrap_w)[:3])

    font = load_font(29 * 2)
    tmp = ImageDraw.Draw(Image.new("L", (8, 8)))
    bbox = tmp.multiline_textbbox((0, 0), wrapped, font=font, align="center", spacing=7 * 2)
    tw = (bbox[2] - bbox[0]) / 2.0
    th = (bbox[3] - bbox[1]) / 2.0

    rx = max(124, min(216, int(round(tw * 0.5 + 42))))
    ry = max(62, min(108, int(round(th * 0.5 + 32))))
    return wrapped, rx, ry


def solve_360_bubble_placement(energy_grid, rx, ry, speaker_box, other_box, speaker_side, bubble_order=0, grid_scale=4):
    """
    360° Multi-Zone Radial Energy-Minimization Solver with Strict Side-Ownership Guard:
    - Evaluates above, beside, and below-chin pockets simultaneously.
    - Locks tight radial proximity (34..115px) so no bubble ever floats in empty air.
    - Hard midpoint boundary prevents Girl's bubble from jumping over to Boy's side (and vice versa!).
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
    hcx, hcy = (hx1 + hx2) * 0.5, (hy1 + hy2) * 0.5
    ocx, ocy = (ox1 + ox2) * 0.5, (oy1 + oy2) * 0.5
    mid_x = (hcx + ocx) * 0.5

    px = np.clip(cx_px, float(hx1), float(hx2))
    py = np.clip(cy_px, float(hy1), float(hy2))
    vx = px - cx_px
    vy = py - cy_px
    dist_center = np.hypot(vx, vy)
    safe_dist = np.maximum(dist_center, 1e-6)
    ux = vx / safe_dist
    uy = vy / safe_dist

    r_dir = 1.0 / np.maximum(1e-6, np.hypot(ux / float(rx), uy / float(ry)))
    air_gap = dist_center - r_dir

    ideal_gap = 56.0
    gap_cost = np.where(
        air_gap < 24.0,
        6500.0 + (24.0 - air_gap) * 120.0,
        np.where(
            air_gap <= 112.0,
            0.008 * (air_gap - ideal_gap) ** 2,
            0.008 * (112.0 - ideal_gap) ** 2 + 0.048 * (air_gap - 112.0) ** 2
        )
    )
    gap_cost = gap_cost + np.where(air_gap > 210.0, 4500.0, 0.0)

    # All 3 zones open: Above (0), Side (+14), Below-Chin (+20)
    zone_cost = np.where(cy_px < hy1, 0.0, np.where(cy_px <= hy2 + 40.0, 14.0, 20.0))
    if bubble_order >= 2:
        zone_cost = np.where(cy_px > hy2, zone_cost - 18.0, zone_cost)

    # Strict speaker-side ownership: Boy stays left of mid_x + 45, Girl stays right of mid_x - 45
    if speaker_side == "left":
        side_pen = np.where(cx_px > (mid_x + 45.0), 1800.0 + (cx_px - mid_x) * 2.5, 0.0)
    else:
        side_pen = np.where(cx_px < (mid_x - 45.0), 1800.0 + (mid_x - cx_px) * 2.5, 0.0)

    dist_self = np.hypot(cx_px - hcx, cy_px - hcy)
    dist_other = np.hypot(cx_px - ocx, cy_px - ocy)
    attr_pen = np.where(dist_other < dist_self * 0.95, 950.0, 0.0)

    total_cost = mean_occ + gap_cost + zone_cost + side_pen + attr_pen
    best_flat = int(np.argmin(total_cost))
    best_iy, best_ix = divmod(best_flat, nx)

    best_cx = max(rx + 24, min(1056 - rx, int(round((best_ix + bw * 0.5) * grid_scale))))
    best_cy = max(ry + 40, min(1450 - ry, int(round((best_iy + bh * 0.5) * grid_scale))))
    return best_cx, best_cy


def compute_smart_360_tail_target(cx, cy, rx, ry, speaker_box, mouth_pt):
    """
    360° Anatomical Tail Router:
    - Bubble BELOW head -> tail launches from TOP of bubble to speaker's CHIN/JAW.
    - Bubble ABOVE head -> tail launches from BOTTOM of bubble to UPPER HEAD/TEMPLE.
    - Bubble BESIDE head -> tail launches from SIDE of bubble to CHEEK/MOUTH/BACK OF HEAD.
    """
    hx1, hy1, hx2, hy2 = speaker_box
    hw = max(60.0, float(hx2 - hx1))
    hh = max(70.0, float(hy2 - hy1))
    hcx, hcy = (hx1 + hx2) * 0.5, (hy1 + hy2) * 0.5

    if cy > hy2 - 15:
        aim_x = mouth_pt[0] * 0.60 + hcx * 0.40
        aim_y = hy2 - hh * 0.08
        zone = "below->chin"
    elif cy < hy1 + 15:
        aim_x = hcx * 0.55 + max(hx1 + hw * 0.2, min(hx2 - hw * 0.2, float(cx))) * 0.45
        aim_y = hy1 + hh * 0.28
        zone = "above->head"
    else:
        aim_x = mouth_pt[0] * 0.55 + hcx * 0.45
        aim_y = mouth_pt[1] * 0.65 + hcy * 0.35
        zone = "side->cheek/head"

    vx, vy = aim_x - cx, aim_y - cy
    dist = math.hypot(vx, vy)
    if dist < 1.0:
        return cx, cy + ry + 55, zone

    ux, uy = vx / dist, vy / dist
    d_bubble = 1.0 / max(1e-6, math.hypot(ux / max(1.0, float(rx)), uy / max(1.0, float(ry))))

    hrx = hw * 0.5 + 15.0
    hry = hh * 0.5 + 15.0
    ox, oy = (cx - hcx) / hrx, (cy - hcy) / hry
    dux, duy = ux / hrx, uy / hry

    A = dux * dux + duy * duy
    B = 2.0 * (ox * dux + oy * duy)
    C = ox * ox + oy * oy - 1.0
    disc = B * B - 4.0 * A * C

    if disc >= 0.0 and A > 1e-8:
        t_hit = (-B - math.sqrt(disc)) / (2.0 * A)
        t_tip = min(t_hit, d_bubble + 190.0) if t_hit > d_bubble + 22.0 else (d_bubble + 38.0)
    else:
        t_tip = min(dist * 0.78, d_bubble + 140.0)

    t_tip = max(d_bubble + 34.0, min(d_bubble + 190.0, t_tip))
    tx = int(round(max(24, min(1056, cx + ux * t_tip))))
    ty = int(round(max(42, min(1870, cy + uy * t_tip))))
    return tx, ty, zone


def mark_bubble_occupied(energy_grid, cx, cy, rx, ry, tx, ty, grid_scale=4):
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
    scale = 2
    W, H = 1080 * scale, 1920 * scale
    cx_s, cy_s = cx * scale, cy * scale
    rx_s, ry_s = rx * scale, ry * scale
    tx_s, ty_s = tx * scale, ty * scale

    mode = str(bubble_mode or "speech").lower().strip()
    if mode not in ("speech", "thought", "whisper", "shout"):
        mode = "speech"

    theta0 = math.atan2((ty_s - cy_s) / max(1.0, ry_s), (tx_s - cx_s) / max(1.0, rx_s))
    perp_x, perp_y = -(ty_s - cy_s), (tx_s - cx_s)
    plen = max(1.0, math.hypot(perp_x, perp_y))
    perp_x, perp_y = perp_x / plen, perp_y / plen
    bow_sign = 1.0 if tx_s >= cx_s else -1.0

    mask = Image.new("L", (W, H), 0)
    mdraw = ImageDraw.Draw(mask)

    if mode == "thought":
        mdraw.ellipse(
            [cx_s - rx_s + 14 * scale, cy_s - ry_s + 12 * scale,
             cx_s + rx_s - 14 * scale, cy_s + ry_s - 12 * scale],
            fill=255
        )
        for i in range(16):
            ang = (2.0 * math.pi * i) / 16
            px = cx_s + (rx_s - 10 * scale) * math.cos(ang)
            py = cy_s + (ry_s - 8 * scale) * math.sin(ang)
            pr = (25 if i % 2 == 0 else 20) * scale
            mdraw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=255)

        sx, sy = super_ellipse_pt(cx_s, cy_s, rx_s + 18 * scale, ry_s + 18 * scale, theta0, exp=2.0)
        ctrl_x = (sx + tx_s) * 0.5 + perp_x * (12 * scale * bow_sign)
        ctrl_y = (sy + ty_s) * 0.5 + perp_y * (12 * scale * bow_sign)

        curve_pts = quad_bezier_points((sx, sy), (ctrl_x, ctrl_y), (tx_s, ty_s), steps=40)
        arc = [0.0]
        for i in range(1, len(curve_pts)):
            arc.append(arc[-1] + math.hypot(curve_pts[i][0] - curve_pts[i - 1][0], curve_pts[i][1] - curve_pts[i - 1][1]))
        total_arc = max(1.0, arc[-1])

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
        for i in range(56):
            th = (math.pi * i) / 28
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
        tb, ib = t[m_bar], in_bar[m_bar]
        bass_env = np.exp(-ib * 1.1) * np.minimum(1.0, ib * 30.0)
        bass = 0.24 * (np.sin(2 * np.pi * bass_f * tb) + 0.35 * np.sin(4 * np.pi * bass_f * tb)) * bass_env
        left[m_bar] += bass
        right[m_bar] += bass

        for bt in range(3):
            m_bt = m_bar & (beat_idx_arr == bt)
            if not np.any(m_bt):
                continue
            tt, nt = t[m_bt], note_t[m_bt]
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
    os.makedirs("assets", exist_ok=True)
    os.makedirs("workspace", exist_ok=True)

    dur, ch = probe_audio_info(AUDIO_CACHE_PATH)
    if dur >= needed_sec and ch >= 2:
        print(f"✅ Using verified stereo Indila Ethereal Instrumental ({dur:.1f}s): {AUDIO_CACHE_PATH}")
        return AUDIO_CACHE_PATH
    elif os.path.exists(AUDIO_CACHE_PATH) and ch < 2:
        print("🧹 Purging old mono cache so real stereo Indila instrumental can download...")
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
# 5. MAIN HUSHPANEL PIPELINE ASSEMBLER (ZERO AGE TEXT, ZERO PLASTIC ART)
# ==============================================================================

def build_pipeline():
    print("=== STARTING HUSHPANEL ZERO-PLASTIC 2D MANHWA PIPELINE ===")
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
        ok, lm = render_verified_manhwa_scene(session, sc, story_seed, idx, len(scenes), art_path)
        if not ok or not lm:
            continue

        print(
            f"[ALIGNED:{lm['source']}] Scene {idx + 1}: "
            f"BoyHead(L)={lm['boy_box']} Mouth={lm['boy_mouth']} | "
            f"GirlHead(R)={lm['girl_box']} Mouth={lm['girl_mouth']}"
        )

        # Build 2D Saliency + Character + Shorts UI Exclusion Grid (no age badges!)
        energy_grid = build_visual_energy_grid(art_path, lm, grid_scale=4)

        bubbles = sc.get("bubbles", [])[:3]
        scene_dur = 6.0 if len(bubbles) >= 3 else 5.2

        base = ImageClip(art_path).set_duration(scene_dur).resize((1080, 1920))
        layers = [base]

        # Solve 360° Optimal Placement for Every Bubble (Above, Side, or Below-Chin)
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
        raise RuntimeError(f"❌ Aborted: only {len(clips)} verified 2D Manhwa scenes passed QC (minimum 5 required).")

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
