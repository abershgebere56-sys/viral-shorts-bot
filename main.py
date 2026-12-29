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
UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY")   # Optional
SERPER_API_KEY = os.getenv("SERPER_API_KEY")               # Optional (Google Images)
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN")

if not GEMINI_API_KEY:
    raise ValueError("Missing GEMINI_API_KEY in GitHub Secrets!")
if not PIXABAY_API_KEY:
    raise ValueError("Missing PIXABAY_API_KEY in GitHub Secrets!")

genai.configure(api_key=GEMINI_API_KEY)

HEADERS = {"User-Agent": "ViralShortsBot/1.0 (automated pipeline)"}

# ==========================================
# 2. CLEAN & WRAP TEXT (100% FIXES □ BOX BUG)
# ==========================================
def clean_text(text):
    text = re.sub(r"[^\x20-\x7E]", " ", str(text))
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


def get_font_path():
    for path in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]:
        if os.path.exists(path):
            return path
    return "DejaVuSans-Bold"

# ==========================================
# 3. BACKGROUND MUSIC (OPTIONAL, SAFE FADE)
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
# 4. MEDIA SOURCING: VIDEOS & ULTRA HD PHOTOS
# ==========================================
def get_background_video(query, save_path="bg_video.mp4"):
    # Check local custom clips first
    if os.path.isdir("clips"):
        local_clips = [
            os.path.join("clips", f)
            for f in os.listdir("clips")
            if f.lower().endswith((".mp4", ".mov", ".mkv"))
        ]
        if local_clips:
            chosen_local = random.choice(local_clips)
            print(f"Using custom local clip: {chosen_local}")
            return chosen_local

    # Pixabay HD/4K Video API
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
    # Always prioritize highest resolution available
    best = videos.get("large") or videos.get("medium") or videos.get("small")
    video_url = best.get("url")
    print(f"Selected Pixabay HD video for '{query}': {video_url}")

    video_data = requests.get(video_url, timeout=30).content
    with open(save_path, "wb") as f:
        f.write(video_data)
    return save_path


def download_image(url, save_path):
    try:
        r = requests.get(url, headers=HEADERS, timeout=20, stream=True)
        if r.status_code == 200 and "image" in r.headers.get("Content-Type", ""):
            data = r.content
            if len(data) > 25000:  # Skip tiny broken thumbnails
                with open(save_path, "wb") as f:
                    f.write(data)
                return True
    except Exception as e:
        print(f"Image download failed ({url}): {e}")
    return False


def fetch_serper_image(query, save_path):
    if not SERPER_API_KEY:
        return False
    try:
        res = requests.post(
            "https://google.serper.dev/images",
            headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
            json={"q": f"{query} high resolution", "num": 8},
            timeout=15,
        ).json()
        for img in res.get("images", []):
            w = img.get("imageWidth", 0)
            h = img.get("imageHeight", 0)
            if w >= 800 or h >= 800:
                if download_image(img.get("imageUrl", ""), save_path):
                    print(f"  [Serper/Google HD] Found: {query}")
                    return True
    except Exception as e:
        print(f"Serper error for '{query}': {e}")
    return False


def fetch_wikimedia_image(query, save_path):
    try:
        params = {
            "action": "query",
            "generator": "search",
            "gsrnamespace": 6,  # File namespace
            "gsrlimit": 10,
            "gsrsearch": query,
            "prop": "imageinfo",
            "iiprop": "url|size|mime",
            "iiurlwidth": 1600,
            "format": "json",
        }
        res = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params=params,
            headers=HEADERS,
            timeout=15,
        ).json()
        pages = res.get("query", {}).get("pages", {})
        for page in pages.values():
            info = page.get("imageinfo", [{}])[0]
            mime = info.get("mime", "")
            width = info.get("width", 0)
            if mime in ("image/jpeg", "image/png") and width >= 1000:
                img_url = info.get("thumburl") or info.get("url")
                if img_url and download_image(img_url, save_path):
                    print(f"  [Wikimedia HD] Found: {query}")
                    return True
    except Exception as e:
        print(f"Wikimedia error for '{query}': {e}")
    return False


def fetch_unsplash_image(query, save_path):
    if not UNSPLASH_ACCESS_KEY:
        return False
    try:
        res = requests.get(
            "https://api.unsplash.com/search/photos",
            params={
                "query": query,
                "per_page": 5,
                "orientation": "portrait",
                "client_id": UNSPLASH_ACCESS_KEY,
            },
            timeout=15,
        ).json()
        for item in res.get("results", []):
            img_url = item.get("urls", {}).get("full") or item.get("urls", {}).get("regular")
            if img_url and download_image(img_url, save_path):
                print(f"  [Unsplash HD] Found: {query}")
                return True
    except Exception as e:
        print(f"Unsplash error for '{query}': {e}")
    return False


