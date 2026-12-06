#!/usr/bin/env python3
"""Le Fil : collecte les flux RSS, filtre par sujets, regroupe et classe.

Usage : python3 -I refresh.py [ancien_news.json] > news.json
Bibliothèque standard uniquement. Un flux en panne n'arrête rien.
"""
import json, math, re, sys, unicodedata, html, hashlib
import urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

NOW = datetime.now(timezone.utc)
KEEP_HOURS = 48

def gnews(q):
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": q + " when:1d", "hl": "fr", "gl": "BE", "ceid": "BE:fr"})

# (nom affiché, url, poids de la source, sujet par défaut ou None)
FEEDS = [
    ("Le Monde", "https://www.lemonde.fr/rss/une.xml", 3, None),
    ("Le Monde", "https://www.lemonde.fr/international/rss_full.xml", 3, "monde"),
    ("Le Monde", "https://www.lemonde.fr/politique/rss_full.xml", 3, "france"),
    ("Le Monde", "https://www.lemonde.fr/pixels/rss_full.xml", 3, None),
    ("CNews", "https://www.cnews.fr/rss.xml", 2, None),
    ("7sur7", "https://www.7sur7.be/home/rss.xml", 2, None),
    ("7sur7", "https://www.7sur7.be/belgique/rss.xml", 2, "belgique"),
    ("7sur7", "https://www.7sur7.be/monde/rss.xml", 2, "monde"),
    ("DH", "https://www.dhnet.be/arc/outboundfeeds/rss/?outputType=xml", 2, None),
    ("RTBF", "https://rss.rtbf.be/article/rss/highlight_rtbf_info.xml", 3, None),
    ("VRT NWS", "https://www.vrt.be/vrtnws/fr.rss.articles.xml", 3, "belgique"),
    ("L'Echo", "https://www.lecho.be/rss/actualite.xml", 3, None),
    ("Euronews", "https://fr.euronews.com/rss", 2, "monde"),
    ("La Libre", "https://www.lalibre.be/arc/outboundfeeds/rss/?outputType=xml", 3, None),
    ("Le Vif", "https://www.levif.be/feed/", 2, None),
    ("franceinfo", "https://www.francetvinfo.fr/titres.rss", 3, None),
    ("franceinfo", "https://www.francetvinfo.fr/monde.rss", 3, "monde"),
    ("franceinfo", "https://www.francetvinfo.fr/politique.rss", 3, "france"),
    ("France 24", "https://www.france24.com/fr/rss", 3, None),
    ("RFI", "https://www.rfi.fr/fr/rss", 3, None),
    ("Le Figaro", "https://www.lefigaro.fr/rss/figaro_actualites.xml", 3, None),
    ("Le Figaro", "https://www.lefigaro.fr/rss/figaro_international.xml", 3, "monde"),
    ("Le Figaro", "https://www.lefigaro.fr/rss/figaro_politique.xml", 3, "france"),
    ("BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml", 3, "monde"),
    ("Politico Europe", "https://www.politico.eu/feed/", 3, "monde"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", 2, "monde"),
    ("Zataz", "https://www.zataz.com/feed/", 2, "cyber"),
    ("LeMagIT", "https://www.lemagit.fr/rss/ContentSyndication.xml", 2, "cyber"),
    ("The Record", "https://therecord.media/feed", 3, "cyber"),
    ("Krebs on Security", "https://krebsonsecurity.com/feed/", 3, "cyber"),
    ("Dark Reading", "https://www.darkreading.com/rss.xml", 2, "cyber"),
    ("The Hacker News", "https://feeds.feedburner.com/TheHackersNews", 2, "cyber"),
    ("CERT-FR", "https://www.cert.ssi.gouv.fr/alerte/feed/", 4, "cyber"),
    ("CERT-FR", "https://www.cert.ssi.gouv.fr/actualite/feed/", 3, "cyber"),
    # Google Actualités : des centaines de journaux d'un coup, par sujet
    (None, gnews("cybersécurité OR cyberattaque OR rançongiciel OR piratage"), 2, "cyber"),
    (None, gnews("gouvernement fédéral belge OR De Wever OR Chambre Belgique"), 2, "belgique"),
    (None, gnews("politique Belgique OR Wallonie OR Bruxelles gouvernement"), 2, "belgique"),
    (None, gnews("gouvernement France OR Assemblée nationale OR Élysée"), 2, "france"),
    (None, gnews("guerre OR conflit OR frappes OR cessez-le-feu"), 2, "conflits"),
    (None, gnews("traité OR accord international OR sommet diplomatique"), 2, "traites"),
    (None, gnews("Union européenne OR OTAN OR ONU"), 2, "monde"),
    (None, gnews("site:lesoir.be"), 3, None),
    (None, gnews("site:sudinfo.be"), 2, None),
    (None, gnews("site:brusselstimes.com"), 2, "belgique"),
    (None, gnews("site:bleepingcomputer.com"), 3, "cyber"),
    (None, gnews("CCB Centre pour la Cybersécurité Belgique OR ANSSI OR NIS2"), 3, "cyber"),
    (None, gnews("site:cnews.fr"), 2, None),
    (None, gnews("site:7sur7.be"), 2, None),
]

TOPICS = {
    "cyber": ["cyber", "cybersecurite", "cyberattaque", "cyberattaques", "piratage", "pirate", "pirates", "hacker",
              "hackers", "hacke", "ransomware", "rancongiciel", "fuite de donnees", "data breach", "breach", "faille",
              "vulnerabilite", "vulnerability", "zero-day", "zero day", "malware", "logiciel malveillant", "phishing",
              "hameconnage", "ddos", "anssi", "ccb", "cert-fr", "cve", "botnet", "spyware", "logiciel espion",
              "exploited", "backdoor", "infostealer", "cybercrime", "cybercriminels", "cyber-attack",
              "hacked", "security update", "data leak", "cyberespionnage", "nis2", "enisa", "cisa", "europol"],
    "belgique": ["belgique", "belge", "belges", "bruxelles", "bruxellois", "wallonie", "wallon", "wallonne", "flandre",
                 "flamand", "flamande", "de wever", "arizona", "vooruit", "n-va", "nva", "mr", "ptb", "engages",
                 "ecolo", "vlaams belang", "bouchez", "magnette", "prevot", "francken", "van peteghem", "federal",
                 "liege", "anvers", "gand", "charleroi", "namur", "mons", "belgium", "belgian", "brussels",
                 "fwb", "federation wallonie-bruxelles", "roi philippe"],
    "france": ["france", "francais", "francaise", "macron", "elysee", "matignon", "assemblee nationale", "senat",
               "lecornu", "bayrou", "rn", "le pen", "bardella", "melenchon", "lfi", "insoumis", "motion de censure",
               "dissolution", "presidentielle", "municipales", "deputes", "senateurs", "republicains", "retailleau",
               "attal", "philippe", "glucksmann", "budget 2027", "conseil constitutionnel", "paris", "french"],
    "conflits": ["guerre", "war", "conflit", "conflict", "ukraine", "ukrainien", "kiev", "kyiv", "russie", "russe",
                 "gaza", "israel", "israelien", "hamas", "hezbollah", "liban", "iran", "frappe", "frappes", "strike",
                 "strikes", "bombardement", "missile", "missiles", "drone", "drones", "offensive", "armee", "army",
                 "militaire", "military", "soudan", "sudan", "rdc", "m23", "taiwan", "attentat", "terroriste",
                 "terrorisme", "otages", "soldats", "troops", "front", "sahel", "yemen", "houthis", "syrie", "syria"],
    "traites": ["traite", "treaty", "accord", "deal", "agreement", "ratification", "ratifie", "cessez-le-feu",
                "ceasefire", "negociation", "negociations", "talks", "sommet", "summit", "pacte", "convention",
                "alliance", "droits de douane", "tarifs", "accord commercial", "mercosur", "sanctions", "diplomatie",
                "diplomatique", "diplomat", "pourparlers", "paix", "peace"],
    "monde": ["onu", "united nations", "union europeenne", "ue", "eu", "commission europeenne", "parlement europeen",
              "von der leyen", "otan", "nato", "g7", "g20", "etats-unis", "trump", "maison blanche", "white house",
              "chine", "china", "xi jinping", "poutine", "putin", "zelensky", "netanyahu", "election", "elections",
              "president", "premier ministre", "gouvernement", "government", "europe", "inde", "japon", "bresil",
              "allemagne", "merz", "royaume-uni", "starmer", "coup d'etat", "manifestations", "crise"],
}
TOPIC_LABEL = {"cyber": "Cybersécurité", "belgique": "Belgique", "france": "France", "monde": "Monde",
               "conflits": "Guerres & conflits", "traites": "Traités & diplomatie"}

NEGATIVE = ["football", "ligue 1", "ligue des champions", "champions league", "pro league", "jupiler", "diables rouges",
            "tennis", "rugby", "formule 1", "f1", "grand prix", "cyclisme", "tour de france", "basket", "nba", "match",
            "mercato", "people", "star", "chanteur", "chanteuse", "actrice", "acteur", "horoscope", "recette", "recettes",
            "loto", "euromillions", "bon plan", "bons plans", "promo", "soldes", "black friday", "netflix", "serie",
            "telerealite", "the voice", "miss", "mode", "beaute", "jeu concours", "quiz", "insolite", "astrologie",
            "premier league", "goal", "coupe de belgique", "coupe de france", "coupe du monde", "natation",
            "mondiaux", "ski", "handball", "athletisme", "olympique", "jo 2026", "biathlon", "shark", "requin", "score", "transfer", "celebrity", "royal baby", "meteo", "concert", "festival"]

STRONG = ["guerre", "attaque", "attentat", "morts", "tues", "victimes", "accord", "sommet", "election", "demission",
          "crise", "urgence", "sanctions", "invasion", "cessez-le-feu", "historique", "ransomware", "rancongiciel",
          "zero-day", "critique", "massive", "massif", "effondrement", "chute du gouvernement", "censure", "coup d'etat",
          "nucleaire", "killed", "dead", "ceasefire", "breaking", "alerte", "exclusif", "evacuation", "mobilisation"]

STOP = set("""le la les un une des du de d l et ou en au aux a à pour par sur dans avec sans sous ce cet cette ces son sa ses
leur leurs qui que quoi dont est sont ete etre a ont pas plus moins tres apres avant entre vers selon contre face lors
il elle ils elles on nous vous se ne y the of to in and for on with at by from is are was as an its after over new
says said will has have be his her their how why what this that it more than""".split())

def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[’'`]", "'", s)

def compile_list(words):
    return re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?![a-z0-9])")

TOPIC_RE = {k: compile_list(v) for k, v in TOPICS.items()}
NEG_RE = compile_list(NEGATIVE)
STRONG_RE = compile_list(STRONG)

def clean_text(s, limit=320):
    if not s:
        return ""
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0] + "…"
    return s

