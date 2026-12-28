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
# 2. CLEAN & WRAP TEXT (100% FIXES □ BOX BUG)
# ==========================================
def clean_text(text):
    # Remove any non-ASCII chars, emojis, tabs, or hidden control chars
    text = re.sub(r"[^\x20-\x7E]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def escape_drawtext(text):
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "")
        .replace('"', "")
        .replace("%", "\\%")
    )


def wrap_lines(text, max_chars=26):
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
    return lines

# ==========================================
# 3. FETCH BACKGROUND VIDEO (PATH B -> PATH A)
# ==========================================
def get_background_video(query, save_path="bg_video.mp4"):
    # Path B: If you add a 'clips/' folder with .mp4 files, pick one randomly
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
        "per_page": 20,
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
# 5. GEMINI QUOTE GENERATOR (4 EMOTIONAL STYLES)
# ==========================================
def generate_quote_data():
    styles = ["life_truth", "comment_bait", "raw_pain", "stoic_silence"]
    run_number = int(os.getenv("GITHUB_RUN_NUMBER", str(random.randint(0, 999))))
    style = styles[run_number % len(styles)]
    print(f"Run #{run_number} -> Selected style: {style}")

    prompts = {
        "comment_bait": """
Create a viral, emotional comment-bait question for a dark black-and-white YouTube Short that makes viewers reply in the comments.
Examples of the vibe (DO NOT copy these, invent a fresh one):
- "Hit me with the deepest quote you know."
- "What truth about life took you years to accept?"
- "What is a lesson pain taught you that no one else could?"
NEVER use the word "heaviest" or "carrying".
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short engaging title under 55 chars #shorts",
  "description": "Drop yours in the comments. #shorts #quotes #deep #mindset",
  "quote_text": "One short emotional question (max 12 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword (e.g. ocean waves night, rain window, dark forest fog, lone silhouette)"
}
""",
        "life_truth": """
Create a viral, heartbreakingly honest life truth quote for a dark black-and-white YouTube Short.
Examples of the vibe (DO NOT copy these, invent a fresh one):
- "One thing I learned in life. You can be important to someone, but not all the time."
- "People do not abandon you all at once. They just slowly stop showing up."
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short emotional title under 55 chars #shorts",
  "description": "Read that again. #shorts #quotes #life #reality",
  "quote_text": "One powerful life truth (max 18 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword (e.g. lonely street night, rain glass, city lights night, dark clouds)"
}
""",
        "raw_pain": """
Create a viral, raw, vulnerable emotional quote about silent pain, self-doubt, or being tired of pretending to be okay.
Examples of the vibe (DO NOT copy these, invent a fresh one):
- "Maybe I do deserve all of this pain, maybe deep down I am the problem."
- "The hardest part is smiling all day and falling apart the second the door closes."
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short dark emotional title under 55 chars #shorts",
  "description": "If you feel this, keep going. #shorts #quotes #pain #deep",
  "quote_text": "One raw emotional quote (max 18 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword (e.g. man walking rain, foggy forest night, dark ocean storm)"
}
""",
        "stoic_silence": """
Create a viral, poetic, stoic quote about silence, solitude, self-respect, or outgrowing people.
Examples of the vibe (DO NOT copy these, invent a fresh one):
- "Silence also has a voice. But it needs a soul to understand it."
- "Once you learn to enjoy your own company, nobody can threaten you with leaving."
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short stoic title under 55 chars #shorts",
  "description": "Silence speaks loudest. #shorts #quotes #stoicism #motivation",
  "quote_text": "One deep poetic quote (max 18 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword (e.g. misty mountain dark, dark forest road, night sky clouds)"
}
""",
    }

    model = genai.GenerativeModel(
        "gemini-3.5-flash-lite",
        generation_config={"temperature": 1.1},
    )
    response = model.generate_content(prompts[style])
    raw = response.text.strip().replace("```json", "").replace("```", "").strip()
    return json.loads(raw, strict=False)

# ==========================================
# 6. FFMPEG B&W CINEMATIC 9:16 RENDERER
# ==========================================
def build_bw_short(bg_video_path, quote_text, music_path=None, output_path="short_output.mp4", duration=30):
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if not os.path.exists(font_path):
        font_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

    lines = wrap_lines(quote_text, max_chars=26)
    line_height = 76
    total_height = len(lines) * line_height
    start_y = f"(h-{total_height})/2"

    draw_filters = []
    for idx, line in enumerate(lines):
        safe_line = escape_drawtext(line)
        y_pos = f"{start_y}+{idx * line_height}"
        draw_filters.append(
            f"drawtext=fontfile={font_path}:text='{safe_line}':fontcolor=white:fontsize=56:"
            f"x=(w-text_w)/2:y={y_pos}:shadowcolor=black@0.9:shadowx=3:shadowy=3"
        )

    vf = (
        f"scale=1080:1920:force_original_aspect_ratio=increase,"
        f"crop=1080:1920,"
        f"hue=s=0,"
        f"eq=contrast=1.25:brightness=-0.12,"
        f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.28:t=fill,"
        + ",".join(draw_filters)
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
