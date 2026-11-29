import os
import re
import sys
import json
import base64
import random
import mimetypes
import requests

GDRIVE_CLIENT_ID = os.environ["GDRIVE_CLIENT_ID"].strip()
GDRIVE_CLIENT_SECRET = os.environ["GDRIVE_CLIENT_SECRET"].strip()
GDRIVE_REFRESH_TOKEN = os.environ["GDRIVE_REFRESH_TOKEN"].strip()
GDRIVE_FOLDER_ID = os.environ["GDRIVE_FOLDER_ID"].strip()
FB_PAGE_ID = os.environ["FB_PAGE_ID"].strip()
FB_PAGE_TOKEN = os.environ["FB_PAGE_TOKEN"].strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

HISTORY_FILE = "posted_images.txt"
CAPTION_HISTORY_FILE = "posted_captions.json"

FALLBACK_CAPTIONS = [
    "Nothing beats the raw rumble of real Detroit steel. Would you daily drive this beauty? 🔥\n\n#americanmuscle #classiccars #v8power #musclecar #carculture",
    "Pure nostalgia on four wheels! Drop the exact year and model if you know your classics. 👇\n\n#classiccar #americaniron #vintagecars #musclecars #oldschool",
    "Built when chrome was king and horsepower had no limits. Rate this build 1 to 10! 🏆\n\n#americanclassic #hotrod #v8 #classiccarsdaily #carlovers",
    "Imagine firing this beast up on a quiet Sunday morning. Who's riding shotgun? 😎\n\n#musclecar #americanmuscle #retrocar #classicrides #v8life",
    "Timeless body lines that modern cars just can't match. Keep it factory stock or restomod it? 🔧\n\n#restomod #classiccars #americaniron #v8engine #dreamcar",
    "Heavy metal done right! Tag a buddy who needs this parked in their garage. 🙌\n\n#garagegoals #musclecars #classicamerican #carspotting #oldschoolmuscle",
    "Four-barrel carbs, loud pipes, and zero apologies. What's the first road trip you'd take in this? 🛣️\n\n#roadtrip #classicmuscle #americansteel #v8nation #vintageauto",
    "They simply don't sculpt fenders and grilles like this anymore. Thoughts on this color combo? ✨\n\n#classicstyle #musclecarlife #americanheritage #carsofusa #retro",
    "Weekend cruiser or strip-ready street machine—how would you build this classic? 🏁\n\n#streetmachine #hotrods #musclecarzone #classicchevy #v8sound",
    "One look at that stance and you already know what's under the hood. Guess the engine size! 👀\n\n#bigblock #smallblock #americanmusclecar #classicrides #horsepower",
]


def enforce_lowercase_hashtags(text):
    return re.sub(r"#\w+", lambda m: m.group(0).lower(), text)


