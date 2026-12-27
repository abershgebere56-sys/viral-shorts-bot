import os
import json
import asyncio
import subprocess
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
import edge_tts

# ==========================================
# CONFIGURATION - CHANGE YOUR NICHE HERE
# ==========================================
import random
import urllib.parse
import urllib.request

NICHES = [
    "Unbelievable football facts and Messi skills",
    "Mind-blowing science and space mysteries",
    "Crazy real-life psychological facts",
    "Shocking history secrets nobody talks about",
    "Insane tech and future facts",
]
NICHE = random.choice(NICHES)

VOICE = "en-US-AndrewNeural"  # Free realistic male voice
VIDEO_PRIVACY = "unlisted"    # Keep unlisted while testing

# Initialize Gemini client (uses your GEMINI_API_KEY secret)
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

# ==========================================
# STATION 1: RESEARCHER (Finds a viral topic)
# ==========================================
def station_1_researcher(niche: str) -> str:
    print(f"🔎 [Station 1: Researcher] Finding topic for: {niche}")
    prompt = f"""
    You are a viral YouTube Shorts researcher. Give me ONE shocking, fascinating, or little-known topic in this niche: '{niche}'.
    Reply with ONLY the topic title (1 short sentence), nothing else.
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    topic = response.text.strip()
    print(f"   ✅ Selected topic: {topic}")
    return topic

# ==========================================
# STATION 2: WRITER (Creates script & metadata)
# ==========================================
def station_2_writer(topic: str) -> dict:
    print(f"✍️ [Station 2: Writer] Writing script for: {topic}")
    prompt = f"""
    Write a high-retention 30-to-40 second YouTube Shorts script about: '{topic}'.
    
    Rules:
    - Start immediately with a strong hook in the first 3 seconds.
    - Keep sentences short, punchy, and spoken-word style (no stage directions, no emojis, no [brackets]).
    - End with a quick loop or question to drive comments.
    
    Return ONLY valid JSON with these exact keys:
    {{
        "title": "Catchy YouTube Title #shorts",
        "description": "Short engaging description with 3 hashtags",
        "tags": ["shorts", "facts", "viral"],
        "script": "The full spoken narration text here."
    }}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )
    data = json.loads(response.text)
    print(f"   ✅ Script ready ({len(data['script'].split())} words)")
    return data

# ==========================================
# STATION 3: VOICE ACTOR (Free AI voice + Subtitles)
# ==========================================
async def _generate_tts_and_subs(text: str, audio_path: str, srt_path: str):
    communicate = edge_tts.Communicate(text, VOICE)
    submaker = edge_tts.SubMaker()
    with open(audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                submaker.feed(chunk)
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write(submaker.get_srt())

def station_3_voice_actor(script: str, audio_path="voice.mp3", srt_path="subs.srt"):
    print("🎙️ [Station 3: Voice Actor] Generating voiceover and subtitles...")
    asyncio.run(_generate_tts_and_subs(script, audio_path, srt_path))
    print(f"   ✅ Saved {audio_path} and {srt_path}")
    return audio_path, srt_path

# ==========================================
# STATION 4: EDITOR (Builds vertical 1080x1920 video)
# ==========================================

def _download_pixabay_video(query: str, out_path: str = "bg.mp4") -> bool:
  api_key = os.environ.get("PIXABAY_API_KEY")
  if not api_key:
    return False
  try:
    url = f"https://pixabay.com/api/videos/?key={api_key}&q={urllib.parse.quote(query)}&per_page=5"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
      data = json.loads(resp.read().decode())
    hits = data.get("hits", [])
    if not hits:
      return False
    video = random.choice(hits)
    videos = video.get("videos", {})
    video_url = videos.get("large", {}).get("url") or videos.get(
        "medium", {}
    ).get("url")
    if not video_url:
      return False
    dl_req = urllib.request.Request(video_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(dl_req, timeout=30) as v_resp, open(out_path, "wb") as f:
      f.write(v_resp.read())
    return os.path.exists(out_path) and os.path.getsize(out_path) > 10000
  except Exception as e:
    print(f"⚠️ Pixabay fetch failed: {e}")
    return False
       


def station_4_editor(
    audio_path: str, srt_path: str, output_path="final_short.mp4", topic=""
):
  print("🎬 [Station 4: Editor] Rendering vertical Short with FFmpeg...")
  bg_path = "bg.mp4"
  search_query = topic if topic else NICHE
  short_query = " ".join(search_query.split()[:2])
  has_bg = _download_pixabay_video(short_query, bg_path)

  if has_bg:
    print(f"   ✅ Downloaded Pixabay HD video for: {short_query}")
    video_input = ["-stream_loop", "-1", "-i", bg_path]
    vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
  else:
    print("   ⚠️ Using fallback dark background")
    video_input = ["-f", "lavfi", "-i", "color=c=#0f172a:s=1080x1920:r=30"]
    vf = None

  cmd = ["ffmpeg", "-y", *video_input, "-i", audio_path]
  if vf:
        cmd += ["-vf", vf]
  probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            audio_path,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
  duration = probe.stdout.strip()
  cmd += [
        "-t",
        duration,
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        output_path,
    ]
  subprocess.run(cmd, check=True)
  print(f"    ✅ Finished video saved to {output_path}")
  return output_path



    
# ==========================================
# STATION 5: PUBLISHER (Uploads to YouTube)
# ==========================================
def station_5_publisher(video_path: str, metadata: dict):
    print("🚀 [Station 5: Publisher] Uploading to YouTube...")
    
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": metadata["title"][:100],
            "description": metadata["description"],
            "tags": metadata.get("tags", ["shorts"]),
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": VIDEO_PRIVACY,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print(f"   ✅ Uploaded! Video ID: {response['id']}")
    return response["id"]

# ==========================================
# RUN THE FULL ASSEMBLY LINE
# ==========================================
def main():
    topic = station_1_researcher(NICHE)
    metadata = station_2_writer(topic)
    audio_path, srt_path = station_3_voice_actor(metadata["script"])
    video_path = station_4_editor(audio_path, srt_path)
    station_5_publisher(video_path, metadata)

if __name__ == "__main__":
    main()
