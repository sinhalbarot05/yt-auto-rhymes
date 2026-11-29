import os
import glob
import json
import time
import base64
import pickle
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

CHANNEL_HANDLE = "@hushpanel"
PINNED_HOOK_COMMENT = "Which panel hit harder — what he said or what she thought? 👇🥀"

# Playlist buckets matching your 3 YouTube Studio playlists
PLAYLIST_RULES = {
    "cold_masks": {
        "match_keys": ["cold masks", "rivals"],
        "display_name": "Cold Masks & Rivals ❄️❤️",
        "keywords": [
            "cold", "rival", "president", "ceo", "contract", "divorce", "jealous",
            "rank", "exam", "mask", "arrogant", "bicker", "rule", "paper", "shred",
            "office", "fake", "boss", "strict", "study", "library"
        ]
    },
    "second_chances": {
        "match_keys": ["second chances", "vows"],
        "display_name": "Second Chances & Vows 💍✨",
        "keywords": [
            "brother", "fianc", "marry", "marriage", "wedding", "proposal", "ring",
            "vow", "time-leap", "time leap", "years earlier", "second chance",
            "forever", "bride", "groom", "husband", "wife", "reunite", "ribbon",
            "saved", "rescued", "bodyguard", "heiress", "regret", "past"
        ]
    },
    "unspoken_confessions": {
        "match_keys": ["unspoken confessions", "unspoken"],
        "display_name": "Unspoken Confessions 🥀💭",
        "keywords": [
            "rain", "umbrella", "whisper", "silent", "secret", "sketch", "art",
            "subway", "train", "commuter", "bakery", "coffee", "blossom", "cherry",
            "confess", "tears", "crying", "quiet", "thought", "unspoken", "balcony",
            "rooftop", "crush", "neighbour", "neighbor", "midnight", "firework"
        ]
    }
}


def get_youtube_client():
    token_b64 = os.getenv("YOUTUBE_TOKEN_JSON_B64")
    if not token_b64:
        raise ValueError("❌ Missing YOUTUBE_TOKEN_JSON_B64 secret.")

    try:
        raw = base64.b64decode(token_b64)
    except Exception:
        raw = token_b64.encode("utf-8")

    if raw.startswith(b"\x80"):
        creds = pickle.loads(raw)
    else:
        data = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else token_b64)
        creds = Credentials(
            token=data.get("token"),
            refresh_token=data.get("refresh_token"),
            token_uri=data.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=data.get("client_id"),
            client_secret=data.get("client_secret"),
            scopes=data.get("scopes", ["https://www.googleapis.com/auth/youtube.upload"])
        )

    if creds.expired and creds.refresh_token:
        creds.refresh(Request())

    return build("youtube", "v3", credentials=creds)


def classify_playlist_bucket(meta):
    """Scores the story's trope, plot, title, and dialogue to pick the best playlist."""
    parts = [
        str(meta.get("trope", "")),
        str(meta.get("plot_used", "")),
        str(meta.get("video_title", ""))
    ]
    for sc in meta.get("scenes", []):
        parts.append(str(sc.get("male_line", "")))
        parts.append(str(sc.get("female_line", "")))
        parts.append(str(sc.get("scene_tags", "")))

    # Weight title/trope/plot higher than individual dialogue words
    primary_text = " ".join(parts[:3]).lower()
    full_text = " ".join(parts).lower()

    scores = {}
    for bucket, cfg in PLAYLIST_RULES.items():
        score = 0
        for kw in cfg["keywords"]:
            if kw in primary_text:
                score += 3
            elif kw in full_text:
                score += 1
        scores[bucket] = score

    best_bucket = max(scores, key=lambda k: scores[k])
    if scores[best_bucket] == 0:
        best_bucket = "unspoken_confessions"

    print(f"[PLAYLIST] Classification scores={scores} -> Selected: {PLAYLIST_RULES[best_bucket]['display_name']}")
    return best_bucket


