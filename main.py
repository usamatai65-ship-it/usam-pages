import asyncio, json, os, random, subprocess, urllib.parse, urllib.request

import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

VOICE = os.environ.get("TTS_VOICE", "ur-PK-AsadNeural")
PRIVACY = os.environ.get("PRIVACY", "public")
FONT = os.environ.get("SUB_FONT", "Noto Naskh Arabic")
FPS = 30
STYLE = "dark horror, cinematic, eerie, moody lighting, highly detailed, no text, no watermark"
FALLBACK_QUERIES = ["dark foggy forest night", "abandoned house dark interior",
                    "dark empty hallway", "creepy night street"]

STORIES = [
    ("تین بجے کی دستک", [
        ("ہر رات ٹھیک تین بجے میرے کمرے کی دیوار پر دو بار دستک ہوتی ہے۔", "dark bedroom at night, moonlight on a bare wall, creepy"),
        ("میں اوپر والی منزل پر اکیلا رہتا ہوں۔ ساتھ والا کمرہ برسوں سے خالی ہے۔", "abandoned empty room door at the end of a dim hallway"),
        ("کل رات میں نے ہمت کر کے جواب میں دو بار دستک دی۔", "a trembling hand knocking on a dark old wall"),
        ("جواب آیا، مگر اس بار آواز میری الماری کے اندر سے تھی۔", "old wooden wardrobe slightly open in a dark bedroom, eerie"),
        ("میں نے اسے کھولا نہیں۔ اور اب دستک دوبارہ شروع ہو چکی ہے۔", "dark gap in a closet with a pale eye staring out, horror"),
    ]),
    ("اپنا ہی نمبر", [
        ("آدھی رات کو میرا فون بجا۔ اسکرین پر میرا اپنا نمبر جگمگا رہا تھا۔", "smartphone glowing in a pitch dark room at midnight"),
        ("میں نے کال اٹھائی تو دوسری طرف سے میری اپنی آواز سرگوشی میں بولی۔", "pale man holding a phone to his ear, terrified face, dark room"),
        ("نیچے مت جانا۔", "dark staircase leading down into blackness"),
        ("پھر کال کٹ گئی۔ اور نیچے سے کسی نے میرا نام پکارا۔", "shadowy figure standing at the bottom of a dark staircase"),
        ("وہ بھی میری ہی آواز تھی۔", "a faceless silhouette that looks identical to the viewer, horror"),
    ]),
    ("تیرہ سیڑھیاں", [
        ("ہمارے پرانے گھر کی سیڑھیاں تیرہ ہیں۔ میں برسوں سے روز انہیں گنتا ہوں۔", "old wooden staircase in a dim haunted house"),
        ("آج رات اندھیرے میں اوپر چڑھتے ہوئے میں نے چودہ سیڑھیاں گنیں۔", "view climbing dark stairs with a flashlight, extra step, eerie"),
        ("میں رک گیا۔ اور میرے پیچھے کوئی اور بھی رک گیا۔", "dark hallway with a tall shadow figure standing close behind, horror"),
    ]),
]


def get_story():
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        try:
            model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            prompt = ("Write an original scary horror micro-story in URDU (Urdu script) for a YouTube Short. "
                      "Split it into 5 short scenes. For each scene give the Urdu narration (1 or 2 short sentences) "
                      "and an English image prompt describing a dark creepy visual for that scene. "
                      "Strong hook, twist ending, no gore. Reply ONLY with JSON: "
                      '{"title": "Urdu title", "scenes": [{"text": "...", "image": "..."}]}')
            body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                               "generationConfig": {"responseMimeType": "application/json"}}).encode()
            req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
            data = json.load(urllib.request.urlopen(req, timeout=60))
            obj = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
            scenes = [(s["text"].strip(), s["image"].strip()) for s in obj["scenes"]]
            if obj.get("title") and len(scenes) >= 3:
                return obj["title"].strip(), scenes
        except Exception as e:
            print("Gemini failed, using fallback:", e)
    return random.choice(STORIES)


