import os
import json
import random
import subprocess
import requests
import google.generativeai as genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# ==========================================
# 1. ENVIRONMENT SECRETS
# ==========================================
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY")
UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY")
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN")

if not GEMINI_API_KEY:
    raise ValueError("Missing GEMINI_API_KEY in GitHub Secrets!")

genai.configure(api_key=GEMINI_API_KEY)

# ==========================================
# 2. SMART HD QUALITY-SCORING IMAGE FETCHER
# ==========================================
def score_image(width, height, source, target_ratio=9 / 16):
    """Scores images based on HD resolution, vertical 9:16 fit, and cinematic source quality."""
    if not width or not height or width < 720 or height < 720:
        return -1  # Reject blurry/low-res images immediately

    score = 0
    # 1. Resolution score (prioritize Full HD / Ultra HD)
    megapixels = (width * height) / 1_000_000
    score += min(megapixels * 10, 50)

    # 2. Vertical 9:16 aspect ratio fit for YouTube Shorts
    img_ratio = width / height
    ratio_diff = abs(img_ratio - target_ratio)
    if ratio_diff < 0.15:
        score += 40  # Near-perfect vertical fit
    elif img_ratio < 1.0:
        score += 20  # Portrait orientation

    # 3. Aesthetic source quality preference
    if source == "unsplash":
        score += 10
    elif source == "pixabay":
        score += 5
    elif source == "openverse":
        score += 3

    return score


def fetch_best_hd_image(query, save_path):
    """Searches Unsplash, Pixabay, and Openverse, then downloads the #1 highest-scoring HD image."""
    candidates = []

    # --- Unsplash (Ultra HD / Cinematic) ---
    if UNSPLASH_ACCESS_KEY:
        try:
            res = requests.get(
                "https://api.unsplash.com/search/photos",
                params={
                    "query": query,
                    "per_page": 10,
                    "orientation": "portrait",
                    "client_id": UNSPLASH_ACCESS_KEY,
                },
                timeout=10,
            ).json()
            for item in res.get("results", []):
                w, h = item.get("width", 0), item.get("height", 0)
                img_url = item.get("urls", {}).get("full") or item.get("urls", {}).get("regular")
                if img_url:
                    candidates.append({
                        "url": img_url,
                        "source": "unsplash",
                        "score": score_image(w, h, "unsplash"),
                    })
        except Exception as e:
            print(f"[Unsplash error]: {e}")

    # --- Pixabay (High-Res Variety) ---
    if PIXABAY_API_KEY:
        try:
            res = requests.get(
                "https://pixabay.com/api/",
                params={
                    "key": PIXABAY_API_KEY,
                    "q": query,
                    "image_type": "photo",
                    "orientation": "vertical",
                    "min_width": 1080,
                    "per_page": 10,
                    "safesearch": "true",
                },
                timeout=10,
            ).json()
            for item in res.get("hits", []):
                w, h = item.get("imageWidth", 0), item.get("imageHeight", 0)
                img_url = item.get("largeImageURL") or item.get("webformatURL")
                if img_url:
                    candidates.append({
                        "url": img_url,
                        "source": "pixabay",
                        "score": score_image(w, h, "pixabay"),
                    })
        except Exception as e:
            print(f"[Pixabay error]: {e}")

    # --- Openverse (Free, No API Key Required) ---
    try:
        res = requests.get(
            "https://api.openverse.org/v1/images/",
            params={
                "q": query,
                "page_size": 10,
                "aspect_ratio": "tall",
            },
            headers={"User-Agent": "ViralShortsBot/1.0"},
            timeout=10,
        ).json()
        for item in res.get("results", []):
            w, h = item.get("width", 0), item.get("height", 0)
            img_url = item.get("url")
            if img_url and img_url.lower().endswith((".jpg", ".jpeg", ".png")):
                candidates.append({
                    "url": img_url,
                    "source": "openverse",
                    "score": score_image(w, h, "openverse"),
                })
    except Exception as e:
        print(f"[Openverse error]: {e}")

    valid = [c for c in candidates if c["score"] > 0]
    if not valid:
        raise RuntimeError(f"No HD vertical images found for query: {query}")

    best = max(valid, key=lambda x: x["score"])
    print(f"Winner for '{query}': [{best['source'].upper()}] (Score: {best['score']:.1f})")

    img_data = requests.get(best["url"], timeout=20).content
    with open(save_path, "wb") as f:
        f.write(img_data)
    return save_path


