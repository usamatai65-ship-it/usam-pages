import asyncio, base64, json, os, random, shutil, subprocess, time, urllib.error, urllib.parse, urllib.request

import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# persona: (edge-tts voice, pitch, rate, grammar gender, kahani sunane wale ka tarif)
PERSONAS = {
    "man": ("ur-PK-AsadNeural", "-8Hz", "-5%", "male",
            "grown man in his 30s or 40s"),
    "woman": ("ur-PK-UzmaNeural", "-2Hz", "-5%", "female",
              "grown woman in her 30s or 40s"),
    "young_man": ("ur-IN-SalmanNeural", "+6Hz", "+0%", "male",
                  "young man of about 20 to 24, a student or first-job worker"),
    "young_girl": ("ur-IN-GulNeural", "+4Hz", "+0%", "female",
                   "young woman of about 18 to 22, a college student"),
    "boy": ("ur-IN-SalmanNeural", "+28Hz", "+6%", "male",
            "boy of about 10 to 12 telling what he saw, using very simple childlike words"),
    "child": ("ur-IN-GulNeural", "+40Hz", "+6%", "female",
              "girl of about 9 to 11 telling what she saw, using very simple childlike words"),
}
PERSONA = os.environ.get("NARRATOR")
if PERSONA not in PERSONAS:  # random, ya galat naam
    PERSONA = random.choice(list(PERSONAS))
VOICE, VOICE_PITCH, VOICE_RATE, GENDER, PERSONA_DESC = PERSONAS[PERSONA]
PRIVACY = os.environ.get("PRIVACY") or "public"
FPS = 30
VOICE_AF = ("highpass=f=70,equalizer=f=150:width_type=h:width=150:g=3,"
            "acompressor=threshold=-18dB:ratio=3,volume=1.5,apad")
GRADE = "noise=alls=8:allf=t,vignette=PI/3.5,format=yuv420p"
BASE_STYLE = ("dark horror, low light, heavy shadows, film grain, moody, vertical composition, "
              "no text, no watermark, no close-up faces")

# Har video ka apna visual style (image prompt text, ffmpeg colour filter)
VISUALS = [
    ("grainy found footage VHS look, tracking noise, washed out colours, handheld camera",
     "gblur=sigma=0.8,eq=saturation=0.6,colorbalance=rs=0.06:bs=-0.06"),
    ("CCTV security camera night vision, green tint, wide angle, high angle view",
     "hue=s=0,colorbalance=gs=0.30:gm=0.30"),
    ("old 1990s flash photograph, faded colours, harsh flash, snapshot look",
     "colorbalance=rs=0.08:bs=-0.08,eq=saturation=0.75"),
    ("cinematic dark teal and orange grading, volumetric fog, photorealistic",
     "colorbalance=bs=0.10:rs=-0.05"),
    ("analog horror, desaturated, liminal empty space, cold fluorescent light",
     "eq=saturation=0.35"),
]
VISUAL_TEXT, VISUAL_FX = random.choice(VISUALS)

# Har video ka alag story format (yehi "alag level" ka asli raaz hai)
FORMATS = [
    "RULES STORY: the narrator was given a list of simple rules for a place (night duty, rented flat, "
    "hostel, old house). Each scene reveals one rule and what happened when it was broken or kept.",
    "VOICE NOTE: the narrator got a WhatsApp voice note from a number that cannot exist "
    "(a dead relative or his own number). Each scene is what the voice said or what happened after playing it.",
    "CCTV: the narrator works night duty and watches CCTV or a baby monitor or a dashcam. "
    "He slowly notices something on the screen that should not be there.",
    "SECOND HAND ITEM: the narrator bought a used phone, mirror, cupboard or camera online (OLX). "
    "Strange things begin that connect to its old owner.",
    "PHONE CALL AT 3 AM: someone calls with a familiar voice and asks for a small strange favour. "
    "The caller is not who they say.",
    "FAMILY SECRET: during a wedding or a visit to a relative's house, the narrator finds a locked room, "
    "a photo or a habit of the family that nobody explains.",
    "LOOP: the narrator keeps living the same night again and again with one small thing changing each time.",
]