def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (LeFil RSS reader)",
                                               "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def local(tag):
    return tag.rsplit("}", 1)[-1]

def child_text(el, *names):
    for c in el:
        if local(c.tag) in names:
            if local(c.tag) == "link" and c.get("href"):
                return c.get("href")
            if c.text and c.text.strip():
                return c.text.strip()
    return ""

# sources peu fiables ou hors sujet souvent remontées par Google Actualités
BLOCKED_SOURCES = {"Vietnam.vn", "Demócrata", "Dosya Haber", "Pasquale Pillitteri", "TRT Français", "Sputnik Afrique",
                   "RT France", "IsraelValley", "Boursorama", "Yahoo Actualités"}

ALIASES = {"DHnet": "DH", "dhnet.be": "DH", "La Libre.be": "La Libre", "lesoir.be": "Le Soir", "RTBF Info": "RTBF",
           "Le Monde.fr": "Le Monde", "Franceinfo": "franceinfo", "France 24 FR": "France 24", "Sudinfo.be": "Sudinfo",
           "7sur7.be": "7sur7", "Le Figaro.fr": "Le Figaro", "BFMTV": "BFM", "Bleeping Computer": "BleepingComputer"}

IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)

def find_image(el):
    best = ""
    for c in el.iter():
        t = local(c.tag)
        u = c.get("url") or ""
        if t in ("content", "thumbnail") and u and c.get("medium", "image") == "image":
            if t == "content" or not best:
                best = u
        elif t == "enclosure" and u and (c.get("type", "image").startswith("image")) and not best:
            best = u
    if not best:
        for c in el:
            if local(c.tag) in ("description", "encoded", "content", "summary") and c.text:
                m = IMG_RE.search(html.unescape(c.text))
                if m:
                    best = m.group(1)
                    break
    best = html.unescape(best.strip())
    return best if best.startswith("https://") else ""

