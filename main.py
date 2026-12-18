import asyncio, json, os, random, shutil, subprocess, time, urllib.error, urllib.parse, urllib.request

import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

VOICE = os.environ.get("TTS_VOICE", "ur-PK-AsadNeural")
VOICE_PITCH = os.environ.get("TTS_PITCH", "-14Hz")
VOICE_RATE = os.environ.get("TTS_RATE", "-8%")
PRIVACY = os.environ.get("PRIVACY") or "public"
FPS = 30
SEEN_CLIPS = set()
VOICE_AF = "equalizer=f=120:width_type=h:width=120:g=5,aecho=0.8:0.6:45:0.22,apad"
GRADE = "eq=brightness=-0.10:contrast=1.1:saturation=0.65,noise=alls=9:allf=t,vignette=PI/3.5,format=yuv420p"

HORROR_WORDS = ("horror", "dark", "scary", "creepy", "spooky", "haunted", "fog", "foggy", "mist",
                "night", "abandoned", "ghost", "shadow", "eerie", "mystery", "gloomy", "forest",
                "cemetery", "graveyard", "candle", "mirror", "hospital", "old", "storm", "rain")
HORROR_QUERIES = ["horror dark", "haunted house", "dark forest fog", "creepy hallway",
                  "abandoned building", "scary night", "foggy road night", "dark corridor"]

THEMES = ["empty hospital night duty", "abandoned school", "old well in village", "graveyard near home",
          "mirror in old house", "midnight train station", "old doll found in attic",
          "village at night", "building elevator at 3 am", "basement store room",
          "rainy night highway", "relative's old house", "closed factory night shift",
          "river bank at night", "old radio", "empty bus stop at night", "locked room upstairs",
          "old photograph", "hostel room", "rooftop at night", "newly rented flat", "wedding house at night"]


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
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}&pageSize=200"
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


def get_story(key):
    used = load_used()
    models = pick_models(key)
    print("Models to try:", models)
    for attempt in range(6):
        model = models[attempt % len(models)]
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            theme = random.choice(THEMES)
            prompt = ("Write an original horror story in URDU (Urdu script) for a YouTube Short of about "
                      "75 to 90 seconds when narrated. "
                      "LANGUAGE RULE (most important): write in very simple, plain, everyday spoken Urdu, "
                      "exactly how people talk at home in Pakistan, like a friend telling a story on the phone. "
                      "Use only easy common words a 10 year old understands. Short sentences, maximum 10 words each. "
                      "Never use literary, poetic, Persian or Arabic heavy words. "
                      "Use easy words: dar (not khauf), andhera (not zulmat), awaaz (not sada), "
                      "achanak (not yakayak), dara dene wala (not haibatnaak), kamra, darwaza, raat, ghar. "
                      "Common English words (phone, light, room, door, mirror) are fine. "
                      "STYLE: it must feel like a REAL experience told in first person (main ne...), "
                      "as if it truly happened in Pakistan. Believable details: a real sounding city or mohalla, "
                      "time of night, ordinary objects, a friend or relative by simple name. "
                      "Slow realistic dread, small strange things that grow. No cartoon ghosts, no woman in white. "
                      "The ending is a chilling unresolved detail. "
                      f"The story is set around: {theme}. "
                      "Split it into exactly 10 scenes. For each scene give: 'text' = Urdu narration "
                      "(2 or 3 short simple sentences, around 25 to 35 words); 'query' = 2 or 3 simple English words "
                      "for a dark creepy stock-video search matching that scene "
                      "(examples: dark corridor, foggy forest night, old house door, candle dark room). "
                      "Also give 'setting': 1 or 2 English words for the main location. "
                      "Strong hook in the first scene. "
                      f"Do NOT reuse these titles: {json.dumps(used[-20:], ensure_ascii=False)}. "
                      "Reply ONLY with JSON: "
                      '{"title": "short simple Urdu title", "setting": "...", "scenes": '
                      '[{"text": "...", "query": "..."}]}')
            body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                               "generationConfig": {"responseMimeType": "application/json",
                                                    "temperature": 1.0}}).encode()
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


def horror_score(hit):
    tags = (hit.get("tags") or "").lower()
    return sum(1 for w in HORROR_WORDS if w in tags)