# ==========================================
# 3. GEMINI VIRAL SCRIPT GENERATOR
# ==========================================
def generate_short_script():
    formats = [
        "emotional countdown (3 life-changing truths)",
        "fall-and-rise transformation arc",
        "cinematic deep quotes about discipline and silence",
        "evolution of mindset (before vs after)",
    ]
    chosen_format = random.choice(formats)
    print(f"Chosen format: {chosen_format}")

    prompt = f"""
Create a viral, emotional YouTube Short script in the format: "{chosen_format}".
Return ONLY valid JSON (no markdown code blocks, no extra text) with this exact structure:
{{
  "title": "Catchy short title under 60 chars #shorts",
  "description": "Short engaging description with hashtags #shorts #motivation #mindset",
  "slides": [
    {{"text": "Short punchy line 1 (max 8 words)", "image_query": "cinematic dark moody keyword"}},
    {{"text": "Short punchy line 2 (max 8 words)", "image_query": "specific dramatic visual keyword"}},
    {{"text": "Short punchy line 3 (max 8 words)", "image_query": "inspiring victory visual keyword"}},
    {{"text": "Short punchy line 4 (max 8 words)", "image_query": "epic sunrise silhouette keyword"}}
  ]
}}
Make image_query simple, visual, and great for finding vertical HD photos.
"""
    model = genai.GenerativeModel("gemini-3.5-flash")
    response = model.generate_content(prompt)
    raw = response.text.strip().replace("```json", "").replace("```", "").strip()
    return json.loads(raw)


# ==========================================
# 4. FFMPEG 9:16 SHORTS RENDERER
# ==========================================
def wrap_text(text, max_chars=20):
    words = text.split()
    lines, current = [], []
    for w in words:
        if sum(len(x) for x in current) + len(current) + len(w) <= max_chars:
            current.append(w)
        else:
            lines.append(" ".join(current))
            current = [w]
    if current:
        lines.append(" ".join(current))
    return "\n".join(lines).replace(":", r"\:").replace("'", "")


def build_video(slides, output_path="short_output.mp4"):
    clip_paths = []
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if not os.path.exists(font_path):
        font_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

    for i, slide in enumerate(slides):
        img_path = f"slide_{i}.jpg"
        clip_path = f"clip_{i}.mp4"
        fetch_best_hd_image(slide["image_query"], img_path)

        text_clean = wrap_text(slide["text"])
        duration = 3.5  # seconds per slide (~14s total Short)
        frames = int(duration * 30)

        vf = (
            f"scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,"
            f"zoompan=z='min(zoom+0.0012,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
            f"eq=contrast=1.1:brightness=-0.06:saturation=1.15,"
            f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.35:t=fill,"
            f"drawtext=fontfile={font_path}:text='{text_clean}':fontcolor=white:fontsize=64:"
            f"x=(w-text_w)/2:y=(h-text_h)/2:shadowcolor=black@0.8:shadowx=3:shadowy=3:line_spacing=18"
        )

        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", img_path,
            "-vf", vf,
            "-t", str(duration),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-r", "30",
            clip_path,
        ]
        subprocess.run(cmd, check=True)
        clip_paths.append(clip_path)

    # Concatenate all clips
    with open("clips.txt", "w") as f:
        for cp in clip_paths:
            f.write(f"file '{cp}'\n")

    concat_cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", "clips.txt",
        "-c", "copy",
        output_path,
    ]
    subprocess.run(concat_cmd, check=True)
    return output_path


# ==========================================
# 5. YOUTUBE SHORTS UPLOADER
# ==========================================
def upload_to_youtube(video_path, title, description):
    creds = Credentials(
        None,
        refresh_token=YOUTUBE_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YOUTUBE_CLIENT_ID,
        client_secret=YOUTUBE_CLIENT_SECRET,
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "tags": ["shorts", "viral", "motivation", "mindset"],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print(f"Uploaded successfully! Video ID: {response.get('id')}")


# ==========================================
# 6. MAIN RUNNER
# ==========================================
def main():
    script = generate_short_script()
    print(f"Title: {script['title']}")
    video_file = build_video(script["slides"], "short_output.mp4")
    upload_to_youtube(video_file, script["title"], script["description"])


if __name__ == "__main__":
    main()