def add_video_to_playlist(youtube, video_id, bucket_key):
    """Finds the matching playlist on the channel and inserts the newly uploaded video."""
    target_cfg = PLAYLIST_RULES[bucket_key]
    try:
        playlists = []
        page_token = None
        while True:
            resp = youtube.playlists().list(
                part="snippet",
                mine=True,
                maxResults=50,
                pageToken=page_token
            ).execute()
            playlists.extend(resp.get("items", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break

        matched_id = None
        matched_title = None
        for pl in playlists:
            pl_title = pl.get("snippet", {}).get("title", "")
            norm_title = pl_title.lower()
            if any(k in norm_title for k in target_cfg["match_keys"]):
                matched_id = pl.get("id")
                matched_title = pl_title
                break

        if not matched_id:
            print(f"⚠️ Playlist '{target_cfg['display_name']}' not found on channel. Skipping playlist add.")
            return

        youtube.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": matched_id,
                    "resourceId": {
                        "kind": "youtube#video",
                        "videoId": video_id
                    }
                }
            }
        ).execute()
        print(f"✅ Added video {video_id} to playlist: '{matched_title}' ({matched_id})")

    except HttpError as e:
        if e.resp.status in (401, 403):
            print("⚠️ Skipping auto-playlist: OAuth token needs 'https://www.googleapis.com/auth/youtube.force-ssl' scope.")
        else:
            print(f"⚠️ Playlist API error (upload still succeeded): {e}")
    except Exception as e:
        print(f"⚠️ Playlist step skipped ({e})")


def post_hook_comment(youtube, video_id):
    """Posts the signature HushPanel engagement hook comment immediately after upload."""
    try:
        youtube.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {
                            "textOriginal": PINNED_HOOK_COMMENT
                        }
                    }
                }
            }
        ).execute()
        print(f"💬 Posted hook comment on {video_id}: {PINNED_HOOK_COMMENT}")
    except HttpError as e:
        if e.resp.status in (401, 403):
            print("⚠️ Skipping auto-comment: OAuth token needs 'https://www.googleapis.com/auth/youtube.force-ssl' scope.")
        else:
            print(f"⚠️ Comment API error (upload still succeeded): {e}")
    except Exception as e:
        print(f"⚠️ Comment step skipped ({e})")


def upload_short():
    print("=== UPLOADING HUSHPANEL MANHWA SHORT TO YOUTUBE ===")
    youtube = get_youtube_client()

    mp4s = glob.glob("videos/*.mp4")
    if not mp4s:
        raise FileNotFoundError("❌ No MP4 file found in videos/.")
    video_path = max(mp4s, key=os.path.getctime)

    meta = {}
    if os.path.exists("workspace/video_metadata.json"):
        with open("workspace/video_metadata.json", "r", encoding="utf-8") as f:
            meta = json.load(f)

    title = meta.get("video_title", "Left In The Rain… Until His Brother Stepped In ☔💔 #Shorts #manhwa")
    if "#Shorts" not in title and "#shorts" not in title:
        title = f"{title} #Shorts"
    title = title[:100]

    trope = meta.get("trope", "Original Manhwa Romance")
    scenes = meta.get("scenes", [])
    quote_block = ""
    if scenes:
        m_q = scenes[0].get("male_line", "")
        f_q = scenes[0].get("female_line", "")
        if m_q and f_q:
            quote_block = f"💬 \"{m_q}\"\n💭 \"{f_q}\"\n\n"

    description = (
        f"📖 {trope} 🥀💭\n\n"
        f"{quote_block}"
        f"🎵 Music: Love Story (Ethereal Instrumental Slowed & Reverb) - Indila\n"
        f"📖 More unspoken stories daily on {CHANNEL_HANDLE} — subscribe for the next panel.\n\n"
        f"#HushPanel #Shorts #manhwa #webtoon #manga #lovestory #romance #viralshort #fyp"
    )

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": [
                "HushPanel", "Shorts", "manhwa", "webtoon", "manga",
                "manhwa shorts", "love story", "manhwa romance", "indila love story"
            ],
            "categoryId": "1",
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
            "embeddable": True
        }
    }

    media = MediaFileUpload(video_path, chunksize=1024 * 1024 * 4, resumable=True, mimetype="video/mp4")
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    retries = 0
    while response is None:
        try:
            status, response = req.next_chunk(num_retries=3)
            if status:
                print(f"   ↳ Uploaded {int(status.progress() * 100)}%")
        except Exception as e:
            retries += 1
            if retries > 4:
                raise
            print(f"   ⚠️ Chunk retry {retries}/4 ({e})...")
            time.sleep(3 * retries)

    vid_id = response.get("id")
    print(f"🎉 UPLOADED: https://youtube.com/shorts/{vid_id}")

    if vid_id:
        bucket = classify_playlist_bucket(meta)
        add_video_to_playlist(youtube, vid_id, bucket)
        # Brief pause so YouTube indexes the new video before attaching the comment thread
        time.sleep(3)
        post_hook_comment(youtube, vid_id)


if __name__ == "__main__":
    upload_short()