def pexels_image(query, path):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        print("PEXELS_API_KEY missing")
        return False
    try:
        url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
            {"query": query, "orientation": "portrait", "per_page": 15})
        req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "Mozilla/5.0"})
        photos = json.load(urllib.request.urlopen(req, timeout=60)).get("photos", [])
        if not photos:
            print("pexels: no photos for", query)
            return False
        src = random.choice(photos)["src"]
        req = urllib.request.Request(src.get("large2x") or src["portrait"],
                                     headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(req, timeout=120).read()
        if len(data) > 5000:
            with open(path, "wb") as f:
                f.write(data)
            return True
    except Exception as e:
        print("pexels failed:", query, e)
    return False


def fetch_image(prompt, path):
    main_q = prompt.split(",")[0].strip()
    for q in [main_q] + random.sample(FALLBACK_QUERIES, 2):
        if pexels_image(q, path):
            print("Pexels image OK for:", q)
            return
    q = urllib.parse.quote(f"{prompt}, {STYLE}")
    for attempt in range(3):
        try:
            url = (f"https://image.pollinations.ai/prompt/{q}"
                   f"?width=768&height=1344&nologo=true&seed={random.randint(1, 10**6)}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=120).read()
            if len(data) > 5000:
                with open(path, "wb") as f:
                    f.write(data)
                return
        except Exception as e:
            print("image retry", attempt, e)
    print("Using fallback dark background for", path)
    subprocess.check_call(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x150000:s=768x1344",
                           "-vf", "noise=alls=40:allf=t", "-frames:v", "1", path])


async def tts(text, path):
    await edge_tts.Communicate(text, VOICE, rate="-5%").save(path)


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def make_scene(img, audio, n, out):
    vf = ("scale=1296:2304:force_original_aspect_ratio=increase,crop=1296:2304,"
          "zoompan=z='min(1+0.0007*on,1.3)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
          f"d={n}:s=1080x1920:fps={FPS},eq=brightness=-0.08:saturation=0.8,vignette=PI/4,format=yuv420p")
    subprocess.check_call(["ffmpeg", "-y", "-i", img, "-i", audio, "-vf", vf, "-af", "apad",
                           "-t", f"{n / FPS:.3f}", "-c:v", "libx264", "-c:a", "aac",
                           "-ar", "44100", "-ac", "2", "-r", str(FPS), out])


def ts(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def write_ass(events, path):
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
            "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
            "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,{FONT},78,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,90,90,380,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = [f"Dialogue: 0,{ts(a)},{ts(b)},Default,,0,0,0,," + "{\\fad(250,250)}" + t.replace("\n", " ")
             for a, b, t in events]
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(lines) + "\n")


def upload(path, title):
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"],
                        client_secret=os.environ["YT_CLIENT_SECRET"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": f"{title} #Shorts"[:100],
                        "description": "ہارر کہانی #Shorts #horror #urdu #scary #ڈراؤنی_کہانی",
                        "tags": ["horror", "urdu horror", "scary", "shorts"], "categoryId": "24"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print("Uploaded: https://youtube.com/shorts/" + resp["id"])


if __name__ == "__main__":
    title, scenes = get_story()
    print("Title:", title)
    t0, events, clips = 0.0, [], []
    for i, (text, prompt) in enumerate(scenes):
        asyncio.run(tts(text, f"a{i}.mp3"))
        fetch_image(prompt, f"i{i}.jpg")
        n = int((duration(f"a{i}.mp3") + 0.5) * FPS)
        make_scene(f"i{i}.jpg", f"a{i}.mp3", n, f"s{i}.mp4")
        length = n / FPS
        events.append((t0 + 0.05, t0 + length - 0.05, text))
        clips.append(f"s{i}.mp4")
        t0 += length
    with open("list.txt", "w") as f:
        f.write("".join(f"file '{c}'\n" for c in clips))
    subprocess.check_call(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "full.mp4"])
    write_ass(events, "subs.ass")
    subprocess.check_call(["ffmpeg", "-y", "-i", "full.mp4", "-vf", "subtitles=subs.ass",
                           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy", "short.mp4"])
    upload("short.mp4", title)
