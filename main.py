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
    head_r = 55
    torso_len = 190
    arm_len = 135
    leg_len = 175

    # Subtle breathing / bouncing motion
    bounce = math.sin(t * 6.0) * 12
    hip_x, hip_y = cx, cy + 40 + bounce
    shoulder_x, shoulder_y = cx, hip_y - torso_len
    head_x, head_y = cx, shoulder_y - head_r - 15

    # Joint angles depending on pose
    if pose == "stressed":
        head_x += math.sin(t * 14) * 5
        l_elbow = (shoulder_x - 70, shoulder_y - 35)
        l_hand = (head_x - 50, head_y - 10)
        r_elbow = (shoulder_x + 70, shoulder_y - 35)
        r_hand = (head_x + 50, head_y - 10)
        l_foot = (hip_x - 70, hip_y + leg_len)
        r_foot = (hip_x + 70, hip_y + leg_len)
    elif pose == "thinking":
        l_elbow = (shoulder_x - 85, shoulder_y + 70)
        l_hand = (hip_x - 20, hip_y - 40)
        r_elbow = (shoulder_x + 75, shoulder_y + 40)
        r_hand = (head_x + 25, head_y + head_r + 15)
        l_foot = (hip_x - 55, hip_y + leg_len)
        r_foot = (hip_x + 65, hip_y + leg_len)
    elif pose == "running":
        swing = math.sin(t * 10.0)
        l_elbow = (shoulder_x - 60 * swing, shoulder_y + 80)
        l_hand = (shoulder_x - 95 * swing, shoulder_y + 25)
        r_elbow = (shoulder_x + 60 * swing, shoulder_y + 80)
        r_hand = (shoulder_x + 95 * swing, shoulder_y + 25)
        l_foot = (hip_x - 110 * swing, hip_y + leg_len - abs(swing) * 35)
        r_foot = (hip_x + 110 * swing, hip_y + leg_len - abs(swing) * 35)
    elif pose == "victory":
        wave = math.sin(t * 7.0) * 20
        l_elbow = (shoulder_x - 90, shoulder_y - 50)
        l_hand = (shoulder_x - 115, shoulder_y - 140 + wave)
        r_elbow = (shoulder_x + 90, shoulder_y - 50)
        r_hand = (shoulder_x + 115, shoulder_y - 140 - wave)
        l_foot = (hip_x - 80, hip_y + leg_len)
        r_foot = (hip_x + 80, hip_y + leg_len)
    else:  # pointing / walking
        wave = math.sin(t * 5.0) * 18
        l_elbow = (shoulder_x - 75, shoulder_y + 75)
        l_hand = (shoulder_x - 105, shoulder_y + 130)
        r_elbow = (shoulder_x + 85, shoulder_y - 10)
        r_hand = (shoulder_x + 175, shoulder_y - 45 + wave)
        l_foot = (hip_x - 65 + wave, hip_y + leg_len)
        r_foot = (hip_x + 65 - wave, hip_y + leg_len)

    # Outer glow halo behind head
    draw.ellipse(
        [head_x - head_r - 14, head_y - head_r - 14, head_x + head_r + 14, head_y + head_r + 14],
        outline=glow_color,
        width=6,
    )
    # Head
    draw.ellipse(
        [head_x - head_r, head_y - head_r, head_x + head_r, head_y + head_r],
        fill=(18, 18, 24),
        outline=accent_color,
        width=8,
    )

    # Torso & limbs
    w = 14
    draw.line([(shoulder_x, shoulder_y), (hip_x, hip_y)], fill=line_color, width=w)
    draw.line([(shoulder_x, shoulder_y), l_elbow, l_hand], fill=line_color, width=w, joint="curve")
    draw.line([(shoulder_x, shoulder_y), r_elbow, r_hand], fill=accent_color, width=w, joint="curve")
    draw.line([(hip_x, hip_y), l_foot], fill=line_color, width=w)
    draw.line([(hip_x, hip_y), r_foot], fill=line_color, width=w)


def station_4_editor(script_data, duration: float):
    segments = script_data["segments"]
    total_frames = int(duration * FPS)
    seg_duration = duration / len(segments)
    font = load_font(74)
    small_font = load_font(38)

    for frame_idx in range(total_frames):
        t = frame_idx / FPS
        seg_idx = min(int(t / seg_duration), len(segments) - 1)
        seg = segments[seg_idx]
        pose = seg.get("pose", "pointing")
        caption = seg.get("caption", "").upper()

        # Dark-mode canvas
        img = Image.new("RGB", (WIDTH, HEIGHT), (10, 10, 16))
        draw = ImageDraw.Draw(img)

        # Subtle background floor grid line
        floor_y = HEIGHT // 2 + 270
        draw.line([(120, floor_y), (WIDTH - 120, floor_y)], fill=(45, 50, 70), width=4)

        # Top progress bar
        progress = frame_idx / max(total_frames - 1, 1)
        bar_color = (0, 230, 255) if pose in ("victory", "pointing", "running") else (255, 70, 95)
        draw.rectangle([0, 0, int(WIDTH * progress), 14], fill=bar_color)

        # Label tag
        tag_text = "UPGRADE" if pose in ("victory", "pointing", "running") else "PROBLEM"
        draw.text((WIDTH // 2, 180), tag_text, fill=bar_color, font=small_font, anchor="mm")

        # Draw Stickman
        draw_stickman(draw, WIDTH // 2, HEIGHT // 2, t, pose)

        # Kinetic Caption (word wrap if long)
        words = caption.split()
        lines = []
        current = ""
        for word in words:
            if len(current + " " + word) <= 16:
                current = (current + " " + word).strip()
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)

        y_text = HEIGHT - 420
        for line in lines:
            draw.text((WIDTH // 2 + 3, y_text + 3), line, fill=(0, 0, 0), font=font, anchor="mm")
            draw.text((WIDTH // 2, y_text), line, fill=(255, 255, 255), font=font, anchor="mm")
            y_text += 92

        img.save(f"{FRAMES_DIR}/frame_{frame_idx:05d}.png")

    # Combine frames + audio with FFmpeg
    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-framerate",
        str(FPS),
        "-i",
        f"{FRAMES_DIR}/frame_%05d.png",
        "-i",
        OUTPUT_AUDIO,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        OUTPUT_VIDEO,
    ]
    subprocess.run(ffmpeg_cmd, check=True)


# ==========================================
# STATION 5: YOUTUBE UPLOAD
# ==========================================
def station_5_upload(script_data):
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
            "title": script_data["title"][:100],
            "description": script_data["description"],
            "tags": ["shorts", "selfimprovement", "animation"],
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(OUTPUT_VIDEO, chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print(f"Uploaded successfully! Video ID: {response.get('id')}")


if __name__ == "__main__":
    print("1/4 Generating script...")
    script = station_1_script()

    print("2/4 Generating voiceover...")
    duration = station_2_voiceover(script)
    print(f"Audio duration: {duration:.2f}s")

    print("3/4 Rendering stickman animation...")
    station_4_editor(script, duration)

    print("4/4 Uploading to YouTube...")
    station_5_upload(script)
