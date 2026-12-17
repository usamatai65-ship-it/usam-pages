THEMES = ["empty hospital", "abandoned school", "old well", "graveyard", "mirror",
          "midnight train", "old doll", "village at night", "elevator", "basement",
          "rainy night road", "old wedding house", "abandoned factory", "dark river",
          "old radio", "empty bus stop"]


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
