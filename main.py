import asyncio, json, os, random, shutil, subprocess, time, urllib.error, urllib.parse, urllib.request

import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

VOICES = {"male": ("ur-PK-AsadNeural", "-8Hz", "-5%"),
          "female": ("ur-PK-UzmaNeural", "-2Hz", "-5%")}
GENDER = os.environ.get("NARRATOR") or random.choice(["male", "female"])
if GENDER not in VOICES:
    GENDER = "male"
VOICE, VOICE_PITCH, VOICE_RATE = VOICES[GENDER]
PRIVACY = os.environ.get("PRIVACY") or "public"
FPS = 30
VOICE_AF = ("highpass=f=70,equalizer=f=150:width_type=h:width=150:g=3,"
            "acompressor=threshold=-18dB:ratio=3,volume=1.5,apad")
GRADE = "noise=alls=8:allf=t,vignette=PI/3.5,format=yuv420p"
STYLE = ("dark horror, cinematic, photorealistic, low light, heavy shadows, film grain, "
         "foggy, moody, vertical composition, no text, no watermark, no close-up faces")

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
    narrator = "man" if GENDER == "male" else "woman"
    for attempt in range(6):
        model = models[attempt % len(models)]
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            theme = random.choice(THEMES)
            prompt = ("Write an original horror story in URDU (Urdu script) for a YouTube Short of about "
                      "70 to 85 seconds when narrated. "
                      "HOOK RULE (very important): scene 1 must be a shocking hook of only 1 or 2 very short "
                      "sentences (12 to 20 words) that shows the scariest or strangest moment of the story, "
                      "so the viewer must keep listening to know what happened. Then the story continues from the beginning. "
                      "LANGUAGE RULE: write in very simple, plain, everyday spoken Urdu, "
                      "exactly how people talk at home in Pakistan, like a friend telling a story on the phone. "
                      "Use only easy common words a 10 year old understands. Short sentences, maximum 10 words each. "
                      "Never use literary, poetic, Persian or Arabic heavy words. "
                      "Common English words (phone, light, room, door, mirror) are fine. "
                      "STYLE: it must feel like a REAL experience told in first person (main ne...), "
                      "as if it truly happened in Pakistan. Believable details: a real sounding city or mohalla, "
                      "time of night, ordinary objects, a friend or relative by simple name. "
                      "Slow realistic dread, small strange things that grow. No cartoon ghosts, no woman in white. "
                      "The ending is a chilling unresolved detail. "
                      f"The narrator is a {narrator}, so use correct Urdu grammar for that gender "
                      "(main gaya or main gayi, mera or meri). "
                      f"The story is set around: {theme}. "
                      "Split it into exactly 10 scenes. For each scene give: "
                      "'text' = Urdu narration (scene 1: hook as above; other scenes: 2 or 3 short simple sentences, "
                      "25 to 35 words); "
                      "'image' = an English image prompt (15 to 30 words) describing exactly what is visible in that "
                      "scene: place, objects, lighting, mood. Show objects, places or people only from behind or as "
                      "silhouettes, never clear faces. The image must match the narration of that scene. "
                      "Also give 'look': one English sentence describing the shared visual look of the whole story "
                      "(location type, colours, time of night) so all images feel like one story. "
                      f"Do NOT reuse these titles: {json.dumps(used[-20:], ensure_ascii=False)}. "
                      "Title: short, simple, curiosity creating Urdu title. "
                      "Reply ONLY with JSON: "
                      '{"title": "...", "look": "...", "scenes": [{"text": "...", "image": "..."}]}')
            body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                               "generationConfig": {"responseMimeType": "application/json",
                                                    "temperature": 1.0}}).encode()
            req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
            data = json.load(urllib.request.urlopen(req, timeout=120))
            obj = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
            scenes = [(s["text"].strip(), (s.get("image") or theme).strip()) for s in obj["scenes"]]
            title = (obj.get("title") or "").strip()
            look = (obj.get("look") or theme).strip()
            if title and title not in used and len(scenes) >= 6:
                print("Story from Gemini:", model, "| narrator:", GENDER, "| scenes:", len(scenes))
                return title, look, scenes
            print("Gemini attempt", attempt + 1, "gave unusable story")
        except urllib.error.HTTPError as e:
            print("Gemini attempt", attempt + 1, "failed:", model, "HTTP", e.code)
            if e.code == 404:
                continue
        except Exception as e:
            print("Gemini attempt", attempt + 1, "failed:", model, e)
        time.sleep(20)
    raise SystemExit("Gemini failed 6 times. No video uploaded (to avoid repeat).")


def make_image(prompt, look, path, seed):
    full = f"{prompt}. {look}. {STYLE}"
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(full[:900]) +
           f"?width=1080&height=1920&nologo=true&model=flux&seed={seed}")
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=150).read()
            if len(data) > 20000 and data[:2] in (b"\xff\xd8", b"\x89P"):
                with open(path, "wb") as fh:
                    fh.write(data)
                return True
            print("image attempt", attempt + 1, "bad data")
        except Exception as e:
            print("image attempt", attempt + 1, "failed:", e)
        time.sleep(10)
    return False


