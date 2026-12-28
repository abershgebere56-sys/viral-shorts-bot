import os
import re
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
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN")

if not GEMINI_API_KEY:
    raise ValueError("Missing GEMINI_API_KEY in GitHub Secrets!")
if not PIXABAY_API_KEY:
    raise ValueError("Missing PIXABAY_API_KEY in GitHub Secrets!")

genai.configure(api_key=GEMINI_API_KEY)

# ==========================================
# 2. CLEAN & WRAP TEXT (FIXES THE □ BOX BUG)
# ==========================================
def clean_text(text):
    text = re.sub(r"[^\x20-\x7E]", "", text)
    return text.strip()


def wrap_text_to_file(text, filename="quote.txt", max_chars=24):
    cleaned = clean_text(text)
    words = cleaned.split()
    lines, current = [], []
    for w in words:
        if sum(len(x) for x in current) + len(current) + len(w) <= max_chars:
            current.append(w)
        else:
            lines.append(" ".join(current))
            current = [w]
    if current:
        lines.append(" ".join(current))
    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return filename

# ==========================================
# 3. FETCH BACKGROUND VIDEO (PATH B -> PATH A)
# ==========================================
def get_background_video(query, save_path="bg_video.mp4"):
    # Path B: If you later add a 'clips/' folder with .mp4 files, pick one randomly
    if os.path.isdir("clips"):
        local_clips = [
            os.path.join("clips", f)
            for f in os.listdir("clips")
            if f.lower().endswith((".mp4", ".mov", ".mkv"))
        ]
        if local_clips:
            chosen_local = random.choice(local_clips)
            print(f"Using custom local clip (Path B): {chosen_local}")
            return chosen_local

    # Path A: Otherwise fetch from Pixabay Video API
    url = "https://pixabay.com/api/videos/"
    params = {
        "key": PIXABAY_API_KEY,
        "q": query,
        "video_type": "film",
        "per_page": 15,
        "safesearch": "true",
    }
    res = requests.get(url, params=params, timeout=15).json()
    hits = res.get("hits", [])

    if not hits:
        print(f"No clips for '{query}', falling back to 'dark rain night'")
        params["q"] = "dark rain night"
        res = requests.get(url, params=params, timeout=15).json()
        hits = res.get("hits", [])

    if not hits:
        raise RuntimeError("Could not find any video clips on Pixabay.")

    chosen = random.choice(hits)
    videos = chosen.get("videos", {})
    best = videos.get("large") or videos.get("medium") or videos.get("small")
    video_url = best.get("url")
    print(f"Selected Pixabay video clip for '{query}': {video_url}")

    video_data = requests.get(video_url, timeout=30).content
    with open(save_path, "wb") as f:
        f.write(video_data)
    return save_path

# ==========================================
# 4. PICK BACKGROUND MUSIC (OPTIONAL)
# ==========================================
def get_music_file():
    if os.path.isdir("music"):
        tracks = [
            os.path.join("music", f)
            for f in os.listdir("music")
            if f.lower().endswith((".mp3", ".wav", ".m4a"))
        ]
        if tracks:
            chosen = random.choice(tracks)
            print(f"Using background music track: {chosen}")
            return chosen

    if os.path.exists("music.mp3"):
        print("Using background music file: music.mp3")
        return "music.mp3"

    print("No music file found yet; rendering silent video.")
    return None

# ==========================================
# 5. GEMINI QUOTE GENERATOR (STRICTLY ALTERNATES)
# ==========================================
def generate_quote_data():
    # Alternate strictly based on GitHub Actions run number
    run_number = int(os.getenv("GITHUB_RUN_NUMBER", "0"))
    style = "comment_bait" if run_number % 2 == 0 else "single_deep_quote"
    print(f"Run #{run_number} -> Selected style: {style}")

    if style == "comment_bait":
        prompt = """
Create a viral, comment-bait YouTube Short quote prompt that makes people reply in the comments (like: "Hit me with the deepest quote you know.").
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short engaging title under 55 chars #shorts",
  "description": "Drop yours in the comments. #shorts #quotes #deep #mindset",
  "quote_text": "One short question line (max 10 words, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword (e.g. ocean waves night, rain window, dark forest fog, lonely street night)"
}
"""
    else:
        prompt = """
Create a viral, raw, stoic, deeply emotional single quote for a dark black-and-white YouTube Short.
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short dark title under 55 chars #shorts",
  "description": "Read that again. #shorts #quotes #stoicism #motivation",
  "quote_text": "One powerful deep quote (max 16 words, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword (e.g. ocean waves night, rain window, lone man silhouette, dark clouds)"
}
"""

    model = genai.GenerativeModel("gemini-3.5-flash-lite")
    response = model.generate_content(prompt)
    raw = response.text.strip().replace("```json", "").replace("```", "").strip()
    return json.loads(raw, strict=False)

# ==========================================
# 6. FFMPEG B&W CINEMATIC 9:16 RENDERER
# ==========================================
def build_bw_short(bg_video_path, quote_text, music_path=None, output_path="short_output.mp4", duration=30):
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if not os.path.exists(font_path):
        font_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

    quote_file = wrap_text_to_file(quote_text, "quote.txt", max_chars=24)

    vf = (
        f"scale=1080:1920:force_original_aspect_ratio=increase,"
        f"crop=1080:1920,"
        f"hue=s=0,"
        f"eq=contrast=1.25:brightness=-0.12,"
        f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.25:t=fill,"
        f"drawtext=fontfile={font_path}:textfile={quote_file}:fontcolor=white:fontsize=58:"
        f"x=(w-text_w)/2:y=(h-text_h)/2:shadowcolor=black@0.9:shadowx=3:shadowy=3:line_spacing=20"
    )

    cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", bg_video_path]

    if music_path:
        fade_start = max(0, duration - 3)
        cmd += [
            "-stream_loop", "-1", "-i", music_path,
            "-t", str(duration),
            "-vf", vf,
            "-af", f"afade=t=out:st={fade_start}:d=3",
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-c:a", "aac",
            "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-r", "30",
            "-shortest",
            output_path,
        ]
    else:
        cmd += [
            "-t", str(duration),
            "-vf", vf,
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-r", "30",
            "-an",
            output_path,
        ]

    subprocess.run(cmd, check=True)
    return output_path

# ==========================================
# 7. YOUTUBE SHORTS UPLOADER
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
            "title": clean_text(title)[:100],
            "description": description,
            "tags": ["shorts", "quotes", "deep", "motivation", "stoicism"],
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
# 8. MAIN RUNNER
# ==========================================
def main():
    data = generate_quote_data()
    print(f"Title: {data['title']}")
    print(f"Quote: {data['quote_text']}")
    print(f"Video Query: {data['video_query']}")

    bg_video = get_background_video(data["video_query"], "bg_video.mp4")
    music_file = get_music_file()
    duration = random.randint(25, 60)
    print(f"Rendering video duration: {duration}s")

    final_video = build_bw_short(bg_video, data["quote_text"], music_path=music_file, output_path="short_output.mp4", duration=duration)
    upload_to_youtube(final_video, data["title"], data["description"])


if __name__ == "__main__":
    main()
