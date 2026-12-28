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
CAPTION_FONT = "Noto Nastaliq Urdu"
LAST_SCENE = 5  # get_story ke scenes ke hisaab se update hota hai
VOICE_AF = ("highpass=f=70,equalizer=f=150:width_type=h:width=150:g=3,"
            "acompressor=threshold=-18dB:ratio=3,volume=1.5,apad")
GRADE = "noise=alls=8:allf=t,vignette=PI/3.5,format=yuv420p"
BASE_STYLE = ("terrifying horror movie still, pitch black night, single weak light source, deep shadows, "
              "a tall thin shadow figure barely visible in the background, unsettling, film grain, "
              "vertical composition, no daylight, no bright colours, no gore, no text, no watermark, "
              "no close-up faces")

# Har video ka apna visual style (image prompt text, ffmpeg colour filter)
VISUALS = [
    ("grainy found footage look, very dark, muted colours, handheld camera",
     "gblur=sigma=0.8,eq=saturation=0.35"),
    ("security camera night vision, black and white, wide angle, high angle view",
     "hue=s=0"),
    ("old flash photograph at night, faded dark colours, snapshot look",
     "eq=saturation=0.4"),
    ("cinematic near black scene, cold dim blue light, volumetric fog, photorealistic",
     "eq=saturation=0.45,colorbalance=bs=0.06"),
    ("analog horror, desaturated, liminal empty space, dim cold light",
     "eq=saturation=0.2"),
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
    "VILLAGE INCIDENT: a believable incident in a Pakistani village told like a real experience: a night at the "
    "tubewell, fields or old banyan tree, where an elder had warned the narrator about one specific thing.",
    "NIGHT DRIVER: a rickshaw, truck or ride-hailing driver gets a passenger late at night on an ordinary road "
    "and notices one impossible detail.",
    "NIGHT SHIFT INCIDENT: a guard, nurse or petrol pump worker describes one night at work, step by step "
    "with exact times, like telling a real incident to a friend.",
    "NEIGHBOUR: something is wrong with a neighbour's house in the mohalla; small everyday clues slowly "
    "show that the person the narrator spoke to could not have been there.",
]
# phone call / voice note wali kahaniyan channel par sab se zyada chali hain: inhein 3 guna zyada chuno
FORMAT_WEIGHTS = [3 if f.startswith(("PHONE CALL", "VOICE NOTE")) else 1 for f in FORMATS]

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
    models = [os.environ.get("GEMINI_MODEL")] + names[:8] + ["gemini-flash-latest", "gemini-flash-lite-latest"]
    return list(dict.fromkeys(m for m in models if m))


def judge_story(key, model, title, scenes):
    """Doosra AI: kahani ko 10 mein se number deta hai."""
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        prompt = ("You are a strict viewer of Urdu horror Shorts. Score this story from 1 to 10 for: scary hook, "
                  "easy to follow, surprising twist. Reply ONLY with JSON {\"score\": number}.\n"
                  + json.dumps({"title": title, "scenes": [t for t, _ in scenes]}, ensure_ascii=False))
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                           "generationConfig": {"responseMimeType": "application/json",
                                                "temperature": 0.2}}).encode()
        req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
        data = json.load(urllib.request.urlopen(req, timeout=90))
        return float(json.loads(data["candidates"][0]["content"]["parts"][0]["text"])["score"])
    except Exception as e:
        print("Judge failed (kahani pass):", e)
        return 10.0