def fetch_pixabay_image(query, save_path):
    try:
        res = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": PIXABAY_API_KEY,
                "q": query,
                "image_type": "photo",
                "per_page": 10,
                "safesearch": "true",
                "min_width": 1000,
            },
            timeout=15,
        ).json()
        hits = res.get("hits", [])
        if hits:
            img_url = random.choice(hits).get("largeImageURL")
            if img_url and download_image(img_url, save_path):
                print(f"  [Pixabay HD] Found: {query}")
                return True
    except Exception as e:
        print(f"Pixabay image error for '{query}': {e}")
    return False


def fetch_best_hd_image(query, save_path, prefer_real=True):
    """Combines Serper (Google) + Wikimedia + Unsplash + Pixabay for Ultra HD photos."""
    if prefer_real:
        order = [fetch_serper_image, fetch_wikimedia_image, fetch_unsplash_image, fetch_pixabay_image]
    else:
        order = [fetch_unsplash_image, fetch_pixabay_image, fetch_serper_image, fetch_wikimedia_image]

    for fetcher in order:
        if fetcher(query, save_path):
            return True
    return False

# ==========================================
# 5. GEMINI CONTENT GENERATOR (5 STYLES)
# ==========================================
def generate_content_data():
    styles = ["life_truth", "comment_bait", "raw_pain", "stoic_silence", "timeline_countdown", "football_quote", "warrior_motivation"]

    run_number = int(os.getenv("GITHUB_RUN_NUMBER", str(random.randint(0, 999))))
    style = styles[run_number % len(styles)]
    print(f"Run #{run_number} -> Selected style: {style}")

    prompts = {
        "comment_bait": """
Create a viral, emotional comment-bait question for a dark black-and-white YouTube Short that makes viewers reply in the comments.
NEVER use the word "heaviest" or "carrying".
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short engaging title under 55 chars #shorts",
  "description": "Drop yours in the comments. #shorts #quotes #deep #mindset",
  "quote_text": "One short emotional question (max 12 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword"
}
""",
        "life_truth": """
Create a viral, heartbreakingly honest life truth quote for a dark black-and-white YouTube Short.
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short emotional title under 55 chars #shorts",
  "description": "Read that again. #shorts #quotes #life #reality",
  "quote_text": "One powerful life truth (max 18 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword"
}
""",
        "raw_pain": """
Create a viral, raw, vulnerable emotional quote about silent pain, self-doubt, or being tired of pretending to be okay.
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short dark emotional title under 55 chars #shorts",
  "description": "If you feel this, keep going. #shorts #quotes #pain #deep",
  "quote_text": "One raw emotional quote (max 18 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword"
}
""",
        "stoic_silence": """
Create a viral, poetic, stoic quote about silence, solitude, self-respect, or outgrowing people.
Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short stoic title under 55 chars #shorts",
  "description": "Silence speaks loudest. #shorts #quotes #stoicism #motivation",
  "quote_text": "One deep poetic quote (max 18 words, plain ASCII only, no emojis)",
  "video_query": "2-3 word moody dark aesthetic video keyword"
}
""",
        "timeline_countdown": """
Create a viral 5-slide YouTube Shorts timeline/countdown edit.
Pick ONE random format:
1. Era / Year Evolution (e.g., 1995 -> 2005 -> 2015 -> 2026)
2. Rise & Fall / Comeback (e.g., YEAR 1 -> YEAR 3 -> YEAR 5)
3. Days Ago Countdown (iconic sports/history milestones going backwards)
4. Decade / Generation Shift (THE 90s -> 2000s -> 2010s -> NOW)

Set "prefer_real": true if the topic is about real people, athletes, or history (uses Google/Wikimedia).
Set "prefer_real": false if the topic is about aesthetics, cities, nature, or mindsets (uses Unsplash/Pixabay).

Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Catchy nostalgia/evolution title under 55 chars #shorts",
  "description": "Which era was the best? #shorts #evolution #history #nostalgia",
  "prefer_real": true,
  "slides": [
    {"headline": "SHORT BIG LABEL (e.g. 2026 or 155 DAYS AGO)", "subtext": "Short caption max 5 words", "image_query": "Specific high-res photo search query"},
    {"headline": "...", "subtext": "...", "image_query": "..."},
    {"headline": "...", "subtext": "...", "image_query": "..."},
    {"headline": "...", "subtext": "...", "image_query": "..."},
    {"headline": "...", "subtext": "...", "image_query": "..."}
  ]
}
""",
             "football_quote": """
Create a viral, fresh quote or comment-bait question made for a dark black-and-white emotional football edit (Ronaldo, Neymar, Messi vibe).
Alternate between:
- Hungry ambition & discipline (chasing greatness at a young age, silent sacrifice, proving everyone wrong)
- Relatable football-life comment-bait questions that make viewers reply in the comments.
NEVER repeat clichés. Plain ASCII only, no emojis, max 16 words.

Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short emotional football/ambition title under 55 chars #shorts",
  "description": "Drop your answer below. #shorts #football #mindset #quotes",
  "quote_text": "One unique emotional quote or comment-bait question (max 16 words, plain ASCII only)",
  "video_query": "stadium night rain dark"
}
""",
        "warrior_motivation": """
Create a viral, high-testosterone, fearless motivation quote for a dark black-and-white YouTube Short.
Vibe: intense discipline, protecting your family/mother/peace at all costs, unstoppable mindset, refusing to be broken, warrior energy.
NEVER sound soft, NEVER repeat clichés. Plain ASCII only, no emojis, max 16 words.

Return ONLY valid JSON (no markdown, no backticks):
{
  "title": "Short intense motivation title under 55 chars #shorts",
  "description": "Stay dangerous. Stay disciplined. #shorts #motivation #mindset #discipline",
  "quote_text": "One ruthless, high-testosterone motivation quote (max 16 words, plain ASCII only)",
  "video_query": "dark gym night rain"
}
""",
   
    }

    model = genai.GenerativeModel(
        "gemini-3.5-flash-lite",
        generation_config={"temperature": 1.1},
    )
    response = model.generate_content(prompts[style])
    raw = response.text.strip().replace("```json", "").replace("```", "").strip()
    data = json.loads(raw, strict=False)
    data["style"] = style
    return data