def pixabay_video(query, path):
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        print("PIXABAY_API_KEY missing")
        return False
    try:
        url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
            {"key": key, "q": query[:100], "per_page": 30, "safesearch": "true"})
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        hits = json.load(urllib.request.urlopen(req, timeout=60)).get("hits", [])
        hits = [h for h in hits if h.get("id") not in SEEN_CLIPS and horror_score(h) > 0]
        hits.sort(key=lambda h: -horror_score(h))
        top = hits[:6]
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
        print("pixabay: no usable horror video for", query)
    except Exception as e:
        print("pixabay failed:", query, e)
    return False


def fetch_clip(query, setting, path):
    short = " ".join(query.split()[:2])
    queries = ["horror " + query, "dark " + query, query, "horror " + short, "dark " + short,
               "horror " + setting, "dark " + setting]
    queries += random.sample(HORROR_QUERIES, 3)
    for q in dict.fromkeys(queries):
        if pixabay_video(q, path):
            print("Pixabay clip OK for:", q)
            return True
    return False


async def tts(text, path):
    await edge_tts.Communicate(text, VOICE, rate=VOICE_RATE, pitch=VOICE_PITCH).save(path)


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def make_scene_clip(clip, audio, seconds, out):
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
          f"fps={FPS},{GRADE}")
    subprocess.check_call(["ffmpeg", "-y", "-stream_loop", "-1", "-i", clip, "-i", audio,
                           "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", VOICE_AF,
                           "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                           "-c:a", "aac", "-ar", "44100", "-ac", "2", "-r", str(FPS), out])


def add_ambience(src, out):
    total = duration(src)
    t = f"{total + 1:.2f}"
    fc = ("[1]lowpass=f=350,volume=0.9[wind];"
          "[2]tremolo=f=0.12:d=0.8,volume=0.55[d1];"
          "[3]tremolo=f=0.25:d=0.9,volume=0.30[d2];"
          "[4]tremolo=f=0.10:d=0.6,volume=0.035[p1];"
          "[5]tremolo=f=0.10:d=0.6,volume=0.03[p2];"
          "[wind][d1][d2][p1][p2]amix=inputs=5:normalize=0,volume=0.30,"
          f"afade=t=in:d=2,afade=t=out:st={max(total - 3, 0):.2f}:d=3[amb];"
          "[0:a][amb]amix=inputs=2:duration=first:normalize=0[a]")
    subprocess.check_call([
        "ffmpeg", "-y", "-i", src,
        "-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=0.6:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=55:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=82:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=220:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=233:duration={t}",
        "-filter_complex", fc, "-map", "0:v:0", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", out])


def upload(path, title):
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"],
                        client_secret=os.environ["YT_CLIENT_SECRET"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": f"{title} #Shorts"[:100],
                        "description": "ڈراؤنی کہانی (فرضی کہانی) #Shorts #horror #urdu #scary #ڈراؤنی_کہانی",
                        "tags": ["horror", "urdu horror", "scary", "shorts", "horror story"],
                        "categoryId": "24"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print("Uploaded: https://youtube.com/shorts/" + resp["id"])


if __name__ == "__main__":
    gkey = os.environ.get("GEMINI_API_KEY")
    if not gkey:
        raise SystemExit("GEMINI_API_KEY missing")
    title, setting, scenes = get_story(gkey)
    print("Title:", title)
    clips, prev = [], None
    for i, (text, query) in enumerate(scenes):
        asyncio.run(tts(text, f"a{i}.mp3"))
        length = duration(f"a{i}.mp3") + 0.5
        raw = f"v{i}.mp4"
        if not fetch_clip(query, setting, raw):
            if prev is None:
                raise SystemExit("No Pixabay clip found. Check PIXABAY_API_KEY secret.")
            print("Reusing previous clip for scene", i)
            shutil.copy(prev, raw)
        prev = raw
        make_scene_clip(raw, f"a{i}.mp3", length, f"s{i}.mp4")
        clips.append(f"s{i}.mp4")
    with open("list.txt", "w") as f:
        f.write("".join(f"file '{c}'\n" for c in clips))
    subprocess.check_call(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt",
                           "-c", "copy", "full.mp4"])
    add_ambience("full.mp4", "short.mp4")
    upload("short.mp4", title)
    save_used(title)
