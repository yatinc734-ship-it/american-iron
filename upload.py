import os
import sys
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

FALLBACK_CAPTIONS = [
    "Pure American steel from the golden era of horsepower. 🔥\n\n#AmericanIron #AmericanMuscle #ClassicCars #V8",
    "Nothing beats the sound and soul of classic American iron. 🇺🇸\n\n#AmericanIron #MuscleCars #VintageCars #OldSchool",
    "Built when cars had real character and raw V8 power.\n\n#AmericanIron #DetroitMuscle #ClassicCar #Horsepower",
    "Timeless lines, chrome bumpers, and pure Detroit muscle.\n\n#AmericanIron #AmericanMuscle #ClassicCars #MuscleCar",
]


def generate_ai_caption(local_path, mime_type):
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY missing, fallback caption use ho raha hai.")
        return random.choice(FALLBACK_CAPTIONS)

    try:
        with open(local_path, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("utf-8")

        prompt = (
            "You run a popular USA Facebook page called 'American Iron' dedicated to classic American muscle cars, "
            "vintage trucks, hot rods, and American automotive heritage. Look closely at this image (identify the car "
            "make, model, era, color, engine, or scene details if visible) and write a punchy, engaging 1-to-2 line "
            "Facebook post caption tailored for a USA car-enthusiast audience. End with 4 to 5 relevant hashtags "
            "including #AmericanIron. Output ONLY the final caption text with no quotation marks or extra commentary."
        )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": image_b64,
                            }
                        },
                    ]
                }
            ]
        }

        res = requests.post(url, json=payload, timeout=60)
        if res.status_code == 200:
            data = res.json()
            caption = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            caption = caption.strip('"\' ')
            if caption:
                return caption
        else:
            print("Gemini API Warning:", res.status_code, res.text[:200])
    except Exception as e:
        print("Gemini Caption Error:", e)

    return random.choice(FALLBACK_CAPTIONS)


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
            "fields": "files(id, name, createdTime)",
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
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)


def upload_image_to_facebook(local_path, original_name):
    mime_type = mimetypes.guess_type(original_name)[0] or "image/jpeg"
    caption = generate_ai_caption(local_path, mime_type)
    print("Generated AI Caption:\n", caption)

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
    if res.status_code != 200 or "id" not in data:
        print("Facebook Image Upload Error:", data)
        sys.exit(1)
    return data["id"]


def main():
    posted_ids = set()
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            posted_ids = {line.strip() for line in f if line.strip()}

    access_token = get_gdrive_access_token()
    images = get_images_in_folder(access_token)

    next_image = None
    for img in images:
        if img["id"] not in posted_ids:
            next_image = img
            break

    if not next_image:
        print("Koi nayi image nahi mili. american-iron folder ki sab images post ho chuki hain.")
        return

    print(f"Downloading: {next_image['name']}")
    local_file = "temp_image" + os.path.splitext(next_image["name"])[1]
    download_image(access_token, next_image["id"], local_file)

    print(f"Uploading to Facebook Page: {next_image['name']}")
    fb_photo_id = upload_image_to_facebook(local_file, next_image["name"])
    print(f"Success! Facebook Photo ID: {fb_photo_id}")

    if os.path.exists(local_file):
        os.remove(local_file)

    with open(HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(next_image["id"] + "\n")


if __name__ == "__main__":
    main()
