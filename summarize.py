#!/usr/bin/env python3
"""Résumés IA (Gemini ou Claude, selon la clé enregistrée dans GitHub) + mémoire de la semaine.

Usage : python3 -I summarize.py docs/news.json docs/week.json
Sans jeton ou si l'IA ne répond pas, la page garde les chapeaux des articles.
"""
import json, os, re, sys, time, unicodedata, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

NOW = datetime.now(timezone.utc)
GEMINI_MODELS = ["gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-flash-lite-latest"]
CLAUDE_MODEL = "claude-haiku-5-5"
MAX_NEW = 8  # sujets résumés par passage, pour rester dans le quota gratuit

def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))

def toks(t):
    return {w for w in re.findall(r"[a-z0-9]{4,}", norm(t))}

def post(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=150) as r:
        return json.loads(r.read().decode("utf-8"))

def as_json(txt):
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip()).strip()
    return json.loads(txt)

def ask(prompt):
    """Gemini (GEMINI_API_KEY) ou Claude (ANTHROPIC_API_KEY), selon la clé enregistrée dans GitHub."""
    gk, ak = os.environ.get("GEMINI_API_KEY"), os.environ.get("ANTHROPIC_API_KEY")
    try:
        if ak:
            out = post("https://api.anthropic.com/v1/messages",
                       {"model": CLAUDE_MODEL, "max_tokens": 4000, "system": SYSTEM,
                        "messages": [{"role": "user", "content": prompt}]},
                       {"x-api-key": ak, "anthropic-version": "2023-06-01"})
            return as_json("".join(b.get("text", "") for b in out["content"]))
        if gk:
            for m in GEMINI_MODELS:
                try:
                    out = post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                               {"systemInstruction": {"parts": [{"text": SYSTEM}]},
                                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                                "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}},
                               {"x-goog-api-key": gk})
                    return as_json(out["candidates"][0]["content"]["parts"][0]["text"])
                except urllib.error.HTTPError as e:
                    print("IA", m, "HTTP", e.code, e.read()[:200], file=sys.stderr)
                    if e.code in (429, 503):
                        time.sleep(10)
                except Exception as e:
                    print("IA", m, "échec :", str(e)[:200], file=sys.stderr)
    except urllib.error.HTTPError as e:
        print("IA HTTP", e.code, e.read()[:200], file=sys.stderr)
    except Exception as e:
        print("IA échec :", str(e)[:200], file=sys.stderr)
    return None

SYSTEM = """Tu es le rédacteur en chef d'une revue de presse en français pour un lecteur belge.
Pour chaque sujet, tu reçois les titres et chapeaux de plusieurs articles. Réponds en JSON.
- "essentiel" : 2 phrases maximum, ce qui vient de se passer, uniquement d'après les articles fournis. N'invente aucun chiffre, nom ou fait.
- "contexte" : 2 à 3 phrases pour situer le sujet : d'où ça vient, quels sont les enjeux, où on en est. Reste général et prudent : n'affirme pas de chiffres ou de dates récents qui ne figurent pas dans les articles.
Style clair, neutre, phrases courtes, en français même si les articles sont en anglais."""

def main():
    news_p, week_p = sys.argv[1], sys.argv[2]
    news = json.load(open(news_p, encoding="utf-8"))
    try:
        week = json.load(open(week_p, encoding="utf-8"))
    except Exception:
        week = {"items": [], "ai": {}}
    cache = week.get("ai", {})
    cl = {c["id"]: c for c in news["clusters"]}

    # sujets à résumer : la sélection du jour puis les plus importants
    wanted = list(news["brief"]) + [c["id"] for c in news["clusters"][:20] if c["id"] not in news["brief"]]
    todo = [i for i in wanted if i not in cache][:MAX_NEW]
    if todo:
        parts = []
        for i in todo:
            c = cl[i]
            arts = [f'- {c["source"]} : {c["title"]}. {c["desc"][:300]}'] + \
                   [f'- {o["source"]} : {o["title"]}' for o in c["others"][:5]]
            parts.append(f'SUJET {i}\n' + "\n".join(arts))
        prompt = ('Rédige "essentiel" et "contexte" pour chaque sujet. Réponds exactement sous la forme '
                  '{"sujets": {"<id>": {"essentiel": "...", "contexte": "..."}}}.\n\n' + "\n\n".join(parts))
        res = ask(prompt)
        if res:
            for i, v in (res.get("sujets") or {}).items():
                if i in cl and isinstance(v, dict) and v.get("essentiel"):
                    cache[i] = {"essentiel": str(v["essentiel"])[:500], "contexte": str(v.get("contexte", ""))[:700],
                                "t": NOW.isoformat()}
            print("IA : résumés", len([i for i in todo if i in cache]), "/", len(todo), file=sys.stderr)

    news["ai"] = {i: {"essentiel": cache[i]["essentiel"], "contexte": cache[i]["contexte"]} for i in cl if i in cache}

    # mémoire de la semaine : les 12 sujets les plus importants de chaque passage
    items = {w["id"]: w for w in week.get("items", [])}
    for c in news["clusters"][:12]:
        if NOW - datetime.fromisoformat(c["latest"]) > timedelta(hours=24):
            continue
        t = toks(c["title"])
        dup = next((w for w in items.values() if w["id"] != c["id"] and w["day"] == c["date"][:10]
                    and len(t & set(w["tok"])) >= max(3, 0.5 * min(len(t), len(w["tok"])))), None)
        key = dup["id"] if dup else c["id"]
        old = items.get(key, {})
        if old and old.get("score", 0) >= c["score"] and old.get("nsrc", 0) >= len(c["sources"]):
            continue
        items[key] = {"id": key, "cid": c["id"], "title": c["title"], "link": c["link"], "img": c.get("img", ""),
                      "topic": c["topic"], "source": c["source"], "nsrc": len(c["sources"]), "date": c["date"],
                      "day": c["date"][:10], "score": max(c["score"], old.get("score", 0)), "tok": sorted(t)}
        if c["id"] in cache:
            items[key]["ai"] = cache[c["id"]]["essentiel"]
    cut = (NOW - timedelta(days=7)).isoformat()
    kept = sorted((w for w in items.values() if w["date"] >= cut), key=lambda w: -w["score"])[:250]
    live = {w["cid"] for w in kept} | set(cl)
    week = {"updated": NOW.isoformat(), "items": kept,
            "ai": {k: v for k, v in cache.items() if k in live or v.get("t", "") >= cut}}
    json.dump(week, open(week_p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    news["week"] = [{k: v for k, v in w.items() if k != "tok"} for w in kept]
    json.dump(news, open(news_p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("semaine :", len(kept), "sujets", file=sys.stderr)

if __name__ == "__main__":
    main()
