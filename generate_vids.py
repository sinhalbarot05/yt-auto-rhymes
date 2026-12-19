import os
import sys
import io
import re
import json
import time
import math
import wave
import base64
import random
import textwrap
import subprocess
import urllib.parse
import requests

for _pkg in ("yt-dlp", "numpy"):
    try:
        __import__(_pkg.replace("-", "_"))
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", _pkg], check=False)

import numpy as np
from groq import Groq
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from moviepy.editor import ImageClip, AudioFileClip, CompositeVideoClip, concatenate_videoclips

HISTORY_FILE = "story_history.json"
AUDIO_CACHE_PATH = "assets/indila_love_story_ethereal_inst_v7.mp3"

# Provider circuit breakers: trip in <1s on HTTP 401/402/403/quota
PROVIDER_DISABLED = {"cloudflare": False, "pollinations": False, "aihorde": False}

CF_MODELS = [
    "@cf/black-forest-labs/flux-2-klein-4b",
    "@cf/leonardo/phoenix-1.0",
    "@cf/black-forest-labs/flux-1-schnell",
]
ACTIVE_CF_MODEL = CF_MODELS[0]

POLLINATIONS_MODELS = ["flux", "klein"]
ACTIVE_POLLI_MODEL = "flux"

AI_HORDE_PREFERRED = [
    "Nova Flat XL",
    "Nova Anime XL",
    "Animagine XL",
    "Hassaku XL",
    "MeinaMix",
    "Anything v5",
    "Anything Diffusion",
    "Flat-2D Animerge",
    "Anima-Turbo-v1.1",
    "Flux.1-Schnell fp8 (Compact)",
]
AI_HORDE_CACHE = None

# Locked HushPanel couple DNA (matches avatar & banner)
BOY_LOOK = (
    "tall handsome young man, short messy windswept jet-black hair, "
    "sharp violet-grey anime eyes, clean masculine jawline"
)
GIRL_LOOK = (
    "beautiful slender young woman, long wavy black hair past her shoulders, "
    "bright expressive rose-violet anime eyes, soft blush, delicate silver teardrop earrings"
)

COUPLE_NAMES = [
    ("Jihan", "Sera"), ("Doyun", "Haerin"), ("Taemin", "Yuna"), ("Siwoo", "Chaewon"),
    ("Minjae", "Sooyeon"), ("Seojun", "Eunbi"), ("Jaehyun", "Mina"), ("Hyunjin", "Nari"),
    ("Eunwoo", "Jisoo"), ("Dohyun", "Yerin"), ("Junho", "Hana"), ("Yeonjun", "Seoyun"),
    ("Taeoh", "Lina"), ("Ren", "Aria"), ("Kael", "Elina"), ("Kyung", "Bora"),
]

NEGATIVE_TAGS = (
    "3d, cgi, semi-realistic, painterly, oil painting, airbrushed, plastic skin, waxy face, "
    "photorealistic, real person, douyin style, chinese 3d, blurry, soft focus, "
    "merged bodies, fused clothing, stacked characters, standing behind, three people, extra head, "
    "deformed hands, extra fingers, text, numbers, words, letters, speech bubble, thought bubble, "
    "watermark, logo, signature, cropped head, blonde hair, short hair girl, chibi, multiple boys, multiple girls"
)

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
    "Bodyguard hired to protect an adult heiress breaks his own strict rules when she cries alone under night fireworks",
]


def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"used_titles": [], "used_plots": [], "used_dialogues": [], "used_couples": [], "total_runs": 0}


