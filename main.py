import os
import re
import json
import random
import datetime
import asyncio
import subprocess
import requests
import edge_tts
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
SERPER_API_KEY = os.getenv("SERPER_API_KEY")               # Optional
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET")
YOUTUBE_REFRESH_TOKEN = os.getenv("YOUTUBE_REFRESH_TOKEN")

if not GEMINI_API_KEY:
    raise ValueError("Missing GEMINI_API_KEY in GitHub Secrets!")
if not PIXABAY_API_KEY:
    raise ValueError("Missing PIXABAY_API_KEY in GitHub Secrets!")

genai.configure(api_key=GEMINI_API_KEY)
HEADERS = {"User-Agent": "ViralShortsBot/2.0 (automated pipeline)"}
USED_FILE = "used_quotes.txt"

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
# 3. DUPLICATE BLOCKER (MEMORY TRACKER)
# ==========================================
def load_used_hooks():
    if not os.path.exists(USED_FILE):
        return []
    with open(USED_FILE, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip() and line.strip().lower() != "start"]


def save_used_hook(hook_text):
    cleaned = clean_text(hook_text)
    if not cleaned:
        return
    with open(USED_FILE, "a", encoding="utf-8") as f:
        f.write(cleaned + "\n")
    print(f"Saved hook to {USED_FILE}: {cleaned}")

# ==========================================
# 4. VOICEOVER (DEEP MALE AI VOICE)
# ==========================================
async def _generate_tts(text, output_path):
    # Deep, calm cinematic male voice
    voice = "en-US-ChristopherNeural"
    communicate = edge_tts.Communicate(text, voice, rate="-8%", pitch="-4Hz")
    await communicate.save(output_path)


def create_voiceover(text, output_path="voiceover.mp3"):
    cleaned = clean_text(text)
    asyncio.run(_generate_tts(cleaned, output_path))
    print(f"Generated voiceover: {output_path}")
    return output_path


def get_audio_duration(file_path):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        file_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(res.stdout.strip())

# ==========================================
# 5. BACKGROUND MUSIC (YOUR 58 TRACKS)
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

    print("No music file found yet; rendering voiceover only.")
    return None

# ==========================================
# 6. MEDIA SOURCING: MULTI-CLIP B-ROLL
# ==========================================
def fetch_multiple_clips(query, count=3):
    """Fetches 3 different moody video clips so the Short never sits on one frozen photo."""
    clips = []

    # First check your local 'clips' folder if you add custom clips later
    if os.path.isdir("clips"):
        local_clips = [
            os.path.join("clips", f)
            for f in os.listdir("clips")
            if f.lower().endswith((".mp4", ".mov", ".mkv"))
        ]
        if local_clips:
            random.shuffle(local_clips)
            clips.extend(local_clips[:count])

    if len(clips) >= count:
        return clips[:count]

    # Fill the rest from Pixabay HD Video API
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
        params["q"] = "dark rain night city"
        res = requests.get(url, params=params, timeout=15).json()
        hits = res.get("hits", [])

    if not hits:
        raise RuntimeError("Could not find any video clips on Pixabay.")

    random.shuffle(hits)
    for idx, chosen in enumerate(hits):
        if len(clips) >= count:
            break
        videos = chosen.get("videos", {})
        best = videos.get("large") or videos.get("medium") or videos.get("small")
        video_url = best.get("url")
        if not video_url:
            continue
        save_path = f"bg_clip_{idx}.mp4"
        print(f"Downloading Pixabay clip {idx+1}: {video_url}")
        video_data = requests.get(video_url, timeout=30).content
        with open(save_path, "wb") as f:
            f.write(video_data)
        clips.append(save_path)

    return clips

# ==========================================
# 7. INDEPENDENT GEMINI MINI-STORY ENGINE
# ==========================================
def generate_content_data():
    past_hooks = load_used_hooks()
    past_block = "\n".join(f"- {h}" for h in past_hooks[-40:]) if past_hooks else "None yet."

    angles = [
        "betrayal by someone you trusted completely",
        "staying silent while everyone underestimates you",
        "walking away without begging for an apology",
        "building your future alone in the dark",
        "outgrowing friends who only liked the old version of you",
        "turning quiet pain into unstoppable discipline",
        "forgiving someone silently but never letting them back in",
        "moving in silence until your results make the noise",
        "realizing the person you sacrificed for would never do the same",
        "the exact moment you stopped explaining yourself to anyone",
        "surviving a season where nobody checked on you",
        "choosing peace and solitude over fake loyalty",
    ]
    chosen_angle = random.choice(angles)
    run_seed = f"{datetime.datetime.utcnow().isoformat()}-{random.randint(1000, 9999)}"

    prompt = f"""
Unique Run ID: {run_seed}
You are writing for a dark cinematic YouTube Shorts channel called Ghost Soldier.
Write ONE completely original, never-before-heard 5-sentence mini-story.
Topic angle: {chosen_angle}

Strict rules:
- NO sample quotes, NO cliches, NO generic motivational slogans.
- Sentence 1 (hook): 1 sharp emotional sentence that stops the viewer from scrolling.
- Sentences 2 to 4 (story/conflict): Build real tension about betrayal, silence, or quiet struggle.
- Sentence 5 (comeback): 1 cold, unforgettable punchline about rising quietly.
- Plain ASCII English ONLY. No emojis, no hashtags, no quotation marks.
- Total length: 70 to 105 words so it takes 25 to 45 seconds to narrate (under 60 seconds max).
- NEVER reuse ideas, phrasing, or openings from these past hooks:
{past_block}

Return ONLY valid JSON (no markdown, no backticks):
{{
  "title": "Short emotional title under 55 chars #shorts",
  "description": "Drop your thoughts below. #shorts #mindset #ghostsoldier #stoic",
  "sentences": [
    "Sentence 1 hook here.",
    "Sentence 2 here.",
    "Sentence 3 here.",
    "Sentence 4 here.",
    "Sentence 5 comeback here."
  ],
  "video_query": "2-3 word moody dark aesthetic video keyword"
}}
"""


    model = genai.GenerativeModel(
        "gemini-3.5-flash",
        generation_config={"temperature": 1.2, "top_p": 0.95},
    )
    response = model.generate_content(prompt)
    raw = response.text.strip().replace("```json", "").replace("```", "").strip()
    data = json.loads(raw, strict=False)
    return data