def parse_feed(raw, name, url, weight, topic):
    root = ET.fromstring(raw)
    out = []
    for el in root.iter():
        if local(el.tag) not in ("item", "entry"):
            continue
        title = clean_text(child_text(el, "title"), 300)
        link = child_text(el, "link", "guid", "id")
        date = parse_date(child_text(el, "pubDate", "published", "updated", "date"))
        desc = clean_text(child_text(el, "description", "summary", "content"))
        src = name
        if name is None:  # Google Actualités : "Titre - Journal"
            src_el = next((c for c in el if local(c.tag) == "source"), None)
            src = (src_el.text or "").strip() if src_el is not None else ""
            if not src and " - " in title:
                src = title.rsplit(" - ", 1)[1]
            if src and title.endswith(" - " + src):
                title = title[: -len(src) - 3].strip()
            desc = ""  # la description Google ne fait que répéter le titre
        if re.search(r"[\u0590-\u08ff\u0400-\u04ff\u4e00-\u9fff]", (src or "") + title):
            continue
        src = ALIASES.get(src, src)
        if src in BLOCKED_SOURCES:
            continue
        if not title or not link or not date:
            continue
        out.append({"title": title, "link": link, "date": date, "desc": desc, "source": src or "Google Actualités",
                    "img": find_image(el) if name else "",
                    "weight": weight, "hint": topic, "via": url})
    return out