def get_story(key):
    used = load_used()
    models = pick_models(key)
    print("Models to try:", models)
    narrator = PERSONA_DESC
    for attempt in range(15):
        if not models:
            break
        model = models[attempt % len(models)]
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            theme = random.choice(THEMES)
            fmt = random.choices(FORMATS, weights=FORMAT_WEIGHTS)[0]
            prompt = ("Write an original horror story in URDU (Urdu script) for a YouTube Short of about "
                      "25 to 35 seconds when narrated (short and tight, no filler). "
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
                      "Never use real people, real crimes or real tragedies; all names and incidents are invented. "
                      "Slow realistic dread, small strange things that grow. No cartoon ghosts, no woman in white, "
                      "no cheap jump scares, no gore. "
                      "The ending is a chilling unresolved detail. "
                      f"The narrator is a {narrator}, so use correct Urdu grammar for that gender "
                      "(main gaya or main gayi, mera or meri). "
                      f"The story is set around: {theme}. "
                      "Split it into exactly 6 scenes. For each scene give: "
                      "'text' = Urdu narration (scene 1: hook as above; other scenes: 1 or 2 short simple sentences, "
                      "10 to 15 words; the last scene ends with a very short question to the viewer, "
                      "asking what they would do); "
                      "'image' = an English image prompt (15 to 30 words) describing exactly what is visible in that "
                      "scene: place, objects, lighting, mood. The image of scene 1 is also the video thumbnail, so it must be "
                      "the single most terrifying image built around the main object or place of THIS story "
                      "(phone, mirror, well, window, car and so on), with something unnatural about it; "
                      "do NOT use a corridor or hallway unless the story is set in one, strong contrast, deep shadows, dread. "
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
            data = json.load(urllib.request.urlopen(req, timeout=180))
            obj = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
            scenes = [(s["text"].strip(), (s.get("image") or theme).strip()) for s in obj["scenes"]]
            title = (obj.get("title") or "").strip()
            look = (obj.get("look") or theme).strip()
            if title and title not in used and len(scenes) >= 6:
                score = judge_story(key, model, title, scenes)
                print("AI judge score:", score)
                if score < 7 and attempt < 4:  # kamzor kahani: nayi likhwao
                    time.sleep(10)
                    continue
                print("Story from Gemini:", model, "| narrator:", PERSONA, "|", VOICE, "| scenes:", len(scenes))
                print("Format:", fmt.split(":")[0], "| visual:", VISUAL_TEXT.split(",")[0])
                return title, look, scenes
            print("Gemini attempt", attempt + 1, "gave unusable story")
        except urllib.error.HTTPError as e:
            print("Gemini attempt", attempt + 1, "failed:", model, "HTTP", e.code)
            if e.code == 404:  # yeh model band hai: list se nikaal do
                models.remove(model)
                continue
        except Exception as e:
            print("Gemini attempt", attempt + 1, "failed:", model, e)
        time.sleep(min(20 + attempt * 10, 90))  # server busy ho to har baar zyada intezar
    raise SystemExit("Gemini failed (server busy ya limit). No video uploaded (to avoid repeat).")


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
# Stock photos kahani se match nahi karti; sirf ALLOW_STOCK=1 par chalein
if os.environ.get("ALLOW_STOCK") != "1":
    PROVIDERS = PROVIDERS[:3]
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
    for attempt in range(4):  # edge-tts kabhi kabhi fail hota hai
        try:
            await edge_tts.Communicate(text, VOICE, rate=VOICE_RATE, pitch=VOICE_PITCH).save(path)
            return
        except Exception as e:
            print("Voice attempt", attempt + 1, "failed:", e)
            await asyncio.sleep(10)
    raise SystemExit("Voice nahi bani. Video upload nahi ki.")


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def _ass_time(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def make_captions(text, seconds, path):
    """4-4 lafz ke captions, awaaz ki lambai ke hisaab se."""
    words = text.replace("{", "").replace("}", "").replace("\\", "").split()
    chunks = [" ".join(words[j:j + 4]) for j in range(0, len(words), 4)]
    total = sum(len(c) for c in chunks) or 1
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: U,{CAPTION_FONT},130,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,"
        "100,100,0,0,1,6,2,2,90,90,480,-1", "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    start = 0.0
    for c in chunks:
        end = start + max(seconds - 0.5, 0.5) * len(c) / total
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},U,,0,0,0,,{c}")
        start = end
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _has_font():
    try:
        return CAPTION_FONT in subprocess.check_output(["fc-list"]).decode("utf-8", "ignore")
    except OSError:
        return False


def check_font():
    """Font na ho to GitHub runner par khud install karo (.yml badalne ki zaroorat nahi)."""
    if _has_font():
        return
    print("Urdu font install ho raha hai...")
    for cmd in (["sudo", "apt-get", "update"], ["sudo", "apt-get", "install", "-y", "fonts-noto-core"]):
        try:
            subprocess.call(cmd)
        except OSError as e:
            print("Install command failed:", e)
    if not _has_font():
        raise SystemExit("Urdu font install nahi hua. Video upload nahi ki.")


def make_scene_clip(img, audio, seconds, out, i, ghost=None):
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
    mid = seconds * 0.6
    # tube light jaisi flicker + beech mein pal bhar ka andhera
    flicker = (f"eq=brightness='if(between(t,{mid:.2f},{mid + 0.12:.2f}),-0.6,"
               "-0.05+if(gt(sin(t*3.1)*sin(t*7.3),0.80),0.16,0))':"
               "contrast=1.25:saturation=0.55:eval=frame")
    # shuru mein aur andhere ke baad TV jaisa glitch
    glitch = (f"rgbashift=rh=18:bh=-18:enable='lt(t,0.3)+between(t,{mid + 0.12:.2f},{mid + 0.4:.2f})'")
    if i == LAST_SCENE:  # twist par laal negative flash
        glitch += (f",negate=enable='between(t,{mid + 0.12:.2f},{mid + 0.2:.2f})',"
                   f"colorbalance=rs=0.5:rm=0.4:enable='gte(t,{mid:.2f})'")
    fade_out_start = max(seconds - 0.3, 0)
    # hook aur twist par achanak jhatka zoom
    if i in (0, LAST_SCENE):
        zp = zp.replace("z='", "z='if(lt(on,9),0.35*(1-on/9),0)+", 1) if "z='" in zp else \
            zp.replace("z=1.25", "z='1.25+if(lt(on,9),0.35*(1-on/9),0)'", 1)
    vf = (f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,setsar=1,"
          f"zoompan={zp}:d={n}:s=1080x1920:fps={FPS},"
          f"{flicker},{VISUAL_FX},{glitch},{GRADE},ass=c{i}.ass,fade=t=in:d=0.3,fade=t=out:st={fade_out_start:.2f}:d=0.3")
    if i == 0:  # pehla frame kaala na ho
        vf = vf.replace("fade=t=in:d=0.3,", "")
    inputs, video = ["-i", img, "-i", audio], ["-map", "0:v:0", "-vf", vf]
    if ghost:  # andhere ke baad doosri AI tasveer: achanak koi nazar aata hai
        head, tail = vf.split(f":fps={FPS},", 1)
        head += f":fps={FPS}"
        graph = (f"[0:v]{head}[a];[2:v]{head}[b];"
                 f"[a][b]overlay=enable='gte(t,{mid + 0.06:.2f})',{tail}[v]")
        inputs += ["-i", ghost]
        video = ["-filter_complex", graph, "-map", "[v]"]
    subprocess.check_call(["ffmpeg", "-y", *inputs, *video, "-map", "1:a:0", "-af", VOICE_AF,
                           "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                           "-c:a", "aac", "-ar", "44100", "-ac", "2", "-r", str(FPS), out])


# apni banayi hui darawni dhunein (music box jaisi), har video mein koi aik
TUNES = [(659, 622, 659, 494, 523, 440, 415, 440),
         (587, 554, 587, 440, 466, 440, 349, 330),
         (784, 622, 587, 622, 523, 494, 392, 370)]


def tune_source(seconds):
    notes = random.choice(TUNES)
    freq = str(notes[-1])
    for k in range(len(notes) - 2, -1, -1):
        freq = f"if(lt(mod(t,7.2),{(k + 1) * 0.9:.1f}),{notes[k]},{freq})"
    wave = f"(sin(2*PI*t*({freq}))+0.35*sin(2*PI*t*2.01*({freq})))*exp(-3.5*mod(t,0.9))"
    return f"aevalsrc='{wave}':s=44100:d={seconds:.2f}"


def add_ambience(src, out, sting_at):
    total = duration(src)
    t = f"{total + 1:.2f}"
    ms = int(sting_at * 1000)
    # repo mein horror.mp3 rakhein to wohi chalegi, warna apni dhun
    if os.path.exists("horror.mp3"):
        music = ["-stream_loop", "-1", "-i", "horror.mp3"]
        music_fx = "volume=0.18"
    else:
        music = ["-f", "lavfi", "-i", tune_source(total + 1)]
        music_fx = "volume=0.07,aecho=0.8:0.7:180|360:0.45|0.3"
    fc = ("[1]lowpass=f=350,volume=0.10[wind];"
          "[2]tremolo=f=0.12:d=0.8,volume=0.55[d1];"
          "[3]tremolo=f=0.25:d=0.9,volume=0.30[d2];"
          "[wind][d1][d2]amix=inputs=3:normalize=0,volume=0.15[bed];"
          "[4]tremolo=f=1.2:d=1,volume=0.12[beat];"
          f"[5]{music_fx}[tune];"
          # twist par dhamake ki jagah aahista se uthti hui cheekhti sur
          "[6][7]amix=inputs=2:normalize=0,vibrato=f=6:d=0.4,afade=t=in:d=0.9,afade=t=out:st=1.2:d=0.8,"
          f"volume=0.35,adelay={max(ms - 600, 0)}|{max(ms - 600, 0)}[rise];"
          "[bed][beat][tune][rise]amix=inputs=4:duration=longest:normalize=0,afade=t=in:d=0.3,"
          f"afade=t=out:st={max(total - 2, 0):.2f}:d=2[amb];"
          "[0:a][amb]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
    subprocess.check_call([
        "ffmpeg", "-y", "-i", src,
        "-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=0.6:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=55:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=82:duration={t}",
        "-f", "lavfi", "-i", f"sine=frequency=50:duration={t}",
        *music,
        "-f", "lavfi", "-i", "sine=frequency=932:duration=2",
        "-f", "lavfi", "-i", "sine=frequency=988:duration=2",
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
        print("WARNING: no AI image key set (HF_TOKEN / CF_API_TOKEN). Stock photos sirf ALLOW_STOCK=1 par chalengi.")
    check_font()
    title, look, scenes = get_story(gkey)
    print("Title:", title)
    LAST_SCENE = len(scenes) - 1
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
        make_captions(text, length, f"c{i}.ass")
        ghost = None
        if i in (0, len(scenes) - 1):  # sirf hook aur twist, taake free limit bache
            ghost_prompt = (image_prompt + ", the same place, but now a tall dark figure with two faint pale eyes "
                            "stands very close to the camera")
            if make_image(ghost_prompt, look, f"ghost{i}.jpg", base_seed + i):
                ghost = f"ghost{i}.jpg"
        make_scene_clip(img, f"a{i}.mp3", length, f"s{i}.mp4", i, ghost)
        clips.append(f"s{i}.mp4")
        time.sleep(3)
    with open("list.txt", "w") as f:
        f.write("".join(f"file '{c}'\n" for c in clips))
    subprocess.check_call(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt",
                           "-c", "copy", "full.mp4"])
    # twist wala dhamaka aakhri scene ke andhere ke saath
    last = duration(clips[-1])
    add_ambience("full.mp4", "short.mp4", duration("full.mp4") - last + last * 0.6 + 0.12)
    try:
        make_thumb("img0.jpg", "thumb.jpg")
        thumb = "thumb.jpg"
    except Exception as e:
        print("Thumb creation failed:", e)
        thumb = None
    upload("short.mp4", title, thumb)
    save_used(title)