# ==========================================
# 8. FFMPEG MULTI-CLIP + VOICEOVER + SOFT MUSIC
# ==========================================
def build_story_short(clips, sentences, voiceover_path, music_path=None, output_path="short_output.mp4"):
    font_path = get_font_path()
    voice_dur = get_audio_duration(voiceover_path)
    total_dur = max(12.0, voice_dur + 7.0)

    num_sentences = len(sentences)
    seg_dur = total_dur / num_sentences

    segment_files = []
    for i, sentence in enumerate(sentences):
        clip_src = clips[i % len(clips)]
        seg_out = f"seg_{i}.mp4"
        lines = wrap_lines(sentence, max_chars=24)
        line_height = 76
        total_height = len(lines) * line_height
        start_y = f"(h-{total_height})/2"

        draw_filters = []
        for idx, line in enumerate(lines):
            safe_line = escape_drawtext(line)
            y_pos = f"{start_y}+{idx * line_height}"
            draw_filters.append(
                f"drawtext=fontfile={font_path}:text='{safe_line}':fontcolor=white:fontsize=54:"
                f"x=(w-text_w)/2:y={y_pos}:shadowcolor=black@0.95:shadowx=3:shadowy=3"
            )

        vf = (
            f"scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,"
            f"hue=s=0,"
            f"eq=contrast=1.22:brightness=-0.10,"
            f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.28:t=fill,"
            + ",".join(draw_filters)
        )

        subprocess.run([
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", clip_src,
            "-t", f"{seg_dur:.2f}",
            "-vf", vf,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", "-an",
            seg_out,
        ], check=True)
        segment_files.append(seg_out)

    with open("concat.txt", "w") as f:
        for seg in segment_files:
            f.write(f"file '{seg}'\n")

    visual_only = "visual_concat.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
        "-c", "copy", visual_only,
    ], check=True)

    # Mix: Voiceover at 100% volume + Soft Music at 18% volume
    if music_path:
        fade_start = max(0.0, total_dur - 2.0)
        filter_complex = (
            f"[1:a]volume=1.15,apad=pad_dur=7.0[vo];"
            f"[2:a]volume='if(lt(t,{voice_dur:.2f}),0.45,0.90)':eval=frame,"
            f"afade=t=out:st={fade_start:.2f}:d=1.5[bg];"
            f"[vo][bg]amix=inputs=2:duration=first:normalize=0:dropout_transition=2[aout]"
        )

        subprocess.run([
            "ffmpeg", "-y",
            "-i", visual_only,
            "-i", voiceover_path,
            "-stream_loop", "-1", "-i", music_path,
            "-filter_complex", filter_complex,
            "-map", "0:v:0", "-map", "[aout]",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p", "-r", "30",
            output_path,
        ], check=True)
    else:
        subprocess.run([
            "ffmpeg", "-y",
            "-i", visual_only,
            "-i", voiceover_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p", "-r", "30",
            output_path,
        ], check=True)

    return output_path

# ==========================================
# 9. YOUTUBE SHORTS UPLOADER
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
            "tags": ["shorts", "ghostsoldier", "mindset", "stoic", "story"],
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
# 10. MAIN RUNNER
# ==========================================
def main():
    data = generate_content_data()
    sentences = [clean_text(s) for s in data.get("sentences", []) if clean_text(s)]
    if len(sentences) < 2:
        raise RuntimeError("Gemini did not return enough sentences for a mini-story.")

    full_story = " ".join(sentences)
    print(f"Story Title: {data['title']}")
    print(f"Full Story: {full_story}")

    voiceover_path = create_voiceover(full_story, "voiceover.mp3")
    music_file = get_music_file()
    clips = fetch_multiple_clips(data.get("video_query", "dark rain night"), count=len(sentences))

    final_video = build_story_short(
        clips,
        sentences,
        voiceover_path,
        music_path=music_file,
        output_path="short_output.mp4",
    )

    upload_to_youtube(final_video, data["title"], data["description"])
    save_used_hook(sentences[0])


if __name__ == "__main__":
    main()
