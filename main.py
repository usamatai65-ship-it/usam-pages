import asyncio, json, os, random, subprocess, textwrap, urllib.request

import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
VOICE = os.environ.get("TTS_VOICE", "en-US-GuyNeural")
PRIVACY = os.environ.get("PRIVACY", "public")

FALLBACK = [
    ("The Knock at 3 AM", "Every night at three, someone knocks twice on my bedroom wall. I live alone on the top floor. Last night I knocked back. Two knocks answered, but this time they came from inside my closet. I haven't opened it. I'm still sitting here, and the knocking has started again."),
    ("Do Not Answer", "My phone rang at midnight. It was my own number. I answered, and I heard myself whisper, do not go downstairs. Then the line went dead. Downstairs, someone began to call my name, in my own voice."),
    ("The Extra Step", "Our old staircase has thirteen steps. I have counted them every day for years. Tonight, walking up in the dark, I counted fourteen. I stopped. Behind me, something else stopped too."),
    ("Mirror Rules", "My grandmother covered every mirror at night. She said they watch us sleep. I laughed and uncovered one. This morning my reflection was already smiling, before I was."),
    ("Still Awake", "The baby monitor crackled at two in the morning. A soft voice was singing a lullaby. My daughter was sleeping beside me. I looked at the screen. The crib was empty, and the singing was getting closer."),
]

def get_story():
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        try:
            model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            prompt = ("Write an original, creepy horror micro-story in English for a YouTube Short, "
                      "about 100 words, strong hook in the first sentence, twist ending, no gore. "
                      "Reply ONLY with JSON: {\"title\": \"...\", \"story\": \"...\"}")
            body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                               "generationConfig": {"responseMimeType": "application/json"}}).encode()
            req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
            data = json.load(urllib.request.urlopen(req, timeout=60))
            obj = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
            if obj.get("story") and obj.get("title"):
                return obj["title"].strip(), obj["story"].strip()
        except Exception as e:
            print("Gemini failed, using fallback:", e)
    return random.choice(FALLBACK)

async def make_audio(text, path):
    await edge_tts.Communicate(text, VOICE, rate="-8%").save(path)

def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", path])
    return float(out.strip())

def make_video(story, audio, out):
    dur = duration(audio)
    words = story.split()
    chunks = [" ".join(words[i:i + 6]) for i in range(0, len(words), 6)]
    total = len(words)
    t, filters = 0.0, []
    for i, c in enumerate(chunks):
        n = len(c.split())
        span = dur * n / total
        with open(f"c{i}.txt", "w") as f:
            f.write("\n".join(textwrap.wrap(c, 18)))
        filters.append(
            f"drawtext=fontfile={FONT}:textfile=c{i}.txt:fontcolor=white:fontsize=84:"
            f"line_spacing=14:x=(w-text_w)/2:y=(h-text_h)/2:borderw=5:bordercolor=black:"
            f"enable='between(t,{t:.2f},{t + span:.2f})'")
        t += span
    vf = "noise=alls=25:allf=t,vignette=PI/4," + ",".join(filters)
    subprocess.check_call([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x120000:s=1080x1920:r=30",
        "-i", audio, "-vf", vf, "-t", f"{dur + 0.6:.2f}", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out])

def upload(path, title):
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"],
                        client_secret=os.environ["YT_CLIENT_SECRET"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": f"{title} #Shorts"[:100],
                        "description": "Horror story #Shorts #horror #scary #creepy",
                        "tags": ["horror", "scary", "creepy", "shorts"], "categoryId": "24"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print("Uploaded: https://youtube.com/shorts/" + resp["id"])

if __name__ == "__main__":
    title, story = get_story()
    print("Title:", title)
    asyncio.run(make_audio(story, "voice.mp3"))
    make_video(story, "voice.mp3", "short.mp4")
    upload("short.mp4", title)