def load_caption_history():
    if os.path.exists(CAPTION_HISTORY_FILE):
        try:
            with open(CAPTION_HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
    return []


def save_caption_history(history):
    with open(CAPTION_HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def normalize_body(text):
    body = text.split("#")[0].strip().lower()
    body = re.sub(r"[^\w\s]", "", body)
    return re.sub(r"\s+", " ", body).strip()


def is_duplicate_caption(candidate, past_captions):
    cand_norm = normalize_body(candidate)
    if not cand_norm:
        return True

    cand_words = cand_norm.split()
    cand_start = " ".join(cand_words[:4])

    for old in past_captions:
        old_norm = normalize_body(old)
        if cand_norm == old_norm:
            return True
        old_words = old_norm.split()
        old_start = " ".join(old_words[:4])
        if len(cand_words) >= 4 and cand_start == old_start:
            return True
    return False


def get_active_gemini_models():
    free_tier_priority = [
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash",
    ]
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
        res = requests.get(url, timeout=30)
        if res.status_code == 200:
            models = res.json().get("models", [])
            available_names = {
                m.get("name", "").replace("models/", "")
                for m in models
                if "generateContent" in m.get("supportedGenerationMethods", [])
            }
            ordered = [m for m in free_tier_priority if m in available_names]
            blocked_keywords = ("omni", "audio", "tts", "image", "robotics", "computer-use", "customtools", "exp")
            for name in sorted(available_names, reverse=True):
                lower_name = name.lower()
                if "flash" in lower_name and name not in ordered:
                    if not any(bad in lower_name for bad in blocked_keywords):
                        ordered.append(name)
            if ordered:
                return ordered[:4]
    except Exception as e:
        print("Model list fetch warning:", e)
    return free_tier_priority[:4]


def generate_unique_car_caption(local_path, mime_type, past_captions):
    if not GEMINI_API_KEY:
        print("Warning: GEMINI_API_KEY missing hai, unique fallback use ho raha hai.")
        unused = [c for c in FALLBACK_CAPTIONS if not is_duplicate_caption(c, past_captions)]
        return random.choice(unused or FALLBACK_CAPTIONS)

    with open(local_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode("utf-8")

    recent_list = past_captions[-30:]
    avoid_block = ""
    if recent_list:
        formatted_old = "\n".join(f"- {c.splitlines()[0]}" for c in recent_list)
        avoid_block = (
            "\n\nSTRICT ANTI-REPEAT RULE: Below are captions already used on previous posts. "
            "Do NOT reuse any of these opening words, sentence structures, or phrases:\n"
            f"{formatted_old}\n"
        )

    angles = [
        "Start by naming the exact car model and paint color visible in the photo, then ask a short question.",
        "Focus on the wheel setup, stance, and aggressive front grille/headlights of this exact car.",
        "Ask a fun 'This or That' / 'Keep it stock or mod it' debate question tailored to this specific car.",
        "Highlight the golden-era craftsmanship and engine power of this model without using cliché openers.",
        "Write from the perspective of a weekend car show or late-night cruise featuring this specific ride.",
        "Challenge car fans in the comments to spot a specific detail or guess the exact model year of this car.",
    ]

    active_models = get_active_gemini_models()
    print("Using Gemini models:", active_models)

    for attempt in range(3):
        chosen_angle = angles[(len(past_captions) + attempt) % len(angles)]
        prompt = (
            "Inspect this specific car image closely—identify the exact make, model, era, color, and visual details. "
            "Write a completely fresh, natural 1-to-2 line Facebook post caption for a USA classic and muscle car page. "
            f"STYLE DIRECTION: {chosen_angle} "
            "End with 4 to 5 relevant hashtags matching this exact car. "
            "MANDATORY RULE: Every single hashtag MUST be in all lowercase (small) letters only—zero capital letters. "
            "Output ONLY the caption text with no quotes or extra notes."
            f"{avoid_block}"
        )

        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": mime_type, "data": image_b64}},
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 1.0 + (attempt * 0.1),
            },
        }

        for model_name in active_models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
            try:
                res = requests.post(url, json=payload, timeout=90)
                if res.status_code == 200:
                    data = res.json()
                    caption = data["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"\' ')
                    if caption:
                        caption = enforce_lowercase_hashtags(caption)
                        if not is_duplicate_caption(caption, past_captions):
                            return caption
                        print(f"Attempt {attempt + 1}: Similar opening detected, regenerating...")
                        break
                else:
                    print(f"Gemini ({model_name}) Warning:", res.status_code, res.text[:200])
            except Exception as e:
                print(f"Gemini ({model_name}) Error:", e)

    unused = [c for c in FALLBACK_CAPTIONS if not is_duplicate_caption(c, past_captions)]
    return random.choice(unused or FALLBACK_CAPTIONS)


def get_gdrive_access_token():
    res = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": GDRIVE_CLIENT_ID,
            "client_secret": GDRIVE_CLIENT_SECRET,
            "refresh_token": GDRIVE_REFRESH_TOKEN,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    res.raise_for_status()
    return res.json()["access_token"]


def get_images_in_folder(access_token):
    query = f"'{GDRIVE_FOLDER_ID}' in parents and mimeType contains 'image/' and trashed = false"
    res = requests.get(
        "https://www.googleapis.com/drive/v3/files",
        headers={"Authorization": f"Bearer {access_token}"},
        params={
            "q": query,
            "fields": "files(id, name, mimeType, createdTime)",
            "orderBy": "createdTime asc",
        },
        timeout=30,
    )
    res.raise_for_status()
    return res.json().get("files", [])


def download_image(access_token, file_id, local_path):
    url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media"
    with requests.get(
        url,
        headers={"Authorization": f"Bearer {access_token}"},
        stream=True,
        timeout=120,
    ) as r:
        r.raise_for_status()
        with open(local_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)


def upload_image_to_facebook(local_path, original_name, mime_type, caption):
    url = f"https://graph.facebook.com/v27.0/{FB_PAGE_ID}/photos"
    with open(local_path, "rb") as img_file:
        res = requests.post(
            url,
            data={
                "access_token": FB_PAGE_TOKEN,
                "message": caption,
                "published": "true",
            },
            files={"source": (original_name, img_file, mime_type)},
            timeout=120,
        )
    data = res.json()
    if "id" not in data:
        print("Facebook Photo Upload Error:", data)
        sys.exit(1)
    return data["id"]


def main():
    posted_ids = set()
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            posted_ids = {line.strip() for line in f if line.strip()}

    past_captions = load_caption_history()

    access_token = get_gdrive_access_token()
    images = get_images_in_folder(access_token)

    next_image = None
    for img in images:
        if img["id"] not in posted_ids:
            next_image = img
            break

    if not next_image:
        print("Koi nayi image nahi mili. Folder ki sab images post ho chuki hain.")
        return

    mime_type = next_image.get("mimeType") or mimetypes.guess_type(next_image["name"])[0] or "image/jpeg"
    print(f"Downloading: {next_image['name']}")
    local_file = "temp_image" + (os.path.splitext(next_image["name"])[1] or ".jpg")
    download_image(access_token, next_image["id"], local_file)

    caption = generate_unique_car_caption(local_file, mime_type, past_captions)
    print("Generated Unique AI Caption:\n", caption)

    print(f"Uploading to Facebook Page: {next_image['name']}")
    fb_post_id = upload_image_to_facebook(local_file, next_image["name"], mime_type, caption)
    print(f"Success! Facebook Post ID: {fb_post_id}")

    if os.path.exists(local_file):
        os.remove(local_file)

    with open(HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(next_image["id"] + "\n")

    past_captions.append(caption)
    save_caption_history(past_captions)


if __name__ == "__main__":
    main()
