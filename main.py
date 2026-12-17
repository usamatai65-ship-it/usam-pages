import asyncio, json, os, random, shutil, subprocess, urllib.parse, urllib.request

import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

VOICE = os.environ.get("TTS_VOICE", "ur-PK-AsadNeural")
PRIVACY = os.environ.get("PRIVACY") or "public"
FONT = os.environ.get("SUB_FONT", "Noto Naskh Arabic")
FPS = 30
FALLBACK_QUERIES = ["dark forest", "fog", "haunted house", "dark hallway", "night street", "abandoned"]

THEMES = ["empty hospital", "abandoned school", "old well", "graveyard", "mirror",
          "midnight train", "old doll", "village at night", "elevator", "basement",
          "rainy night road", "old wedding house", "abandoned factory", "dark river",
          "old radio", "empty bus stop"]

STORIES = [
    ("تین بجے کی دستک", [
        ("ہر رات ٹھیک تین بجے میرے کمرے کی دیوار پر دو بار دستک ہوتی ہے۔", "dark bedroom"),
        ("میں اوپر والی منزل پر اکیلا رہتا ہوں۔ ساتھ والا کمرہ برسوں سے خالی ہے۔", "abandoned room"),
        ("کل رات میں نے ہمت کر کے جواب میں دو بار دستک دی۔", "dark wall"),
        ("جواب آیا، مگر اس بار آواز میری الماری کے اندر سے تھی۔", "old wardrobe"),
        ("میں نے اسے کھولا نہیں۔ اور اب دستک دوبارہ شروع ہو چکی ہے۔", "dark closet"),
    ]),
    ("اپنا ہی نمبر", [
        ("آدھی رات کو میرا فون بجا۔ اسکرین پر میرا اپنا نمبر جگمگا رہا تھا۔", "phone dark"),
        ("میں نے کال اٹھائی تو دوسری طرف سے میری اپنی آواز سرگوشی میں بولی۔", "scared man"),
        ("نیچے مت جانا۔", "dark stairs"),
        ("پھر کال کٹ گئی۔ اور نیچے سے کسی نے میرا نام پکارا۔", "shadow figure"),
        ("وہ بھی میری ہی آواز تھی۔", "silhouette fog"),
    ]),
    ("تیرہ سیڑھیاں", [
        ("ہمارے پرانے گھر کی سیڑھیاں تیرہ ہیں۔ میں برسوں سے روز انہیں گنتا ہوں۔", "old staircase"),
        ("آج رات اندھیرے میں اوپر چڑھتے ہوئے میں نے چودہ سیڑھیاں گنیں۔", "flashlight stairs"),
        ("میں رک گیا۔ اور میرے پیچھے کوئی اور بھی رک گیا۔", "dark hallway"),
    ]),
]


def load_used():
    try:
        with open("used.json", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_used(title):
    used = load_used()
    used.append(title)
    with open("used.json", "w", encoding="utf-8") as f:
        json.dump(used[-100:], f, ensure_ascii=False)


def get_story():
    used = load_used()
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        model = os.environ.get("GEMINI_MODEL") or "gemini-flash-latest"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        for attempt in range(3):
            try:
                theme = random.choice(THEMES)
                prompt = ("Write an original scary horror micro-story in URDU (Urdu script) for a YouTube Short. "
                          f"The story theme is: {theme}. "
                          "Split it into 5 short scenes. For each scene give the Urdu narration (1 or 2 short sentences) "
                          "and a stock-video search query in English of 1 to 3 simple words describing a dark creepy visual "
                          "(for example: foggy forest, empty hospital, dark stairs). "
                          "Strong hook, twist ending, no gore. "
                          f"Do NOT reuse these titles: {json.dumps(used[-20:], ensure_ascii=False)}. "
                          "Reply ONLY with JSON: "
                          '{"title": "Urdu title", "scenes": [{"text": "...", "query": "..."}]}')
                body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                                   "generationConfig": {"responseMimeType": "application/json",
                                                        "temperature": 1.2}}).encode()
                req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
                data = json.load(urllib.request.urlopen(req, timeout=120))
                obj = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
                scenes = [(s["text"].strip(), (s.get("query") or "dark forest").strip())
                          for s in obj["scenes"]]
                title = (obj.get("title") or "").strip()
                if title and title not in used and len(scenes) >= 3:
                    print("Story from Gemini, theme:", theme)
                    return title, scenes
            except Exception as e:
                print("Gemini attempt", attempt + 1, "failed:", e)
    else:
        print("GEMINI_API_KEY missing, using fallback story")
    fresh = [s for s in STORIES if s[0] not in used] or STORIES
    return random.choice(fresh)


def pixabay_video(query, path):
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        print("PIXABAY_API_KEY missing")
        return False
    try:
        url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
            {"key": key, "q": query[:100], "per_page": 20, "safesearch": "true"})
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        hits = json.load(urllib.request.urlopen(req, timeout=60)).get("hits", [])
        random.shuffle(hits)
        for h in hits:
            vids = h.get("videos", {})
            opts = [vids[k] for k in ("large", "medium", "small") if vids.get(k, {}).get("url")]
            hd = [o for o in opts if o.get("height", 0) >= 1080 and o.get("width", 0) <= 2000]
            pick = (sorted(hd, key=lambda o: o.get("size", 0))[:1]
                    or sorted(opts, key=lambda o: -o.get("height", 0))[:1] or [None])[0]
            if not pick:
                continue
            req = urllib.request.Request(pick["url"], headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=180).read()
            if len(data) > 20000:
                with open(path, "wb") as fh:
                    fh.write(data)
                return True
        print("pixabay: no usable video for", query)
    except Exception as e:
        print("pixabay failed:", query, e)
    return False


def fetch_clip(prompt, path):
    first = prompt.split(",")[0].strip()
    short = " ".join(first.split()[:2])
    queries = [first, short] + random.sample(FALLBACK_QUERIES, 3)
    for q in dict.fromkeys(queries):
        if pixabay_video(q, path):
            print("Pixabay clip OK for:", q)
            return True
    return False


async def tts(text, path):
    await edge_tts.Communicate(text, VOICE, rate="-5%").save(path)


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def make_scene(clip, audio, seconds, out):
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
          f"fps={FPS},eq=brightness=-0.08:saturation=0.8,vignette=PI/4,format=yuv420p")
    subprocess.check_call(["ffmpeg", "-y", "-stream_loop", "-1", "-i", clip, "-i", audio,
                           "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", "apad",
                           "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                           "-c:a", "aac", "-ar", "44100", "-ac", "2", "-r", str(FPS), out])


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
    t0, events, clips, prev = 0.0, [], [], None
    for i, (text, prompt) in enumerate(scenes):
        asyncio.run(tts(text, f"a{i}.mp3"))
        raw = f"v{i}.mp4"
        if not fetch_clip(prompt, raw):
            if prev is None:
                raise SystemExit("No Pixabay clip found. Check PIXABAY_API_KEY secret.")
            print("Reusing previous clip for scene", i)
            shutil.copy(prev, raw)
        prev = raw
        length = duration(f"a{i}.mp3") + 0.5
        make_scene(raw, f"a{i}.mp3", length, f"s{i}.mp4")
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
    save_used(title)