def save_history(h):
    h["used_titles"] = h.get("used_titles", [])[-25:]
    h["used_plots"] = h.get("used_plots", [])[-8:]
    h["used_dialogues"] = h.get("used_dialogues", [])[-30:]
    h["used_couples"] = h.get("used_couples", [])[-10:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(h, f, indent=2, ensure_ascii=False)


def load_font(size):
    for p in (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def ascii_clean(text):
    cleaned = "".join(c for c in str(text) if 32 <= ord(c) <= 126)
    return " ".join(cleaned.split()) or "..."


def sanitize_fragment(raw_text, fallback, max_parts=6):
    if not raw_text:
        return fallback
    cleaned = re.sub(r"\b\d+\s*(yo|y/o|years?\s*old)\b", "", str(raw_text).lower())
    for banned in (
        "manhwa style", "korean webtoon", "2d anime illustration", "2d anime",
        "painterly", "3d", "cgi", "realistic", "close-up", "closeup",
        "blonde", "brown hair", "silver hair", "white hair", "red hair",
        "blue eyes", "green eyes", "amber eyes", "ponytail", "short hair",
        "lens flare", "sparkle burst", "hugging tightly", "from behind",
        "child", "kid", "minor", "loli", "shota",
    ):
        cleaned = cleaned.replace(banned, "")
    parts = [p.strip() for p in cleaned.split(",") if len(p.strip()) >= 2]
    return ", ".join(parts[:max_parts]) if parts else fallback


def extract_json_object(raw_text):
    text = str(raw_text or "").strip()
    if "```" in text:
        for blk in text.split("```"):
            cand = blk.lstrip("jsonJSON").strip()
            if cand.startswith("{") and cand.endswith("}"):
                return json.loads(cand)
    s, e = text.find("{"), text.rfind("}")
    return json.loads(text[s:e + 1]) if (s != -1 and e > s) else json.loads(text)


# ==============================================================================
# 1. GROQ STORY ARCHITECT
# ==============================================================================

def pick_couple_names(history):
    used = set(history.get("used_couples", []))
    avail = [p for p in COUPLE_NAMES if f"{p[0]}&{p[1]}" not in used] or COUPLE_NAMES
    return random.choice(avail)


def get_free_groq_models(client):
    try:
        all_ids = [m.id for m in client.models.list().data]
    except Exception:
        return ["qwen/qwen3.8-27b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
    blocked = ("gpt-oss", "whisper", "orpheus", "canopylabs", "guard", "tts", "playai", "embed", "vision", "audio", "speech", "safeguard", "allam")
    valid = [m for m in all_ids if not any(b in m.lower() for b in blocked)]
    prio = ["qwen/qwen3.8-27b", "qwen/qwen3-32b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "gemma2-9b-it", "llama3-70b-8192", "llama3-8b-8192"]
    return [p for p in prio if p in valid] + [m for m in valid if m not in prio] or ["qwen/qwen3.8-27b"]


def normalize_scene(sc):
    bubbles = []
    if isinstance(sc.get("bubbles"), list) and len(sc["bubbles"]) >= 2:
        for b in sc["bubbles"][:3]:
            sp = "girl" if str(b.get("speaker", "boy")).lower().strip() in ("girl", "female", "her", "she", "right") else "boy"
            md = str(b.get("mode", "speech")).lower().strip()
            md = md if md in ("speech", "thought", "whisper", "shout") else "speech"
            txt = ascii_clean(b.get("text", ""))
            if txt and txt != "...":
                bubbles.append({"speaker": sp, "mode": md, "text": txt})
    if len(bubbles) < 2:
        bubbles = []
        if sc.get("male_line"):
            bubbles.append({"speaker": "boy", "mode": str(sc.get("male_mode", "speech")).lower(), "text": ascii_clean(sc["male_line"])})
        if sc.get("female_line"):
            bubbles.append({"speaker": "girl", "mode": str(sc.get("female_mode", "thought")).lower(), "text": ascii_clean(sc["female_line"])})

    bl = [b["text"] for b in bubbles if b["speaker"] == "boy"]
    gl = [b["text"] for b in bubbles if b["speaker"] == "girl"]
    if bl:
        sc["male_line"] = bl[0]
    if gl:
        sc["female_line"] = gl[0]

    sc["boy_outfit"] = sanitize_fragment(sc.get("boy_outfit", ""), "tailored black coat over dark shirt", 3)
    sc["girl_outfit"] = sanitize_fragment(sc.get("girl_outfit", ""), "soft ivory blouse and pastel cardigan", 3)
    sc["setting_and_mood"] = sanitize_fragment(
        sc.get("setting_and_mood") or sc.get("scene_tags", ""),
        "evening city street, soft rain, warm streetlamp glow, looking at each other", 6,
    )
    sc["scene_tags"] = f"{sc['boy_outfit']}, {sc['girl_outfit']}, {sc['setting_and_mood']}"
    sc["bubbles"] = bubbles[:3]
    return sc


def procedural_story(history, plot, boy, girl):
    ep = history.get("total_runs", 0) + 1
    used = set(history.get("used_titles", []))
    templates = [
        ("Rescued By His Older Brother", f"Left In The Rain… Until {boy} Stepped In ☔💔 #Shorts #manhwa #lovestory", [
            ("black tailored trench coat over white shirt", "soft lavender cardigan over white dress", "rainy night sidewalk, glowing warm streetlamps, concerned expression, teardrops", [("boy", "speech", f"{girl}, why are you soaking wet?"), ("girl", "whisper", "Your brother forgot my birthday again...")]),
            ("black tailored trench coat", "soft lavender cardigan", "sharing black umbrella in falling rain, city lights, tender gaze, blushing", [("boy", "speech", "Take my umbrella. Come with me."), ("girl", "thought", "Why is his gaze so warm?"), ("boy", "thought", "I will never let her cry alone.")]),
            ("dark navy shirt with rolled sleeves", "pastel pink blouse", "warm cafe table, small birthday cake, gentle smile, surprised blush", [("boy", "speech", "I bought the cake he forgot."), ("girl", "thought", "No one ever treasured me like this...")]),
            ("sharp black suit and charcoal tie", "pale blue evening dress", "bright hotel lobby, chandeliers, protective gaze, soft emotion", [("boy", "shout", "Step back! You lost your chance!"), ("girl", "thought", f"{boy} stood right in front of me...")]),
            ("charcoal blazer over black turtleneck", "cream silk blouse", "night rooftop balcony, starry sky, glowing skyline, heartfelt eye contact", [("boy", "whisper", "I loved you in silence for years."), ("girl", "speech", f"Stay with me, {boy}. Never let go."), ("girl", "thought", "My heart beats only for him.")]),
            ("navy formal suit jacket", "soft white sundress", "cherry blossom park at sunset, pink petals, ring box, happy tears", [("boy", "speech", f"Marry me, {girl}. Be my forever."), ("girl", "speech", "Yes! Only you, always.")]),
            ("classic black tuxedo", "white lace bridal gown and veil", "sunlit flower garden, floating white petals, bright joyful smiles", [("boy", "thought", "I will guard her smile forever."), ("girl", "thought", "Losing the wrong one led me to you.")]),
        ]),
        ("Contract Marriage to Devotion", f"She Signed Divorce Papers… {boy} Tore Them Apart 💔🔥 #Shorts #manhwa #lovestory", [
            ("black tailored suit and white shirt", "ivory silk blouse", "modern office window, serious expression, quiet tension", [("boy", "speech", "Remember our rule. Never fall in love."), ("girl", "thought", "Why does his cold voice hurt?")]),
            ("dark coat over grey sweater", "soft cream knit cardigan", "living room evening lamp light, worried gaze, gentle blush", [("boy", "thought", "She waited up for me again..."), ("girl", "whisper", f"{boy}, you're finally home.")]),
            ("dark trench coat", "pale lavender blouse", "rainy glass hallway, white envelope, teary eyes, shocked gaze", [("girl", "whisper", "I signed the divorce papers for you."), ("boy", "thought", "She thinks I want her to leave?!")]),
            ("black tailored blazer", "pale lavender blouse", "torn white paper falling, twilight window, intense emotional gaze", [("boy", "shout", f"I'm tearing this up, {girl}!"), ("girl", "thought", "His hands are actually shaking..."), ("boy", "speech", "You are not leaving my side.")]),
            ("black coat over white shirt", "pastel pink coat", "rainy street under streetlamps, sharing umbrella, loving smile", [("boy", "whisper", "The contract was just my excuse."), ("girl", "speech", "You loved me from day one?")]),
            ("sharp navy tuxedo", "ivory evening gown", "starry rooftop garden, city lights, diamond ring, radiant smiles", [("boy", "speech", "No more contracts. Marry me for real."), ("girl", "speech", f"Only if you never let go, {boy}.")]),
            ("black formal suit", "white bridal lace dress", "sunset balcony, glowing sky, flower petals, warm loving smiles", [("boy", "thought", "She was my only weakness all along."), ("girl", "thought", "His cold mask melted only for me.")]),
        ]),
    ]
    trope, title, raw_scenes = random.choice(templates)
    if title in used:
        title = f"{trope} ❤️✨ Ep.{ep} #Shorts #manhwa #lovestory"
    scenes = [
        normalize_scene({
            "boy_outfit": bo, "girl_outfit": go, "setting_and_mood": st,
            "bubbles": [{"speaker": s, "mode": m, "text": t} for s, m, t in bs],
        })
        for bo, go, st, bs in raw_scenes
    ]
    return {"trope": trope, "plot_used": plot, "boy_name": boy, "girl_name": girl, "video_title": title, "scenes": scenes}


def generate_story(history):
    boy, girl = pick_couple_names(history)
    custom = os.getenv("CUSTOM_STORY_THEME", "").strip()
    if custom:
        plot = custom
    else:
        used_p = history.get("used_plots", [])[-5:]
        plot = random.choice([p for p in ROMANCE_PLOTS if p not in used_p] or ROMANCE_PLOTS)

    sys_msg = (
        "You are an elite Korean Manhwa romance writer for HushPanel. "
        "Write an emotional 7-scene adult romance Short (university/career age) "
        "contrasting spoken words vs silent inner thoughts. Output strictly valid JSON."
    )
    usr_msg = f"""Create a new 7-scene Korean Manhwa romance Short (EXACTLY 7 scenes).
Seed: {int(time.time())}-{random.randint(1000,9999)} | Male="{boy}", Female="{girl}"
Plot: "{plot}"
Avoid titles: {json.dumps(history.get('used_titles', [])[-5:])}
Avoid lines: {json.dumps(history.get('used_dialogues', [])[-8:])}

RULES:
1. Adults only. Use {boy} and {girl} naturally in a couple lines. NO age numbers.
2. Each scene has "bubbles": 2 items (3 items on 2 climax scenes):
   - "speaker": "boy" or "girl"
   - "mode": "speech", "thought", "whisper", or "shout"
   - "text": 4 to 7 punchy English words.
3. Keep outfits strictly separate:
   - "boy_outfit": dark tailored clothing phrase
   - "girl_outfit": light/pastel clothing phrase
   - "setting_and_mood": 4-6 tags for place, lighting, mood ONLY (no hair/eye colors, no hug-from-behind).

JSON Schema:
{{"trope":"4-word trope","video_title":"Title with emojis #Shorts #manhwa #lovestory","scenes":[{{"boy_outfit":"black coat","girl_outfit":"lavender cardigan","setting_and_mood":"rainy night street, sharing umbrella","bubbles":[{{"speaker":"boy","mode":"speech","text":"Take my umbrella right now."}},{{"speaker":"girl","mode":"thought","text":"He came back for me..."}}]}}]}}"""

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            client = Groq(api_key=groq_key)
            for model in get_free_groq_models(client)[:4]:
                try:
                    print(f"[STORY] Requesting 7-scene script ({boy} & {girl}) via Groq ({model})...")
                    res = client.chat.completions.create(
                        model=model,
                        messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": usr_msg}],
                        response_format={"type": "json_object"},
                        max_tokens=940,
                        temperature=0.84,
                    )
                    data = extract_json_object(res.choices[0].message.content)
                    if len(data.get("scenes", [])) >= 6:
                        data.update({"plot_used": plot, "boy_name": boy, "girl_name": girl})
                        data["scenes"] = [normalize_scene(s) for s in data["scenes"][:8]]
                        print(f"✅ Story Ready ({len(data['scenes'])} scenes): {data.get('video_title')}")
                        return data
                except Exception as e:
                    print(f"⚠️ Groq {model} skipped ({e})")
                    time.sleep(2)
        except Exception:
            pass
    return procedural_story(history, plot, boy, girl)


# ==============================================================================
# 2. MULTI-PROVIDER FREE 2D MANHWA IMAGE ENGINE (CIRCUIT BREAKERS)
# ==============================================================================

def build_prompt(scene, danbooru=False):
    bo = scene.get("boy_outfit", "black tailored coat over dark shirt")
    go = scene.get("girl_outfit", "ivory blouse and pastel cardigan")
    st = scene.get("setting_and_mood", "evening street, warm streetlamp glow, looking at each other")
    if danbooru:
        return (
            f"masterpiece, best quality, manhwa style, 2d comic panel, flat cel shading, crisp black ink outlines, "
            f"1boy, 1girl, couple standing side by side, waist-up two-shot, clear space between characters, "
            f"boy on left, short messy black hair, violet-grey eyes, {bo}, "
            f"girl on right, long wavy black hair, rose-violet eyes, silver teardrop earrings, {go}, "
            f"{st}, looking at each other, clean background, sharp focus"
        )
    return (
        f"2D Korean manhwa comic panel, flat cel shading, crisp black ink outlines, clean bold lineart, "
        f"vibrant webtoon colors, sharp 2D illustration. Medium waist-up two-shot of two separate people "
        f"standing side by side with clear space between them, centered in frame: "
        f"On the left side stands one {BOY_LOOK}, wearing {bo}; "
        f"On the right side stands one {GIRL_LOOK}, wearing {go}. Scene: {st}. "
        f"Both characters facing each other cleanly, crisp 2D comic aesthetic."
    )


def evaluate_artwork(raw_bytes):
    if not raw_bytes or len(raw_bytes) < 12000:
        return False, 0.0, 0.0, None
    try:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        if im.size[0] < 320 or im.size[1] < 320:
            return False, 0.0, 0.0, None
        arr = np.array(im, dtype=np.float32)
        if np.std(arr) < 20.0:
            return False, 0.0, 0.0, None
        gray = np.array(im.convert("L").resize((540, 960)), dtype=np.float32)
        lap = -4.0 * gray[1:-1, 1:-1] + gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:]
        gx = np.abs(gray[1:-1, 2:] - gray[1:-1, :-2])
        gy = np.abs(gray[2:, 1:-1] - gray[:-2, 1:-1])
        ink = float(np.mean((gray[1:-1, 1:-1] < 85.0) & (np.hypot(gx, gy) > 45.0))) * 100.0
        return True, float(np.var(lap)), ink, im
    except Exception:
        return False, 0.0, 0.0, None


def finalize_vertical_art(im, out_path, trim_wm=False):
    w, h = im.size
    crop = im.crop((int(w * 0.018), int(h * 0.005), int(w * 0.982), int(h * 0.965))) if trim_wm else im
    cw, ch = crop.size
    target = 1080.0 / 1920.0
    ratio = cw / float(ch)
    if abs(ratio - target) > 0.02:
        if ratio > target:
            nw = int(ch * target)
            crop = crop.crop(((cw - nw) // 2, 0, (cw - nw) // 2 + nw, ch))
        else:
            nh = int(cw / target)
            top = max(0, (ch - nh) // 3)
            crop = crop.crop((0, top, cw, top + nh))
    fitted = crop.resize((1080, 1920), Image.LANCZOS)
    fitted = fitted.filter(ImageFilter.UnsharpMask(radius=1.1, percent=120, threshold=3))
    ImageEnhance.Color(fitted).enhance(1.06).save(out_path, "JPEG", quality=96)


def _extract_cf_bytes(res):
    ctype = (res.headers.get("Content-Type") or "").lower()
    if "image" in ctype or "octet-stream" in ctype:
        return res.content
    try:
        data = res.json()
        b64 = (data.get("result") or {}).get("image") if isinstance(data.get("result"), dict) else data.get("image")
        if isinstance(b64, str) and b64:
            if b64.startswith("data:") and "," in b64:
                b64 = b64.split(",", 1)[1]
            return base64.b64decode(b64)
    except Exception:
        pass
    return None


def call_cloudflare(session, scene, seed):
    global ACTIVE_CF_MODEL
    if PROVIDER_DISABLED["cloudflare"]:
        return None, None
    acct = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    tok = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not acct or not tok:
        PROVIDER_DISABLED["cloudflare"] = True
        return None, None

    prompt = build_prompt(scene, danbooru=False)
    for model_id in [ACTIVE_CF_MODEL] + [m for m in CF_MODELS if m != ACTIVE_CF_MODEL]:
        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model_id}"
        headers = {"Authorization": f"Bearer {tok}"}
        try:
            if "flux-2-klein" in model_id:
                files = {"prompt": (None, prompt), "width": (None, "768"), "height": (None, "1344"), "seed": (None, str(seed))}
                res = session.post(url, headers=headers, files=files, timeout=75)
            elif "phoenix" in model_id:
                payload = {"prompt": prompt, "negative_prompt": NEGATIVE_TAGS, "width": 768, "height": 1344, "num_steps": 20, "guidance": 4.5, "seed": int(seed)}
                res = session.post(url, headers=headers, json=payload, timeout=75)
            else:
                res = session.post(url, headers=headers, json={"prompt": prompt, "steps": 6}, timeout=75)

            if res.status_code == 200:
                raw = _extract_cf_bytes(res)
                if raw and len(raw) > 12000:
                    ACTIVE_CF_MODEL = model_id
                    return raw, f"cf:{model_id.split('/')[-1]}"

            err = (res.text or "")[:180].lower()
            if res.status_code in (401, 402, 403) or any(k in err for k in ("neuron", "quota", "limit exceeded")):
                print(f"   ⚡ Cloudflare circuit breaker (HTTP {res.status_code}). Switching provider.")
                PROVIDER_DISABLED["cloudflare"] = True
                return None, None
            print(f"   ⚠️ Cloudflare '{model_id.split('/')[-1]}' HTTP {res.status_code}.")
        except Exception as e:
            print(f"   ⚠️ Cloudflare '{model_id.split('/')[-1]}' error ({e}).")
    return None, None


def call_pollinations(session, scene, seed):
    global ACTIVE_POLLI_MODEL
    if PROVIDER_DISABLED["pollinations"]:
        return None, None
    key = os.getenv("POLLINATIONS_API_KEY", "").strip()
    if not key:
        PROVIDER_DISABLED["pollinations"] = True
        return None, None

    enc_p = urllib.parse.quote(build_prompt(scene, danbooru=False))
    enc_n = urllib.parse.quote(NEGATIVE_TAGS)
    for m in [ACTIVE_POLLI_MODEL] + [x for x in POLLINATIONS_MODELS if x != ACTIVE_POLLI_MODEL]:
        url = f"https://gen.pollinations.ai/image/{enc_p}?model={urllib.parse.quote(m)}&width=768&height=1344&seed={seed}&negative_prompt={enc_n}&nologo=true&enhance=false"
        try:
            res = session.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=75)
            if res.status_code == 200 and "image" in (res.headers.get("Content-Type") or "").lower() and len(res.content) > 15000:
                ACTIVE_POLLI_MODEL = m
                return res.content, f"polli:{m}"
            if res.status_code in (401, 402):
                print(f"   ⚡ Pollinations exhausted (HTTP {res.status_code}). Circuit breaker tripped.")
                PROVIDER_DISABLED["pollinations"] = True
                return None, None
            print(f"   ⚠️ Pollinations '{m}' HTTP {res.status_code}.")
        except Exception as e:
            print(f"   ⚠️ Pollinations '{m}' error ({e}).")
    return None, None


def get_horde_models(session):
    global AI_HORDE_CACHE
    if AI_HORDE_CACHE is not None:
        return AI_HORDE_CACHE
    active = []
    try:
        r = session.get("https://aihorde.net/api/v2/status/models?type=image", headers={"Client-Agent": "HushPanel:2.0:github-actions"}, timeout=15)
        if r.status_code == 200:
            online = {m["name"]: int(m.get("count", 0)) for m in r.json() if int(m.get("count", 0)) > 0}
            active = [p for p in AI_HORDE_PREFERRED if p in online]
            for name, _ in sorted(online.items(), key=lambda x: -x[1]):
                nl = name.lower()
                if any(k in nl for k in ("anime", "flat", "animagine", "nova", "meina", "anything", "hassaku", "flux")):
                    if name not in active and not any(b in nl for b in ("nsfw", "furry", "real")):
                        active.append(name)
            print(f"[AI-HORDE] Live 2D models online: {active[:6]}")
    except Exception as e:
        print(f"   ⚠️ AI Horde discovery warning ({e}).")
    AI_HORDE_CACHE = active or ["Animagine XL", "Nova Anime XL", "MeinaMix", "Anything v5"]
    return AI_HORDE_CACHE


def call_aihorde(session, scene, seed, offset=0):
    if PROVIDER_DISABLED["aihorde"]:
        return None, None
    key = os.getenv("AI_HORDE_API_KEY", "").strip() or "0000000000"
    is_anon = (key == "0000000000")
    live = get_horde_models(session)
    if not live:
        return None, None

    rot = live[offset % len(live):] + live[:offset % len(live)]
    models = rot[:3]
    flux_only = all("flux" in m.lower() for m in models)
    full_prompt = f"{build_prompt(scene, danbooru=(not flux_only))} ### {NEGATIVE_TAGS}"
    w, h = (384, 640) if is_anon else (576, 1024)
    steps = 4 if flux_only else (22 if is_anon else 26)
    headers = {"apikey": key, "Client-Agent": "HushPanel:2.0:github-actions", "Content-Type": "application/json"}
    payload = {
        "prompt": full_prompt,
        "params": {"width": w, "height": h, "steps": steps, "cfg_scale": 1.0 if flux_only else 7.0, "sampler_name": "k_euler_a", "karras": True, "n": 1, "seed": str(seed)},
        "models": models, "nsfw": False, "censor_nsfw": True, "trusted_workers": False, "slow_workers": True, "r2": True, "allow_downgrade": True,
    }
    try:
        sub = session.post("https://aihorde.net/api/v2/generate/async", headers=headers, json=payload, timeout=30)
        if sub.status_code not in (200, 202):
            print(f"   ⚠️ AI Horde submit HTTP {sub.status_code}: {(sub.text or '')[:140]}")
            if sub.status_code == 401:
                PROVIDER_DISABLED["aihorde"] = True
            return None, None
        job_id = sub.json().get("id")
        if not job_id:
            return None, None
        print(f"   ⏳ AI Horde job {job_id[:8]} queued on {models} ({w}x{h})...")
        t0 = time.time()
        while time.time() - t0 < 110:
            time.sleep(4.0)
            chk = session.get(f"https://aihorde.net/api/v2/generate/check/{job_id}", headers={"Client-Agent": "HushPanel:2.0:github-actions"}, timeout=15)
            if chk.status_code != 200:
                continue
            st = chk.json()
            if st.get("faulted") or not st.get("is_possible", True):
                print("   ⚠️ AI Horde job faulted/impossible.")
                return None, None
            if st.get("done"):
                break
        else:
            try:
                session.delete(f"https://aihorde.net/api/v2/generate/status/{job_id}", headers=headers, timeout=10)
            except Exception:
                pass
            return None, None

        fin = session.get(f"https://aihorde.net/api/v2/generate/status/{job_id}", headers={"Client-Agent": "HushPanel:2.0:github-actions"}, timeout=25)
        gens = fin.json().get("generations") or [] if fin.status_code == 200 else []
        if not gens or gens[0].get("censored"):
            return None, None
        img_val = gens[0].get("img", "")
        used_m = gens[0].get("model", models[0])
        if img_val.startswith("http"):
            dl = session.get(img_val, timeout=35)
            return (dl.content, f"horde:{used_m}") if (dl.status_code == 200 and len(dl.content) > 10000) else (None, None)
        return (base64.b64decode(img_val), f"horde:{used_m}") if img_val else (None, None)
    except Exception as e:
        print(f"   ⚠️ AI Horde error ({e})")
    return None, None


# ==============================================================================
# 3. GROQ VISION QUALITY GATE & LANDMARK ALIGNMENT
# ==============================================================================

def get_vision_models(client):
    try:
        ids = [m.id for m in client.models.list().data]
    except Exception:
        return ["meta-llama/llama-4-scout-17b-16e-instruct"]
    pref = ["meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-128e-instruct"]
    return [p for p in pref if p in ids] + [m for m in ids if ("vision" in m.lower() or "llama-4" in m.lower()) and "guard" not in m.lower() and m not in pref]


def infer_body_box(hb):
    x1, y1, x2, y2 = hb
    cx = (x1 + x2) * 0.5
    hs = max(95, int((x2 - x1) * 0.72))
    return (max(0, int(cx - hs)), max(0, y2 - 10), min(1080, int(cx + hs)), 1920)


def inspect_with_vision(img_path):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        return None
    try:
        with Image.open(img_path) as im:
            buf = io.BytesIO()
            im.convert("RGB").resize((360, 640), Image.LANCZOS).save(buf, format="JPEG", quality=84)
            b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        client = Groq(api_key=key)
        prompt = (
            "Inspect this 9:16 illustration strictly as a Manhwa Art Director.\n"
            "1. is_crisp_2d_manhwa: true ONLY for crisp 2D black ink outlines and flat 2D anime/manhwa cel shading; false for 3D/waxy/plastic/blurry.\n"
            "2. character_count: total visible people. side_by_side: true if standing cleanly side-by-side (false if merged/stacked).\n"
            "3. clean_anatomy: false if bodies/clothes fuse weirdly, hands deform, or extra heads exist.\n"
            "4. For LEFT and RIGHT characters separately give gender ('male'|'female'), head [x1,y1,x2,y2], body [x1,y1,x2,y2], mouth [mx,my] in 0..1000.\n"
            'Output ONLY raw JSON: {"is_crisp_2d_manhwa":true,"character_count":2,"side_by_side":true,"clean_anatomy":true,'
            '"reject_reason":"","left_gender":"male","right_gender":"female","left_head":[0,0,0,0],"left_body":[0,0,0,0],'
            '"left_mouth":[0,0],"right_head":[0,0,0,0],"right_body":[0,0,0,0],"right_mouth":[0,0]}'
        )
        for vm in get_vision_models(client)[:2]:
            try:
                res = client.chat.completions.create(
                    model=vm,
                    messages=[{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}],
                    max_tokens=360, temperature=0.0,
                )
                d = extract_json_object(res.choices[0].message.content)
                lh, rh = d.get("left_head"), d.get("right_head")
                if not (isinstance(lh, list) and len(lh) == 4 and isinstance(rh, list) and len(rh) == 4):
                    continue

                def box_px(b, mw=70, mh=80):
                    v = [float(x) for x in b]
                    sx, sy = (1080.0, 1920.0) if max(v) <= 1.5 else (1.08, 1.92)
                    x1, y1 = max(0, min(1060, int(round(v[0] * sx)))), max(0, min(1880, int(round(v[1] * sy))))
                    return (x1, y1, max(x1 + mw, min(1080, int(round(v[2] * sx)))), max(y1 + mh, min(1920, int(round(v[3] * sy)))))

                def pt_px(p, bx):
                    if isinstance(p, list) and len(p) == 2:
                        v = [float(x) for x in p]
                        sx, sy = (1080.0, 1920.0) if max(v) <= 1.5 else (1.08, 1.92)
                        return (max(bx[0], min(bx[2], int(round(v[0] * sx)))), max(bx[1], min(bx[3], int(round(v[1] * sy)))))
                    return ((bx[0] + bx[2]) // 2, int(bx[1] + (bx[3] - bx[1]) * 0.72))

                l_h, r_h = box_px(lh), box_px(rh)
                l_b = box_px(d["left_body"], 120, 200) if isinstance(d.get("left_body"), list) and len(d["left_body"]) == 4 else infer_body_box(l_h)
                r_b = box_px(d["right_body"], 120, 200) if isinstance(d.get("right_body"), list) and len(d["right_body"]) == 4 else infer_body_box(r_h)
                l_m, r_m = pt_px(d.get("left_mouth"), l_h), pt_px(d.get("right_mouth"), r_h)
                lg, rg = str(d.get("left_gender", "male")).lower().strip(), str(d.get("right_gender", "female")).lower().strip()
                if (l_h[0] + l_h[2]) > (r_h[0] + r_h[2]):
                    l_h, r_h, l_b, r_b, l_m, r_m, lg, rg = r_h, l_h, r_b, l_b, r_m, l_m, rg, lg

                is_2d = bool(d.get("is_crisp_2d_manhwa", False))
                cnt, sbs, anat = int(d.get("character_count", 2)), bool(d.get("side_by_side", False)), bool(d.get("clean_anatomy", False))
                valid_pair = ({lg, rg} == {"male", "female"})
                dx = abs(((l_h[0] + l_h[2]) - (r_h[0] + r_h[2])) * 0.5)
                reasons = []
                if not is_2d: reasons.append("plastic/non-2D")
                if cnt != 2: reasons.append(f"count={cnt}")
                if not sbs or dx < 115: reasons.append(f"not side-by-side (dx={dx:.0f})")
                if not anat: reasons.append("bad anatomy")
                if not valid_pair: reasons.append(f"pair={lg}/{rg}")
                score = (40 if is_2d else 0) + (25 if cnt == 2 else 0) + (15 if valid_pair else 0) + (10 if (sbs and dx >= 115) else 0) + (10 if anat else 0)
                return {
                    "passed": not reasons, "qc_score": score, "is_2d": is_2d, "reasons": reasons,
                    "left_gender": lg, "right_gender": rg,
                    "left_head": l_h, "left_body": l_b, "left_mouth": l_m,
                    "right_head": r_h, "right_body": r_b, "right_mouth": r_m,
                    "source": f"vision:{vm}",
                }
            except Exception as e:
                print(f"   ⚠️ Vision {vm} skipped ({e})")
                time.sleep(2)
    except Exception as e:
        print(f"   ⚠️ Vision setup skipped ({e})")
    return None


def cv_landmarks_fallback(img_path):
    bd, gd = (175, 420, 415, 760), (655, 470, 895, 810)
    res = {"boy_box": bd, "boy_body": infer_body_box(bd), "boy_mouth": (320, 675), "girl_box": gd, "girl_body": infer_body_box(gd), "girl_mouth": (740, 725), "source": "cv-default"}
    try:
        with Image.open(img_path) as im:
            rgb = np.array(im.convert("RGB").resize((1080, 1920)), dtype=np.float32)
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        skin = (r > 155) & (g > 110) & (b > 85) & ((r - g) > 8) & ((r - b) > 16) & ((r - b) < 125) & (g > b)

        def scan(x0, x1, is_left):
            sub = skin[100:1200, x0:x1]
            rows = np.where(np.sum(sub, axis=1) >= 22)[0]
            if len(rows) < 25:
                return None
            r0 = int(rows[0])
            ys, xs = np.where(sub[r0:min(1099, r0 + 290), :])
            if len(ys) < 300:
                return None
            fw = max(130, min(310, int(np.percentile(xs, 90) - np.percentile(xs, 10))))
            fy1, fy2 = int(100 + r0 + np.percentile(ys, 8)), int(100 + r0 + np.percentile(ys, 88))
            fh = max(140, min(320, fy2 - fy1))
            cx = int(x0 + np.median(xs))
            hb = (max(20, cx - int(fw * 0.65)), max(20, fy1 - int(fh * 0.48)), min(1060, cx + int(fw * 0.65)), min(1400, fy2 + int(fh * 0.12)))
            mx = max(hb[0] + 10, min(hb[2] - 10, cx + (int(fw * 0.14) if is_left else -int(fw * 0.14))))
            my = max(hb[1] + 20, min(hb[3] - 10, fy1 + int(fh * 0.72)))
            return hb, infer_body_box(hb), (mx, my)

        lr, rr = scan(30, 535, True), scan(545, 1050, False)
        if lr: res["boy_box"], res["boy_body"], res["boy_mouth"], res["source"] = *lr, "cv-skin"
        if rr: res["girl_box"], res["girl_body"], res["girl_mouth"], res["source"] = *rr, "cv-skin"
    except Exception:
        pass
    return res


def align_boy_left_girl_right(img_path, qc):
    if not qc:
        return cv_landmarks_fallback(img_path)
    fb = lambda b: (1080 - b[2], b[1], 1080 - b[0], b[3])
    fp = lambda p: (1080 - p[0], p[1])
    if qc["left_gender"] == "female" and qc["right_gender"] == "male":
        with Image.open(img_path) as im:
            im.transpose(Image.FLIP_LEFT_RIGHT).save(img_path, "JPEG", quality=96)
        print("   🔄 Mirrored swapped frame (Boy -> LEFT, Girl -> RIGHT)")
        return {"boy_box": fb(qc["right_head"]), "boy_body": fb(qc["right_body"]), "boy_mouth": fp(qc["right_mouth"]), "girl_box": fb(qc["left_head"]), "girl_body": fb(qc["left_body"]), "girl_mouth": fp(qc["left_mouth"]), "source": qc["source"]}
    return {"boy_box": qc["left_head"], "boy_body": qc["left_body"], "boy_mouth": qc["left_mouth"], "girl_box": qc["right_head"], "girl_body": qc["right_body"], "girl_mouth": qc["right_mouth"], "source": qc["source"]}


def render_verified_scene(session, scene, story_seed, idx, total, out_path):
    if all(PROVIDER_DISABLED.values()):
        raise RuntimeError("❌ All image providers unavailable. Add free CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN to GitHub Secrets.")

    print(f"[MANHWA-GEN] Scene {idx + 1}/{total} | Boy: {scene['boy_outfit']} | Girl: {scene['girl_outfit']}")
    tmp = f"workspace/tmp_cand_{idx}.jpg"
    best = None

    for take_idx, seed in enumerate([story_seed + idx, story_seed + idx * 73 + 19, story_seed + idx * 131 + 41]):
        if all(PROVIDER_DISABLED.values()):
            break
        raw, label, trim = None, None, False
        if not PROVIDER_DISABLED["cloudflare"]:
            raw, label = call_cloudflare(session, scene, seed)
        if not raw and not PROVIDER_DISABLED["pollinations"]:
            raw, label = call_pollinations(session, scene, seed)
            trim = bool(raw)
        if not raw and not PROVIDER_DISABLED["aihorde"]:
            raw, label = call_aihorde(session, scene, seed, offset=take_idx)
        if not raw:
            time.sleep(2.5)
            continue

        ok, sharp, ink, im = evaluate_artwork(raw)
        if not ok or im is None:
            continue
        finalize_vertical_art(im, tmp, trim_wm=trim)
        qc = inspect_with_vision(tmp)
        min_sharp = 25.0 if str(label).startswith("horde:") else 35.0

        if qc:
            print(f"   ↳ '{label}' | Sharp={sharp:.0f} Ink={ink:.2f}% | QC={qc['qc_score']}/100 ({qc['left_gender']}/{qc['right_gender']})")
            if qc["passed"] and sharp >= min_sharp:
                os.replace(tmp, out_path)
                print(f"✅ Scene {idx + 1}/{total} PASSED QC ({label})")
                return True, align_boy_left_girl_right(out_path, qc)
            print(f"   ❌ Rejected: {', '.join(qc['reasons'])}")
            if qc["is_2d"] and qc["qc_score"] >= 65:
                rank = qc["qc_score"] + min(15.0, ink * 3.0)
                if best is None or rank > best[0]:
                    best = (rank, im.copy(), qc, label, trim)
        else:
            print(f"   ↳ '{label}' (Vision offline) | Sharp={sharp:.0f} Ink={ink:.2f}%")
            if sharp >= 40.0 and ink >= 1.0:
                os.replace(tmp, out_path)
                print(f"✅ Scene {idx + 1}/{total} accepted via Ink Gate ({label})")
                return True, align_boy_left_girl_right(out_path, None)

    if best is not None:
        _, im, qc, label, trim = best
        finalize_vertical_art(im, out_path, trim_wm=trim)
        print(f"✅ Scene {idx + 1}/{total} saved best 2D take ({label}, QC={qc['qc_score']}/100)")
        return True, align_boy_left_girl_right(out_path, qc)
    print(f"⚠️ Scene {idx + 1}/{total} skipped (no verified 2D take).")
    return False, None


# ==============================================================================
# 4. 360° INTEGRAL-IMAGE BUBBLE SOLVER (ZERO AGE BADGES)
# ==============================================================================

def _integral(grid):
    return np.cumsum(np.cumsum(np.pad(grid, ((1, 0), (1, 0)), mode="constant"), axis=0), axis=1)


def build_energy_grid(img_path, lm, gs=4):
    GW, GH = 1080 // gs, 1920 // gs
    with Image.open(img_path) as im:
        gray = np.array(im.convert("L").resize((GW, GH), Image.BILINEAR), dtype=np.float64)
    gx = -gray[:-2, :-2] + gray[:-2, 2:] - 2 * gray[1:-1, :-2] + 2 * gray[1:-1, 2:] - gray[2:, :-2] + gray[2:, 2:]
    gy = -gray[:-2, :-2] - 2 * gray[:-2, 1:-1] - gray[:-2, 2:] + gray[2:, :-2] + 2 * gray[2:, 1:-1] + gray[2:, 2:]
    grad = np.clip(np.pad(np.hypot(gx, gy), ((1, 1), (1, 1)), mode="edge") / 160.0, 0.0, 1.5) * 42.0

    k, r = 9, 4
    gp = np.pad(gray, ((r, r), (r, r)), mode="edge")
    s1, s2 = _integral(gp), _integral(gp * gp)
    mv = (s1[k:, k:] - s1[:-k, k:] - s1[k:, :-k] + s1[:-k, :-k]) / float(k * k)
    sv = (s2[k:, k:] - s2[:-k, k:] - s2[k:, :-k] + s2[:-k, :-k]) / float(k * k)
    energy = grad + np.clip(np.sqrt(np.maximum(0.0, sv - mv * mv)) / 55.0, 0.0, 1.5) * 32.0 + np.where(gray > 246.0, 26.0, 0.0)

    def block(x1, y1, x2, y2, w=1e6):
        gx1, gy1 = max(0, min(GW, int(math.floor(x1 / gs)))), max(0, min(GH, int(math.floor(y1 / gs))))
        gx2, gy2 = max(0, min(GW, int(math.ceil(x2 / gs)))), max(0, min(GH, int(math.ceil(y2 / gs))))
        if gx2 > gx1 and gy2 > gy1:
            energy[gy1:gy2, gx1:gx2] += w

    block(0, 0, 1080, 36); block(0, 0, 22, 1920); block(1058, 0, 1080, 1920)
    block(0, 1470, 1080, 1920); block(900, 860, 1080, 1920)
    for hk in ("boy_box", "girl_box"):
        x1, y1, x2, y2 = lm[hk]
        block(x1 - 22, y1 - 22, x2 + 22, y2 + 16, 1e6)
    for bk in ("boy_body", "girl_body"):
        x1, y1, x2, y2 = lm[bk]
        block(x1 - 10, y1, x2 + 10, y2, 8e5)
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


def solve_bubble_spot(energy, rx, ry, sp_box, ot_box, side, order=0, gs=4):
    GH, GW = energy.shape
    bw = max(6, min(GW - 4, int(round((2 * rx + 16) / gs))))
    bh = max(6, min(GH - 4, int(round((2 * ry + 16) / gs))))
    S = _integral(energy)
    occ = (S[bh:, bw:] - S[:-bh, bw:] - S[bh:, :-bw] + S[:-bh, :-bw]) / float(bw * bh)
    ny, nx = occ.shape
    cx = (np.arange(nx, dtype=np.float64)[None, :] + bw * 0.5) * gs
    cy = (np.arange(ny, dtype=np.float64)[:, None] + bh * 0.5) * gs

    hx1, hy1, hx2, hy2 = sp_box
    ox1, oy1, ox2, oy2 = ot_box
    hcx, hcy = (hx1 + hx2) * 0.5, (hy1 + hy2) * 0.5
    ocx, ocy = (ox1 + ox2) * 0.5, (oy1 + oy2) * 0.5
    mid_x = (hcx + ocx) * 0.5

    px, py = np.clip(cx, float(hx1), float(hx2)), np.clip(cy, float(hy1), float(hy2))
    dist = np.hypot(px - cx, py - cy)
    sd = np.maximum(dist, 1e-6)
    ux, uy = (px - cx) / sd, (py - cy) / sd
    gap = dist - (1.0 / np.maximum(1e-6, np.hypot(ux / float(rx), uy / float(ry))))

    ideal = 56.0
    gap_c = np.where(gap < 24.0, 6500.0 + (24.0 - gap) * 120.0, np.where(gap <= 112.0, 0.008 * (gap - ideal) ** 2, 0.008 * (112.0 - ideal) ** 2 + 0.048 * (gap - 112.0) ** 2))
    gap_c += np.where(gap > 210.0, 4500.0, 0.0)
    zone_c = np.where(cy < hy1, 0.0, np.where(cy <= hy2 + 40.0, 14.0, 20.0))
    if order >= 2:
        zone_c = np.where(cy > hy2, zone_c - 18.0, zone_c)
    side_c = np.where(cx > mid_x + 45.0, 1800.0 + (cx - mid_x) * 2.5, 0.0) if side == "left" else np.where(cx < mid_x - 45.0, 1800.0 + (mid_x - cx) * 2.5, 0.0)
    attr_c = np.where(np.hypot(cx - ocx, cy - ocy) < np.hypot(cx - hcx, cy - hcy) * 0.95, 950.0, 0.0)

    iy, ix = divmod(int(np.argmin(occ + gap_c + zone_c + side_c + attr_c)), nx)
    return (max(rx + 24, min(1056 - rx, int(round((ix + bw * 0.5) * gs)))), max(ry + 40, min(1450 - ry, int(round((iy + bh * 0.5) * gs)))))


def compute_tail_target(cx, cy, rx, ry, sp_box, mouth):
    hx1, hy1, hx2, hy2 = sp_box
    hw, hh = max(60.0, float(hx2 - hx1)), max(70.0, float(hy2 - hy1))
    hcx, hcy = (hx1 + hx2) * 0.5, (hy1 + hy2) * 0.5
    if cy > hy2 - 15:
        ax, ay, zone = mouth[0] * 0.60 + hcx * 0.40, hy2 - hh * 0.08, "below->chin"
    elif cy < hy1 + 15:
        ax, ay, zone = hcx * 0.55 + max(hx1 + hw * 0.2, min(hx2 - hw * 0.2, float(cx))) * 0.45, hy1 + hh * 0.28, "above->head"
    else:
        ax, ay, zone = mouth[0] * 0.55 + hcx * 0.45, mouth[1] * 0.65 + hcy * 0.35, "side->cheek"

    vx, vy = ax - cx, ay - cy
    d = math.hypot(vx, vy)
    if d < 1.0:
        return cx, cy + ry + 55, zone
    ux, uy = vx / d, vy / d
    db = 1.0 / max(1e-6, math.hypot(ux / max(1.0, float(rx)), uy / max(1.0, float(ry))))
    hrx, hry = hw * 0.5 + 15.0, hh * 0.5 + 15.0
    ox, oy, dux, duy = (cx - hcx) / hrx, (cy - hcy) / hry, ux / hrx, uy / hry
    A, B, C = dux * dux + duy * duy, 2.0 * (ox * dux + oy * duy), ox * ox + oy * oy - 1.0
    disc = B * B - 4.0 * A * C
    if disc >= 0.0 and A > 1e-8:
        th = (-B - math.sqrt(disc)) / (2.0 * A)
        tip = min(th, db + 190.0) if th > db + 22.0 else db + 38.0
    else:
        tip = min(d * 0.78, db + 140.0)
    tip = max(db + 34.0, min(db + 190.0, tip))
    return int(round(max(24, min(1056, cx + ux * tip)))), int(round(max(42, min(1870, cy + uy * tip)))), zone


def mark_occupied(energy, cx, cy, rx, ry, tx, ty, gs=4):
    GH, GW = energy.shape
    def blk(x1, y1, x2, y2):
        gx1, gy1 = max(0, min(GW, int(math.floor(x1 / gs)))), max(0, min(GH, int(math.floor(y1 / gs))))
        gx2, gy2 = max(0, min(GW, int(math.ceil(x2 / gs)))), max(0, min(GH, int(math.ceil(y2 / gs))))
        if gx2 > gx1 and gy2 > gy1:
            energy[gy1:gy2, gx1:gx2] += 1e6
    blk(cx - rx - 24, cy - ry - 24, cx + rx + 24, cy + ry + 24)
    for f in (0.25, 0.50, 0.75, 0.95):
        px, py = cx + (tx - cx) * f, cy + (ty - cy) * f
        blk(px - 26, py - 26, px + 26, py + 26)


def _se_pt(cx, cy, rx, ry, th, exp=2.35):
    c, s = math.cos(th), math.sin(th)
    return (cx + rx * (1 if c >= 0 else -1) * (abs(c) ** (2.0 / exp)), cy + ry * (1 if s >= 0 else -1) * (abs(s) ** (2.0 / exp)))


def _qbez(p0, p1, p2, n=28):
    return [((1 - i / n) ** 2 * p0[0] + 2 * (1 - i / n) * (i / n) * p1[0] + (i / n) ** 2 * p2[0],
             (1 - i / n) ** 2 * p0[1] + 2 * (1 - i / n) * (i / n) * p1[1] + (i / n) ** 2 * p2[1]) for i in range(n + 1)]


def render_bubble(wrapped, rx, ry, cx, cy, tx, ty, mode, out_path):
    S = 2
    W, H = 1080 * S, 1920 * S
    cxs, cys, rxs, rys, txs, tys = cx * S, cy * S, rx * S, ry * S, tx * S, ty * S
    md = str(mode or "speech").lower().strip()
    md = md if md in ("speech", "thought", "whisper", "shout") else "speech"

    th0 = math.atan2((tys - cys) / max(1.0, rys), (txs - cxs) / max(1.0, rxs))
    px, py = -(tys - cys), (txs - cxs)
    pl = max(1.0, math.hypot(px, py))
    px, py, sgn = px / pl, py / pl, (1.0 if txs >= cxs else -1.0)

    mask = Image.new("L", (W, H), 0)
    mdraw = ImageDraw.Draw(mask)
    if md == "thought":
        mdraw.ellipse([cxs - rxs + 14 * S, cys - rys + 12 * S, cxs + rxs - 14 * S, cys + rys - 12 * S], fill=255)
        for i in range(16):
            ang = 2.0 * math.pi * i / 16
            pr = (25 if i % 2 == 0 else 20) * S
            ox, oy = cxs + (rxs - 10 * S) * math.cos(ang), cys + (rys - 8 * S) * math.sin(ang)
            mdraw.ellipse([ox - pr, oy - pr, ox + pr, oy + pr], fill=255)
        sx, sy = _se_pt(cxs, cys, rxs + 18 * S, rys + 18 * S, th0, exp=2.0)
        pts = _qbez((sx, sy), ((sx + txs) * 0.5 + px * 12 * S * sgn, (sy + tys) * 0.5 + py * 12 * S * sgn), (txs, tys), 40)
        arc = [0.0]
        for i in range(1, len(pts)):
            arc.append(arc[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
        total_arc = max(1.0, arc[-1])
        dots = [(0.12, 11.5 * S), (0.55, 8.0 * S), (0.95, 5.0 * S)] if total_arc < 85 * S else [(0.06, 12.5 * S), (0.37, 9.5 * S), (0.69, 6.8 * S), (0.96, 4.6 * S)]
        for frac, rd in dots:
            j = 0
            while j < len(arc) - 2 and arc[j + 1] < frac * total_arc:
                j += 1
            dx, dy = pts[j]
            mdraw.ellipse([dx - rd, dy - rd, dx + rd, dy + rd], fill=255)
    elif md == "shout":
        mdraw.polygon([(cxs + rxs * (1.09 if i % 2 == 0 else 0.90) * math.cos(math.pi * i / 28), cys + rys * (1.09 if i % 2 == 0 else 0.90) * math.sin(math.pi * i / 28)) for i in range(56)], fill=255)
        mdraw.polygon([_se_pt(cxs, cys, rxs * 0.84, rys * 0.84, th0 - 0.16, 2.0), (txs, tys), _se_pt(cxs, cys, rxs * 0.84, rys * 0.84, th0 + 0.16, 2.0)], fill=255)
    else:
        mdraw.polygon([_se_pt(cxs, cys, rxs, rys, 2.0 * math.pi * i / 96) for i in range(96)], fill=255)
        ha = 0.11 if md == "whisper" else 0.16
        pl_pt = _se_pt(cxs, cys, rxs * 0.88, rys * 0.88, th0 - ha)
        pr_pt = _se_pt(cxs, cys, rxs * 0.88, rys * 0.88, th0 + ha)
        cl = ((pl_pt[0] + txs) * 0.5 + px * 12 * S * sgn, (pl_pt[1] + tys) * 0.5 + py * 12 * S * sgn)
        cr = ((pr_pt[0] + txs) * 0.5 + px * 7 * S * sgn, (pr_pt[1] + tys) * 0.5 + py * 7 * S * sgn)
        mdraw.polygon(_qbez(pl_pt, cl, (txs, tys)) + _qbez((txs, tys), cr, pr_pt), fill=255)

    outer = mask.filter(ImageFilter.MaxFilter(7))
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.paste(Image.new("RGBA", (W, H), (12, 15, 24, 52)), (0, 6 * S), mask=outer.filter(ImageFilter.GaussianBlur(7 * S)))
    canvas.paste(Image.new("RGBA", (W, H), (24, 24, 30, 255)), (0, 0), mask=outer)
    canvas.paste(Image.new("RGBA", (W, H), (254, 254, 255, 255)), (0, 0), mask=mask)
    cd = ImageDraw.Draw(canvas)
    if md == "whisper":
        for i in range(0, 36, 2):
            ang = 2.0 * math.pi * i / 36
            if abs(math.atan2(math.sin(ang - th0), math.cos(ang - th0))) < 0.30:
                continue
            gx, gy = _se_pt(cxs, cys, rxs, rys, ang)
            cd.ellipse([gx - 5 * S, gy - 5 * S, gx + 5 * S, gy + 5 * S], fill=(254, 254, 255, 255))
    cd.multiline_text((cxs, cys), wrapped, font=load_font(29 * S), fill=(44, 48, 58, 255) if md in ("thought", "whisper") else (18, 20, 26, 255), align="center", anchor="mm", spacing=7 * S)
    canvas.resize((1080, 1920), Image.LANCZOS).save(out_path, "PNG")


# ==============================================================================
# 5. STEREO-VERIFIED CONTINUOUS ETHEREAL AUDIO ENGINE
# ==============================================================================

def probe_audio(path):
    if not os.path.exists(path) or os.path.getsize(path) < 70000:
        return 0.0, 0
    try:
        out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels:format=duration", "-of", "json", path], timeout=10).decode("utf-8")
        info = json.loads(out)
        return float((info.get("format") or {}).get("duration", 0.0)), int(((info.get("streams") or [{}])[0]).get("channels", 0))
    except Exception:
        return 0.0, 0


def synth_stereo_waltz(out_mp3, dur=75):
    wav_p, sr = "workspace/fallback_waltz.wav", 44100
    bars = [(146.83, [293.66, 349.23, 440.0], [440.0, 587.33, 523.25]), (116.54, [233.08, 293.66, 349.23], [466.16, 440.0, 392.0]), (98.0, [196.0, 293.66, 349.23], [349.23, 440.0, 392.0]), (110.0, [220.0, 277.18, 329.63], [349.23, 329.63, 293.66])]
    beat_s, bar_s, n = 0.64, 1.92, int(sr * dur)
    t = np.arange(n, dtype=np.float32) / float(sr)
    left, right = np.zeros(n, dtype=np.float32), np.zeros(n, dtype=np.float32)
    b_idx = (t / bar_s).astype(np.int32) % 4
    in_b = np.mod(t, bar_s)
    bt_idx = np.minimum(2, (in_b / beat_s).astype(np.int32))
    nt = np.maximum(0.0, in_b - bt_idx * beat_s)
    for i, (bf, al, ml) in enumerate(bars):
        mb = (b_idx == i)
        if not np.any(mb): continue
        bass = 0.24 * (np.sin(2 * np.pi * bf * t[mb]) + 0.35 * np.sin(4 * np.pi * bf * t[mb])) * np.exp(-in_b[mb] * 1.1) * np.minimum(1.0, in_b[mb] * 30.0)
        left[mb] += bass; right[mb] += bass
        for bt in range(3):
            mbt = mb & (bt_idx == bt)
            if not np.any(mbt): continue
            tt, ntt = t[mbt], nt[mbt]
            arp = 0.25 * (np.sin(2 * np.pi * al[bt] * tt) + 0.22 * np.sin(4 * np.pi * al[bt] * tt)) * np.exp(-ntt * 2.6) * np.minimum(1.0, ntt * 45.0)
            mel = 0.35 * (np.sin(2 * np.pi * ml[bt] * tt) + 0.35 * np.sin(4 * np.pi * ml[bt] * tt)) * np.exp(-ntt * 1.3) * np.minimum(1.0, ntt * 18.0)
            left[mbt] += arp * 0.9 + mel * 1.05; right[mbt] += arp * 1.1 + mel * 0.95
    inter = np.empty(n * 2, dtype=np.int16)
    inter[0::2], inter[1::2] = np.clip(left * 0.65, -1, 1) * 32767, np.clip(right * 0.65, -1, 1) * 32767
    with wave.open(wav_p, "w") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(sr); wf.writeframes(inter.tobytes())
    subprocess.run(["ffmpeg", "-y", "-i", wav_p, "-af", "aecho=0.8:0.88:65|130:0.35|0.22,lowpass=f=3800,loudnorm=I=-14:TP=-1.5:LRA=11", "-b:a", "192k", out_mp3], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_mp3


def get_indila_audio(needed_sec):
    os.makedirs("assets", exist_ok=True); os.makedirs("workspace", exist_ok=True)
    dur, ch = probe_audio(AUDIO_CACHE_PATH)
    if dur >= needed_sec and ch >= 2:
        print(f"✅ Cached stereo audio ({dur:.1f}s): {AUDIO_CACHE_PATH}")
        return AUDIO_CACHE_PATH
    if os.path.exists(AUDIO_CACHE_PATH) and ch < 2:
        try: os.remove(AUDIO_CACHE_PATH)
        except Exception: pass

    raw_mp3, sl = "workspace/raw_indila.mp3", max(75, int(needed_sec) + 8)
    for q, off in [("scsearch5:Love Story Indila Ethereal Instrumental Slowed Reverb", 20), ("scsearch5:Indila Love Story Extended Instrumental Slowed", 20), ("scsearch5:Indila Love Story Piano Violin Instrumental", 10)]:
        try:
            if os.path.exists(raw_mp3): os.remove(raw_mp3)
            subprocess.run([sys.executable, "-m", "yt_dlp", q, "--extract-audio", "--audio-format", "mp3", "--audio-quality", "192K", "--match-filter", "duration > 90", "--max-downloads", "1", "--no-playlist", "--quiet", "--output", raw_mp3], timeout=65, check=False)
            if os.path.exists(raw_mp3) and os.path.getsize(raw_mp3) > 90000:
                subprocess.run(["ffmpeg", "-y", "-ss", str(off), "-t", str(sl), "-i", raw_mp3, "-ac", "2", "-af", "aecho=0.8:0.86:48:0.18,loudnorm=I=-14:TP=-1.5:LRA=11", "-b:a", "192k", AUDIO_CACHE_PATH], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if probe_audio(AUDIO_CACHE_PATH)[0] >= needed_sec and probe_audio(AUDIO_CACHE_PATH)[1] >= 2:
                    return AUDIO_CACHE_PATH
        except Exception:
            continue
    for vid, off in [("1NBnN0IAljQ", 20), ("e4KMz7PdAmE", 0)]:
        for api in (f"https://pipedapi.kavin.rocks/streams/{vid}", f"https://inv.nadeko.net/api/v1/videos/{vid}"):
            try:
                r = requests.get(api, timeout=15)
                if r.status_code != 200: continue
                j = r.json()
                for st in (j.get("audioStreams") or j.get("adaptiveFormats") or []):
                    su = st.get("url")
                    if su and "audio" in (st.get("mimeType") or st.get("type") or "audio"):
                        ar = requests.get(su, timeout=40)
                        if ar.status_code == 200 and len(ar.content) > 80000:
                            open(raw_mp3, "wb").write(ar.content)
                            subprocess.run(["ffmpeg", "-y", "-ss", str(off), "-t", str(sl), "-i", raw_mp3, "-ac", "2", "-af", "aecho=0.8:0.86:48:0.18,loudnorm=I=-14:TP=-1.5:LRA=11", "-b:a", "192k", AUDIO_CACHE_PATH], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            if probe_audio(AUDIO_CACHE_PATH)[0] >= needed_sec and probe_audio(AUDIO_CACHE_PATH)[1] >= 2:
                                return AUDIO_CACHE_PATH
            except Exception:
                continue
    return synth_stereo_waltz("workspace/fallback_ost.mp3", sl)


# ==============================================================================
# 6. MAIN HUSHPANEL PIPELINE ASSEMBLER
# ==============================================================================

def build_pipeline():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    print("=== STARTING HUSHPANEL MULTI-PROVIDER FREE 2D MANHWA PIPELINE ===")
    os.makedirs("workspace", exist_ok=True); os.makedirs("videos", exist_ok=True)

    has_cf = bool(os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip() and os.getenv("CLOUDFLARE_API_TOKEN", "").strip())
    has_polli = bool(os.getenv("POLLINATIONS_API_KEY", "").strip())
    if not has_cf: PROVIDER_DISABLED["cloudflare"] = True
    if not has_polli: PROVIDER_DISABLED["pollinations"] = True
    print(f"[PROVIDERS] Cloudflare={'READY' if has_cf else 'not set'} | Pollinations={'READY (auto-skip on 402)' if has_polli else 'not set'} | AI Horde=READY")

    history = load_history()
    story = generate_story(history)
    history.setdefault("used_titles", []).append(story.get("video_title", ""))
    history.setdefault("used_plots", []).append(story.get("plot_used", ""))
    if story.get("boy_name") and story.get("girl_name"):
        history.setdefault("used_couples", []).append(f"{story['boy_name']}&{story['girl_name']}")
    for sc in story.get("scenes", []):
        for b in sc.get("bubbles", []):
            if b.get("text"): history.setdefault("used_dialogues", []).append(b["text"])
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
        ok, lm = render_verified_scene(session, sc, story_seed, idx, len(scenes), art_path)
        if not ok or not lm: continue
        print(f"[ALIGNED:{lm['source']}] Scene {idx+1}: Boy={lm['boy_box']} | Girl={lm['girl_box']}")

        energy = build_energy_grid(art_path, lm, gs=4)
        bubbles = sc.get("bubbles", [])[:3]
        scene_dur = 6.0 if len(bubbles) >= 3 else 5.2
        layers = [ImageClip(art_path).set_duration(scene_dur).resize((1080, 1920))]
        starts = [0.0, 1.65, 3.30]

        for bi, b in enumerate(bubbles):
            txt, sp, md = b.get("text", ""), b.get("speaker", "boy"), b.get("mode", "speech")
            if not txt: continue
            sb, ob, sm, sd = (lm["boy_box"], lm["girl_box"], lm["boy_mouth"], "left") if sp == "boy" else (lm["girl_box"], lm["boy_box"], lm["girl_mouth"], "right")
            wrapped, rx, ry = measure_bubble_geometry(txt)
            cx, cy = solve_bubble_spot(energy, rx, ry, sb, ob, sd, order=bi)
            tx, ty, zone = compute_tail_target(cx, cy, rx, ry, sb, sm)
            mark_occupied(energy, cx, cy, rx, ry, tx, ty)
            b_png = f"workspace/bubble_{idx}_{bi}.png"
            render_bubble(wrapped, rx, ry, cx, cy, tx, ty, md, b_png)
            print(f"   💬 B{bi+1} [{sp}/{md}/{zone}]: ({cx},{cy}) -> ({tx},{ty})")
            st_t = starts[min(bi, 2)]
            bc = ImageClip(b_png).set_position((0, 0)).set_start(st_t).set_duration(scene_dur - st_t)
            layers.append(bc.crossfadein(0.16) if bi > 0 else bc)

        comp = CompositeVideoClip(layers, size=(1080, 1920)).set_duration(scene_dur)
        zoomed = comp.resize(lambda t: 1.0 + 0.011 * t) if idx % 2 == 0 else comp.resize(lambda t: 1.062 - 0.011 * t)
        clips.append(CompositeVideoClip([zoomed.set_position("center")], size=(1080, 1920)).set_duration(scene_dur))

    if len(clips) < 5:
        raise RuntimeError(f"❌ Aborted: only {len(clips)} verified 2D Manhwa scenes passed QC (minimum 5 required).")

    final_video = concatenate_videoclips(clips, method="compose")
    dur = final_video.duration
    audio = get_indila_audio(dur)
    if audio and os.path.exists(audio):
        ac = AudioFileClip(audio)
        final_video = final_video.set_audio(ac.subclip(0, min(dur, ac.duration)).audio_fadein(0.8).audio_fadeout(1.8).volumex(0.95))

    out_mp4 = "videos/final_manhwa_short.mp4"
    final_video.write_videofile(out_mp4, fps=24, codec="libx264", audio_codec="aac", preset="medium", ffmpeg_params=["-crf", "18", "-pix_fmt", "yuv420p"])
    print(f"🎉 HUSHPANEL SHORT COMPLETE ({dur:.1f}s): {out_mp4}")


if __name__ == "__main__":
    build_pipeline()