THEMES = ["empty hospital night duty", "abandoned school", "old well in village", "graveyard near home",
          "mirror in old house", "midnight train station", "old doll found in attic",
          "village at night", "building elevator at 3 am", "basement store room",
          "rainy night highway", "relative's old house", "closed factory night shift",
          "river bank at night", "old radio", "empty bus stop at night", "locked room upstairs",
          "old photograph", "hostel room", "rooftop at night", "newly rented flat",
          "wedding house at night", "load shedding night", "university hostel corridor",
          "petrol pump at 4 am", "old cinema hall", "mosque at fajr time with nobody inside"]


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
    narrator = PERSONA_DESC
    for attempt in range(6):
        model = models[attempt % len(models)]
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            theme = random.choice(THEMES)
            fmt = random.choice(FORMATS)
            prompt = ("Write an original horror story in URDU (Urdu script) for a YouTube Short of about "
                      "45 to 60 seconds when narrated (short and tight, no filler). "
                      f"STORY FORMAT (follow it): {fmt} "
                      "HOOK RULE (very important): scene 1 must be a shocking hook of only 1 or 2 very short "
                      "sentences (12 to 20 words) that shows the scariest or strangest moment of the story, "
                      "so the viewer must keep listening to know what happened. Then the story continues from the beginning. "
                      "TWIST RULE: the last scene must reveal one small chilling detail that changes the meaning of "
                      "the hook in scene 1, so the viewer wants to watch the Short again. Do not explain the ghost. "
                      "QUALITY RULES (very important): the story must be about ONE very specific, unusual, "
                      "concrete thing (an exact object, an exact sentence someone said, an exact number or time), "
                      "not a generic haunted place. Give the narrator one simple name and one clear reason to be there. "
                      "Every scene must raise the fear or reveal one NEW strange fact, no scene may repeat the previous one. "
                      "Make the viewer ask a question in their mind in scene 1 and answer it only in the last scene. "
                      "Use at least two small real details that feel true (a brand of tea, a number plate ending, "
                      "a sound of a specific thing). Avoid clichés: no 'saaya', no 'ajeeb si awaaz aayi', "
                      "no 'mere dil ki dhadkan tez ho gayi'. "
                      "LANGUAGE RULE: write in very simple, plain, everyday spoken Urdu, "
                      "exactly how people talk at home in Pakistan, like a friend telling a story on the phone. "
                      "Use only easy common words a 10 year old understands. Short sentences, maximum 10 words each. "
                      "Never use literary, poetic, Persian or Arabic heavy words. "
                      "Common English words (phone, light, room, door, mirror, camera, voice note) are fine. "
                      "STYLE: it must feel like a REAL experience told in first person (main ne...), "
                      "as if it truly happened in Pakistan. Believable details: a real sounding city or mohalla, "
                      "time of night, ordinary objects, a friend or relative by simple name. "
                      "Slow realistic dread, small strange things that grow. No cartoon ghosts, no woman in white, "
                      "no cheap jump scares, no gore. "
                      "The ending is a chilling unresolved detail. "
                      f"The narrator is a {narrator}, so use correct Urdu grammar for that gender "
                      "(main gaya or main gayi, mera or meri). "
                      f"The story is set around: {theme}. "
                      "Split it into exactly 8 scenes. For each scene give: "
                      "'text' = Urdu narration (scene 1: hook as above; other scenes: 2 or 3 short simple sentences, "
                      "18 to 26 words); "
                      "'image' = an English image prompt (15 to 30 words) describing exactly what is visible in that "
                      "scene: place, objects, lighting, mood. The image of scene 1 is also the video thumbnail, so it must be "
                      "the single most terrifying image: a dark doorway or corridor with a tall black silhouette standing "
                      "far away, or an unnatural shape in the dark, strong contrast, deep shadows, dread. "
                      "Show objects, places or people only from behind or as "
                      "silhouettes, never clear faces. The image must match the narration of that scene. "
                      "Also give 'look': one English sentence describing the shared visual look of the whole story "
                      "(location type, colours, time of night) so all images feel like one story. "
                      f"Do NOT reuse these titles: {json.dumps(used[-20:], ensure_ascii=False)}. "
                      "Title: 4 to 8 Urdu words that create a strong question or fear, using the single most "
                      "disturbing specific detail of the story (example style: a number, a time, a strange order), "
                      "never a generic title like 'ek darawni raat'. "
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
                print("Story from Gemini:", model, "| narrator:", PERSONA, "|", VOICE, "| scenes:", len(scenes))
                print("Format:", fmt.split(":")[0], "| visual:", VISUAL_TEXT.split(",")[0])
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


# ---------------- IMAGE PROVIDERS (ek fail ho to agla try hota hai) ----------------

def _save_image(data, path):
    if len(data) > 20000 and data[:2] in (b"\xff\xd8", b"\x89P"):
        with open(path, "wb") as fh:
            fh.write(data)
        return True
    return False


def _try_hf(full, path, seed):
    token = os.environ.get("HF_TOKEN")
    if not token:
        return None
    model = os.environ.get("HF_IMAGE_MODEL") or "black-forest-labs/FLUX.1-schnell"
    url = f"https://router.huggingface.co/hf-inference/models/{model}"
    body = json.dumps({"inputs": full[:900],
                       "parameters": {"width": 768, "height": 1344, "seed": seed}}).encode()
    req = urllib.request.Request(url, body, {"Authorization": "Bearer " + token,
                                             "Content-Type": "application/json",
                                             "Accept": "image/jpeg"})
    return _save_image(urllib.request.urlopen(req, timeout=150).read(), path)


def _try_cf(full, path, seed):
    acc, token = os.environ.get("CF_ACCOUNT_ID"), os.environ.get("CF_API_TOKEN")
    if not acc or not token:
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    body = json.dumps({"prompt": full[:900], "steps": 6}).encode()
    req = urllib.request.Request(url, body, {"Authorization": "Bearer " + token,
                                             "Content-Type": "application/json"})
    res = json.load(urllib.request.urlopen(req, timeout=150))
    return _save_image(base64.b64decode(res["result"]["image"]), path)


def _try_pollinations(full, path, seed):
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(full[:900]) +
           f"?width=1080&height=1920&nologo=true&model=flux&seed={seed}")
    headers = {"User-Agent": "Mozilla/5.0"}
    if os.environ.get("POLLINATIONS_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["POLLINATIONS_KEY"]
    req = urllib.request.Request(url, headers=headers)
    return _save_image(urllib.request.urlopen(req, timeout=150).read(), path)


STOCK_QUERIES = ["dark foggy night", "abandoned building night", "dark empty corridor",
                 "creepy old house night", "foggy forest night", "empty street night fog",
                 "dark room window moonlight", "abandoned hospital", "old rusty door dark",
                 "misty graveyard night"]


def _download(url, headers=None):
    h = {"User-Agent": "Mozilla/5.0"}
    h.update(headers or {})
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=90).read()