async def tts(text, path):
    await edge_tts.Communicate(text, VOICE, rate=VOICE_RATE, pitch=VOICE_PITCH).save(path)


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def make_scene_clip(img, audio, seconds, out, i):
    n = int(seconds * FPS) + 2
    shake_x = "9*sin(on/6)"
    shake_y = "9*cos(on/8)"
    cy = f"ih/2-(ih/zoom/2)+{shake_y}"
    mode = i % 4
    if mode == 0:    # slow zoom in
        zp = f"z='1.10+0.25*on/{n}':x='iw/2-(iw/zoom/2)+{shake_x}':y='{cy}'"
    elif mode == 1:  # slow zoom out
        zp = f"z='1.35-0.25*on/{n}':x='iw/2-(iw/zoom/2)+{shake_x}':y='{cy}'"
    elif mode == 2:  # pan left to right
        zp = f"z=1.25:x='(iw-iw/zoom)*on/{n}+{shake_x}':y='{cy}'"
    else:            # pan right to left
        zp = f"z=1.25:x='(iw-iw/zoom)*(1-on/{n})+{shake_x}':y='{cy}'"
    flicker = ("eq=brightness='-0.08+if(gt(sin(t*3.1)*sin(t*7.3),0.88),0.14,0)':"
               "contrast=1.12:saturation=0.7:eval=frame")
    fade_out_start = max(seconds - 0.3, 0)
    vf = (f"scale=2160:3840,setsar=1,zoompan={zp}:d={n}:s=1080x1920:fps={FPS},"
          f"{flicker},{GRADE},fade=t=in:d=0.3,fade=t=out:st={fade_out_start:.2f}:d=0.3")
    subprocess.check_call(["ffmpeg", "-y", "-i", img, "-i", audio,
                           "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", VOICE_AF,
                           "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                           "-c:a", "aac", "-ar", "44100", "-ac", "2", "-r", str(FPS), out])


def add_ambience(src, out):
    total = duration(src)
    t = f"{total + 1:.2f}"
    fc = ("[1]lowpass=f=350,volume=0.10[wind];"
          "[2]tremolo=f=0.12:d=0.8,volume=0.55[d1];"
          "[3]tremolo=f=0.25:d=0.9,volume=0.30[d2];"
          "[4]tremolo=f=0.10:d=0.6,volume=0.035[p1];"
          "[5]tremolo=f=0.10:d=0.6,volume=0.03[p2];"
          "[wind][d1][d2][p1][p2]amix=inputs=5:normalize=0,volume=0.15[bed];"
          "[6]tremolo=f=1.2:d=1,volume=0.12[beat];"
          "[7]afade=t=out:st=0.2:d=1.8,volume=1.6[boom];"
          f"[bed][beat][boom]amix=inputs=3:normalize=0,afade=t=in:d=1,"
          f"afade=t=out:st={max(total - 3, 0):.2f}:d=3[amb];"
          "[0:a][amb]amix=inputs=2:duration=first:normalize=0[a]")
    subprocess.check_call([
        "ffmpeg", "-y", "-i", src,
        "-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=0.6:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=55:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=82:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=220:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=233:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=50:duration={t}",
        "-f", "lavfi", "-i", "sine=frequency=38:duration=2.2",
        "-filter_complex", fc, "-map", "0:v:0", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", out])


def upload(path, title):
    refresh = os.environ["YT_REFRESH_TOKEN"]
    cid = os.environ["YT_CLIENT_ID"]
    csecret = os.environ["YT_CLIENT_SECRET"]
    token_url = "https://oauth2.googleapis.com/token"
    scope_url = "https://www.googleapis.com/auth/youtube.upload"
    creds = Credentials(None,
                        refresh_token=refresh,
                        token_uri=token_url,
                        client_id=cid,
                        client_secret=csecret,
                        scopes=[scope_url])
    yt = build("youtube", "v3", credentials=creds)
    desc = "ڈراؤنی کہانی (فرضی کہانی) #Shorts #horror #urdu #scary #ڈراؤنی_کہانی"
    body = {"snippet": {"title": f"{title} #Shorts"[:100],
                        "description": desc,
                        "tags": ["horror", "urdu horror", "scary", "shorts", "horror story"],
                        "categoryId": "24"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    media = MediaFileUpload(path, mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print("Uploaded: https://youtube.com/shorts/" + resp["id"])


if __name__ == "__main__":
    gkey = os.environ.get("GEMINI_API_KEY")
    if not gkey:
        raise SystemExit("GEMINI_API_KEY missing")
    title, look, scenes = get_story(gkey)
    print("Title:", title)
    clips, prev = [], None
    base_seed = random.randint(1, 100000)
    for i, (text, image_prompt) in enumerate(scenes):
        asyncio.run(tts(text, f"a{i}.mp3"))
        length = duration(f"a{i}.mp3") + 0.5
        img = f"img{i}.jpg"
        if not make_image(image_prompt, look, img, base_seed + i):
            if prev is None:
                raise SystemExit("Image generation failed for first scene. Nothing uploaded.")
            print("Reusing previous image for scene", i)
            shutil.copy(prev, img)
        prev = img
        make_scene_clip(img, f"a{i}.mp3", length, f"s{i}.mp4", i)
        clips.append(f"s{i}.mp4")
        time.sleep(3)
    with open("list.txt", "w") as f:
        f.write("".join(f"file '{c}'\n" for c in clips))
    subprocess.check_call(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt",
                           "-c", "copy", "full.mp4"])
    add_ambience("full.mp4", "short.mp4")
    upload("short.mp4", title)
    save_used(title)
