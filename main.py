import os
import subprocess
from google import genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# --- SETTINGS (You can change these later) ---
SEARCH_QUERY = "ytsearch1:motivational speech short"  # Finds 1 video to clip
RAW_VIDEO = "raw.mp4"
FINAL_SHORT = "short.mp4"
CLIP_DURATION = "55"  # Seconds (must be under 60 for Shorts)


def download_video():
    print("Downloading source video...")
    subprocess.run([
        "yt-dlp",
        "-f", "best[ext=mp4]/best",
        "-o", RAW_VIDEO,
        SEARCH_QUERY
    ], check=True)


def create_vertical_short():
    print("Cutting and converting to vertical 9:16 Short...")
    subprocess.run([
        "ffmpeg", "-y",
        "-i", RAW_VIDEO,
        "-t", CLIP_DURATION,
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
        "-c:v", "libx264",
        "-c:a", "aac",
        "-preset", "fast",
        FINAL_SHORT
    ], check=True)


def generate_metadata():
    print("Generating viral title & description with Gemini...")
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)

    prompt = (
        "Write a short, catchy, viral YouTube Shorts title (under 60 characters, "
        "include #shorts) and a 1-sentence description for a motivational clip. "
        "Format your answer exactly like this:\n"
        "TITLE: <title>\n"
        "DESC: <description>"
    )
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt
    )
    text = response.text.strip()

    title = "Daily Motivation #shorts"
    description = "Stay focused and keep going! #shorts #motivation"
    for line in text.splitlines():
        if line.startswith("TITLE:"):
            title = line.replace("TITLE:", "").strip()[:100]
        elif line.startswith("DESC:"):
            description = line.replace("DESC:", "").strip()

    return title, description


def upload_to_youtube(title, description):
    print("Uploading to YouTube...")
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )

    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": ["shorts", "viral", "motivation"],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": "unlisted",  # Change to "public" when you are ready!
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(FINAL_SHORT, chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print(f"Uploaded successfully! Video ID: {response['id']}")


if __name__ == "__main__":
    download_video()
    create_vertical_short()
    title, description = generate_metadata()
    print(f"Title: {title}")
    upload_to_youtube(title, description)