def tokens(title):
    return {w for w in re.findall(r"[a-z0-9][a-z0-9-]{2,}", norm(title)) if w not in STOP}

def classify(it):
    text = norm(it["title"] + " " + it["desc"])
    title = norm(it["title"])
    if NEG_RE.search(title):
        return None
    scores = {}
    for k, rx in TOPIC_RE.items():
        hits = set(rx.findall(text))
        if hits:
            scores[k] = len(hits) + (1.5 if rx.search(title) else 0)
    if it["hint"]:
        scores[it["hint"]] = scores.get(it["hint"], 0) + 1.2
    if not scores:
        return None
    # Le plus spécifique d'abord : cyber > conflits > traités > Belgique > France > monde
    order = ["cyber", "conflits", "traites", "belgique", "france", "monde"]
    best = max(scores, key=lambda k: (scores[k] + (0.4 if k != "monde" else 0), -order.index(k)))
    strong = len(set(STRONG_RE.findall(text)))
    return best, sorted(scores, key=lambda k: -scores[k]), min(sum(scores.values()), 6), strong

OG_RE = re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]*content=["\']([^"\']+)', re.I)
OG_RE2 = re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\'](?:og:image|twitter:image)', re.I)

def og_image(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (LeFil)"})
        with urllib.request.urlopen(req, timeout=8) as r:
            page = r.read(300000).decode("utf-8", "ignore")
        m = OG_RE.search(page) or OG_RE2.search(page)
        u = html.unescape(m.group(1)) if m else ""
        return u if u.startswith("https://") else ""
    except Exception:
        return ""

def add_og_images(clusters):
    """Pour les sujets sans image (souvent via Google Actualités), lit l'image de partage de l'article."""
    todo = []
    for c in clusters:
        if c["img"]:
            continue
        links = [c["link"]] + [o["link"] for o in c["others"]]
        links = [l for l in links if "news.google.com" not in l][:2]
        if links:
            todo.append((c, links))
    def job(t):
        c, links = t
        for l in links:
            u = og_image(l)
            if u:
                return c, u
        return c, ""
    with ThreadPoolExecutor(max_workers=10) as ex:
        for c, u in ex.map(job, todo):
            c["img"] = u

def main():
    prev = []
    if len(sys.argv) > 1:
        try:
            with open(sys.argv[1], encoding="utf-8") as f:
                prev = json.load(f).get("items", [])
        except Exception:
            prev = []

    ok, failed = [], []
    def job(f):
        name, url, w, t = f
        try:
            return f, parse_feed(fetch(url), name, url, w, t), None
        except Exception as e:
            return f, [], str(e)[:120]
    raw = []
    with ThreadPoolExecutor(max_workers=12) as ex:
        for f, items, err in ex.map(job, FEEDS):
            label = f[0] or "Google Actualités"
            (failed if err else ok).append(label + (" : " + err + " " + f[1][:90] if err else ""))
            raw.extend(items)

    # anciens articles gardés si un flux tombe en panne
    for p in prev:
        d = parse_date(p.get("date"))
        p["source"] = ALIASES.get(p.get("source", ""), p.get("source", ""))
        if d and p["source"] not in BLOCKED_SOURCES:
            raw.append({"title": p["title"], "link": p["link"], "date": d, "desc": p.get("desc", ""), "img": p.get("img", ""),
                        "source": p["source"], "weight": p.get("weight", 2), "hint": p.get("topic"), "via": "prev"})

    cutoff = NOW - timedelta(hours=KEEP_HOURS)
    seen, items = {}, []
    for it in raw:
        if it["date"] < cutoff or it["date"] > NOW + timedelta(hours=1):
            continue
        key = norm(it["title"])[:90]
        if key in seen:
            continue
        seen[key] = True
        c = classify(it)
        if not c:
            continue
        it["topic"], it["topics"], it["tscore"], it["strong"] = c
        it["tok"] = tokens(it["title"])
        items.append(it)

    # regroupement des articles qui parlent du même événement
    items.sort(key=lambda x: x["date"], reverse=True)
    clusters = []
    for it in items:
        best, bsim = None, 0
        for c in clusters:
            inter = len(it["tok"] & c["tok"])
            if inter < 2:
                continue
            sim = inter / max(1, min(len(it["tok"]), len(c["tok"])))
            if inter < 3 and sim < 0.67:
                continue
            if sim > bsim:
                best, bsim = c, sim
        if best and bsim >= 0.5:
            best["items"].append(it)
        else:
            clusters.append({"items": [it], "tok": set(it["tok"])})

    out_items, out_clusters = [], []
    for c in clusters:
        its = c["items"]
        sources = sorted({i["source"] for i in its})
        latest = max(i["date"] for i in its)
        first = min(i["date"] for i in its)
        age = (NOW - latest).total_seconds() / 3600
        lead = max(its, key=lambda i: (i["weight"], len(i["desc"]), -abs((i["date"] - first).total_seconds())))
        topic_votes = {}
        for i in its:
            topic_votes[i["topic"]] = topic_votes.get(i["topic"], 0) + 1
        topic = max(topic_votes, key=topic_votes.get)
        score = (6 * max(i["tscore"] for i in its)
                 + 9 * math.log2(1 + len(sources))
                 + 4 * min(max(i["strong"] for i in its), 3)
                 + 2 * lead["weight"]
                 + (8 if topic == "cyber" else 0)  # sujet prioritaire de nathan
                 - 0.9 * age)
        cid = hashlib.sha1(norm(lead["title"]).encode()).hexdigest()[:10]
        out_clusters.append({"id": cid, "score": round(score, 1), "topic": topic, "title": lead["title"],
                             "desc": next((i["desc"] for i in sorted(its, key=lambda i: -i["weight"]) if i["desc"]), ""),
                             "link": lead["link"], "source": lead["source"], "date": first.isoformat(),
                             "img": lead.get("img") or next((i["img"] for i in sorted(its, key=lambda i: -i["weight"]) if i.get("img")), ""),
                             "latest": latest.isoformat(), "sources": sources,
                             "others": [{"source": i["source"], "title": i["title"], "link": i["link"],
                                         "date": i["date"].isoformat()} for i in its if i is not lead][:8]})
        for i in its:
            out_items.append({"id": cid, "title": i["title"], "link": i["link"], "date": i["date"].isoformat(),
                              "desc": i["desc"], "source": i["source"], "weight": i["weight"], "topic": i["topic"],
                              "img": i.get("img", "")})

    out_clusters.sort(key=lambda c: -c["score"])
    add_og_images(out_clusters[:80])
    # « À retenir » : les plus importants des dernières 24 h, sujets variés
    brief, per_topic = [], {}
    fresh = [c for c in out_clusters if NOW - datetime.fromisoformat(c["latest"]) <= timedelta(hours=24)]
    for want in ("cyber", "belgique"):  # au moins un sujet cyber et un belge s'il y en a
        c = next((c for c in fresh if c["topic"] == want), None)
        if c:
            brief.append(c["id"]); per_topic[want] = 1
    for c in out_clusters:
        if c["id"] in brief:
            continue
        if NOW - datetime.fromisoformat(c["latest"]) > timedelta(hours=24):
            continue
        if per_topic.get(c["topic"], 0) >= 3:
            continue
        brief.append(c["id"])
        per_topic[c["topic"]] = per_topic.get(c["topic"], 0) + 1
        if len(brief) == 8:
            break
    rank = {c["id"]: i for i, c in enumerate(out_clusters)}
    brief.sort(key=lambda i: rank[i])

    json.dump({"updated": NOW.isoformat(), "topics": TOPIC_LABEL, "brief": brief,
               "clusters": out_clusters[:400],
               "items": sorted(out_items, key=lambda x: x["date"], reverse=True)[:1500],
               "feeds_ok": len(ok), "feeds_failed": len(failed), "failed": failed, "sources_count": len({i["source"] for i in out_items}),
               "notes": {}, "edito": ""},
              sys.stdout, ensure_ascii=False, separators=(",", ":"))
    print(f"ok={len(ok)} failed={len(failed)} items={len(out_items)} clusters={len(out_clusters)}", file=sys.stderr)

if __name__ == "__main__":
    main()
