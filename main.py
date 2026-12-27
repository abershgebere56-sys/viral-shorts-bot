import asyncio
import json
import math
import os
import subprocess
import edge_tts
from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFont

# ==========================================
# CONFIGURATION & SETUP
# ==========================================
WIDTH, HEIGHT = 1080, 1920
FPS = 30
VOICE = "en-US-ChristopherNeural"
OUTPUT_AUDIO = "voiceover.mp3"
OUTPUT_VIDEO = "final_short.mp4"
FRAMES_DIR = "frames"

os.makedirs(FRAMES_DIR, exist_ok=True)


# ==========================================
# STATION 1: SCRIPT GENERATION (GEMINI API)
# ==========================================
def station_1_script():
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)

    prompt = """
    Write a punchy, high-retention 50-second YouTube Short script in the "Problem -> Upgrade" format
    (e.g., psychology, productivity, discipline, or focus).
    Return ONLY valid JSON with this exact structure:
    {
      "title": "Catchy Short Title #shorts",
      "description": "Short description with hashtags",
      "segments": [
        {"pose": "stressed", "caption": "Short 4-6 word punchy line", "text": "Spoken sentence for TTS."},
        {"pose": "thinking", "caption": "Next punchy line", "text": "Next spoken sentence."},
        {"pose": "running", "caption": "Action line", "text": "Spoken action line."},
        {"pose": "victory", "caption": "The upgrade result", "text": "Spoken upgrade line."}
      ]
    }
    Allowed poses: "stressed", "thinking", "walking", "running", "victory", "pointing".
    Keep total spoken words around 110-130 words. Include 8 to 10 segments.
    """

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return json.loads(response.text)


# ==========================================
# STATION 2: VOICEOVER (EDGE-TTS)
# ==========================================
async def _generate_tts(full_text: str):
    communicate = edge_tts.Communicate(full_text, VOICE, rate="+8%")
    await communicate.save(OUTPUT_AUDIO)


def station_2_voiceover(script_data):
    full_text = " ".join([seg["text"] for seg in script_data["segments"]])
    asyncio.run(_generate_tts(full_text))

    # Measure exact audio duration using ffprobe
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        OUTPUT_AUDIO,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(result.stdout.strip())


# ==========================================
# STATION 4: STICKMAN ANIMATION ENGINE
# ==========================================
def load_font(size: int):
    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in font_paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_stickman(draw: ImageDraw.ImageDraw, cx: int, cy: int, t: float, pose: str):
    """Draws a modern minimalist stickman with smooth joint kinematics and glowing accents."""
    line_color = (245, 245, 250)  # Crisp off-white
    accent_color = (0, 230, 255) if pose in ("victory", "pointing", "running") else (255, 70, 95)
    glow_color = (0, 140, 180) if pose in ("victory", "pointing", "running") else (180, 40, 60)