# ==========================================
# 6A. FFMPEG B&W QUOTE SHORT RENDERER
# ==========================================
def build_bw_short(bg_video_path, quote_text, music_path=None, output_path="short_output.mp4", duration=30):
    font_path = get_font_path()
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
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p", "-r", "30", "-shortest",
            output_path,
        ]
    else:
        cmd += [
            "-t", str(duration), "-vf", vf,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", "-an",
            output_path,
        ]

    subprocess.run(cmd, check=True)
    return output_path

# ==========================================
# 6B. FFMPEG TIMELINE / COUNTDOWN RENDERER
# ==========================================
def build_timeline_short(slides, prefer_real=True, music_path=None, output_path="short_output.mp4"):
    font_path = get_font_path()
    slide_clips = []
    slide_dur = 4.0

    for i, slide in enumerate(slides):
        img_path = f"slide_{i}.jpg"
        clip_path = f"slide_{i}.mp4"
        query = clean_text(slide.get("image_query", ""))
        if not fetch_best_hd_image(query, img_path, prefer_real=prefer_real):
            print(f"Skipping slide {i} (no HD image found for '{query}')")
            continue

        headline = escape_drawtext(clean_text(slide.get("headline", "")))
        subtext = escape_drawtext(clean_text(slide.get("subtext", "")))

        vf = (
            f"scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,"
            f"eq=contrast=1.12:saturation=1.08,"
            f"drawbox=x=0:y=h-460:w=iw:h=460:color=black@0.48:t=fill,"
            f"drawtext=fontfile={font_path}:text='{headline}':fontcolor=yellow:fontsize=78:"
            f"x=(w-text_w)/2:y=h-330:shadowcolor=black@0.95:shadowx=4:shadowy=4,"
            f"drawtext=fontfile={font_path}:text='{subtext}':fontcolor=white:fontsize=46:"
            f"x=(w-text_w)/2:y=h-220:shadowcolor=black@0.95:shadowx=3:shadowy=3"
        )

        subprocess.run([
            "ffmpeg", "-y", "-loop", "1", "-i", img_path,
            "-t", str(slide_dur),
            "-vf", vf,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
            clip_path,
        ], check=True)
        slide_clips.append(clip_path)

    if len(slide_clips) < 2:
        raise RuntimeError("Not enough HD slides found to build timeline Short.")

    with open("concat.txt", "w") as f:
        for c in slide_clips:
            f.write(f"file '{c}'\n")

    total_dur = len(slide_clips) * slide_dur
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt"]

    if music_path:
        fade_start = max(0, total_dur - 3)
        cmd += [
            "-stream_loop", "-1", "-i", music_path,
            "-t", str(total_dur),
            "-af", f"afade=t=out:st={fade_start}:d=3",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p", "-r", "30", "-shortest",
            output_path,
        ]
    else:
        cmd += ["-c", "copy", output_path]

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
            "tags": ["shorts", "quotes", "evolution", "deep", "viral"],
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
    data = generate_content_data()
    music_file = get_music_file()

    if data["style"] == "timeline_countdown":
        print(f"Timeline Title: {data['title']}")
        final_video = build_timeline_short(
            data["slides"],
            prefer_real=data.get("prefer_real", True),
            music_path=music_file,
            output_path="short_output.mp4",
        )
    else:
        print(f"Quote Title: {data['title']}")
        print(f"Quote: {data['quote_text']}")
        bg_video = get_background_video(data["video_query"], "bg_video.mp4")
        duration = random.randint(25, 58)
        print(f"Rendering video duration: {duration}s")
        final_video = build_bw_short(
            bg_video,
            data["quote_text"],
            music_path=music_file,
            output_path="short_output.mp4",
            duration=duration,
        )

    upload_to_youtube(final_video, data["title"], data["description"])


if __name__ == "__main__":
    main()