def _try_pixabay(full, path, seed):
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return None
    rnd = random.Random(seed)
    q = urllib.parse.quote(rnd.choice(STOCK_QUERIES))
    url = (f"https://pixabay.com/api/?key={key}&q={q}&image_type=photo"
           "&orientation=vertical&per_page=30&safesearch=true")
    hits = json.loads(_download(url)).get("hits", [])
    if not hits:
        return False
    pic = rnd.choice(hits)
    return _save_image(_download(pic.get("largeImageURL") or pic["webformatURL"]), path)


def _try_pexels(full, path, seed):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    rnd = random.Random(seed)
    q = urllib.parse.quote(rnd.choice(STOCK_QUERIES))
    url = f"https://api.pexels.com/v1/search?query={q}&orientation=portrait&per_page=30"
    photos = json.loads(_download(url, {"Authorization": key})).get("photos", [])
    if not photos:
        return False
    src = rnd.choice(photos)["src"]
    return _save_image(_download(src.get("large2x") or src["large"]), path)


# AI providers pehle, stock photos aakhri backup
PROVIDERS = [("huggingface", _try_hf), ("cloudflare", _try_cf), ("pollinations", _try_pollinations),
             ("pixabay", _try_pixabay), ("pexels", _try_pexels)]
DEAD = set()


def make_image(prompt, look, path, seed):
    full = f"{prompt}. {look}. {VISUAL_TEXT}. {BASE_STYLE}"
    for name, fn in PROVIDERS:
        if name in DEAD:
            continue
        for attempt in range(2):
            try:
                ok = fn(full, path, seed)
                if ok is None:  # is provider ki key set nahi hai
                    DEAD.add(name)
                    break
                if ok:
                    return True
                print(name, "attempt", attempt + 1, "bad data")
            except urllib.error.HTTPError as e:
                print(name, "attempt", attempt + 1, "failed: HTTP", e.code)
                if e.code in (401, 402, 403):  # payment / key masla: dobara try bekaar
                    DEAD.add(name)
                    break
            except Exception as e:
                print(name, "attempt", attempt + 1, "failed:", e)
            time.sleep(8)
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
    vf = (f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,setsar=1,"
          f"zoompan={zp}:d={n}:s=1080x1920:fps={FPS},"
          f"{flicker},{VISUAL_FX},{GRADE},fade=t=in:d=0.3,fade=t=out:st={fade_out_start:.2f}:d=0.3")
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


def make_thumb(src, out):
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
          "eq=contrast=1.3:brightness=-0.10:saturation=0.55,"
          "colorbalance=rs=0.10:bs=-0.08,vignette=PI/3,noise=alls=10:allf=t")
    subprocess.check_call(["ffmpeg", "-y", "-i", src, "-vf", vf, "-frames:v", "1", "-q:v", "3", out])


def upload(path, title, thumb=None):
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
                        "tags": ["horror", "urdu horror", "scary", "shorts", "horror story",
                                 "creepypasta", "pakistan horror"],
                        "categoryId": "24"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    media = MediaFileUpload(path, mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print("Uploaded: https://youtube.com/shorts/" + resp["id"])
    if thumb:
        try:
            yt.thumbnails().set(videoId=resp["id"],
                                media_body=MediaFileUpload(thumb, mimetype="image/jpeg")).execute()
            print("Thumbnail set")
        except Exception as e:
            print("Thumbnail failed (channel may need phone verification):", e)


if __name__ == "__main__":
    gkey = os.environ.get("GEMINI_API_KEY")
    if not gkey:
        raise SystemExit("GEMINI_API_KEY missing")
    if not any(os.environ.get(k) for k in ("HF_TOKEN", "CF_API_TOKEN", "POLLINATIONS_KEY")):
        print("WARNING: no AI image key set (HF_TOKEN / CF_API_TOKEN). Stock photos (Pixabay/Pexels) will be the fallback.")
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
    try:
        make_thumb("img0.jpg", "thumb.jpg")
        thumb = "thumb.jpg"
    except Exception as e:
        print("Thumb creation failed:", e)
        thumb = None
    upload("short.mp4", title, thumb)
    save_used(title)
