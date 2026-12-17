import asyncio, json, os, random, shutil, subprocess, time, urllib.error, urllib.parse, urllib.request

import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

VOICE = os.environ.get("TTS_VOICE", "ur-PK-AsadNeural")
PRIVACY = os.environ.get("PRIVACY") or "public"
FONT = os.environ.get("SUB_FONT", "Noto Naskh Arabic")
FPS = 30
SEEN_CLIPS = set()

THEMES = ["empty hospital", "abandoned school", "old well", "graveyard", "mirror",
          "midnight train", "old doll", "village at night", "elevator", "basement",
          "rainy night road", "old wedding house", "abandoned factory", "dark river",
          "old radio", "empty bus stop", "locked room", "old photograph",
          "night shift", "dark attic", "lonely highway", "old cinema"]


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


def pick_models(key):
    names = []
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}&pageSize=100"
        data = json.load(urllib.request.urlopen(url, timeout=30))
        for m in data.get("models", []):
            n = m["name"].split("/")[-1]
            if ("flash" in n and "generateContent" in m.get("supportedGenerationMethods", [])
                    and not any(x in n for x in ("image", "tts", "live", "audio", "embedding"))):
                names.append(n)
    except Exception as e:
        print("Model list failed:", e)
    names.sort(key=lambda n: (0 if "latest" in n else 1, "lite" in n, n))
    models = [os.environ.get("GEMINI_MODEL")] + names[:4] + ["gemini-flash-latest", "gemini-flash-lite-latest"]
    return list(dict.fromkeys(m for m in models if m))


def get_story():
    used = load_used()
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("GEMINI_API_KEY missing")
    models = pick_models(key)
    print("Models to try:", models)
    for attempt in range(6):
        model = models[attempt % len(models)]
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            theme = random.choice(THEMES)
            prompt = ("Write an original scary horror story in URDU (Urdu script) for a YouTube Short "
                      "of about 75 to 90 seconds when narrated. "
                      f"The story is set around: {theme}. "
                      "Split it into exactly 10 scenes. For each scene give the Urdu narration "
                      "(2 or 3 sentences, around 25 to 35 words) and a stock-video search query in English. "
                      "The query MUST be 1 to 3 simple words naming a concrete object or place that is "
                      "literally mentioned or happening in that scene's narration, and that a stock footage "
                      "site would have (examples: dark staircase, old mirror, foggy road, empty hospital corridor, "
                      "candle flame, night window). No abstract words, no people's names. "
                      "Also give 'setting': 1 or 2 English words for the main location of the whole story. "
                      "Strong hook in the first scene, rising tension, twist ending, no gore. "
                      f"Do NOT reuse these titles: {json.dumps(used[-20:], ensure_ascii=False)}. "
                      "Reply ONLY with JSON: "
                      '{"title": "Urdu title", "setting": "...", "scenes": [{"text": "...", "query": "..."}]}')
            body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                               "generationConfig": {"responseMimeType": "application/json",
                                                    "temperature": 1.1}}).encode()
            req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
            data = json.load(urllib.request.urlopen(req, timeout=120))
            obj = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
            scenes = [(s["text"].strip(), (s.get("query") or theme).strip()) for s in obj["scenes"]]
            title = (obj.get("title") or "").strip()
            setting = (obj.get("setting") or theme).strip()
            if title and title not in used and len(scenes) >= 6:
                print("Story from Gemini:", model, "| setting:", setting, "| scenes:", len(scenes))
                return title, setting, scenes
            print("Gemini attempt", attempt + 1, "gave unusable story")
        except urllib.error.HTTPError as e:
            print("Gemini attempt", attempt + 1, "failed:", model, "HTTP", e.code)
            if e.code == 404:
                continue
        except Exception as e:
            print("Gemini attempt", attempt + 1, "failed:", model, e)
        time.sleep(20)
    raise SystemExit("Gemini failed 6 times. No video uploaded (to avoid repeat).")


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
        top = [h for h in hits[:6] if h.get("id") not in SEEN_CLIPS]
        random.shuffle(top)
        for h in top:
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
                SEEN_CLIPS.add(h.get("id"))
                return True
        print("pixabay: no usable video for", query)
    except Exception as e:
        print("pixabay failed:", query, e)
    return False


def fetch_clip(query, setting, path):
    short = " ".join(query.split()[:2])
    queries = [query, short, "dark " + short, setting, "dark " + setting]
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
    title, setting, scenes = get_story()
    print("Title:", title)
    t0, events, clips, prev = 0.0, [], [], None
    for i, (text, query) in enumerate(scenes):
        asyncio.run(tts(text, f"a{i}.mp3"))
        raw = f"v{i}.mp4"
        if not fetch_clip(query, setting, raw):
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
