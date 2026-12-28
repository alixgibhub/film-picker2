"""Fill empty film details from Wikidata and Wikipedia.

Only empty fields are filled. A match needs the same director, so a film with a
similar title is never picked up by mistake.
"""
import json, re, time, unicodedata, urllib.parse, urllib.request
from datetime import date

UA = {"User-Agent": "film-picker (https://github.com/alixgibhub/film-picker2)"}
API = "https://www.wikidata.org/w/api.php"
NEEDED = ("imdbUrl", "country", "year", "runtime", "genre", "cast", "synopsis")

def fetch(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5)

def api(**p):
    time.sleep(.3)
    return fetch(API + "?" + urllib.parse.urlencode(dict(p, format="json")))

def plain(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

def claims(e, prop):
    out = []
    for c in e.get("claims", {}).get(prop, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if v is not None and c.get("rank") != "deprecated":
            out.append(v)
    return out

def label(e):
    l = e.get("labels", {})
    for k in ("en", "mul", "nl", "fr"):
        if k in l:
            return l[k]["value"]
    return ""

def entities(ids, props="labels|claims|sitelinks"):
    if not ids:
        return {}
    return api(action="wbgetentities", ids="|".join(ids[:50]), props=props,
               languages="en|mul|nl|fr").get("entities", {})

def names(ids):
    es = entities(ids, "labels")
    return [label(es[i]) for i in ids if i in es and label(es[i])]

def first_year(e):
    ys = [int(v["time"][1:5]) for v in claims(e, "P577")]
    return min(ys) if ys else None

def find(f):
    titles = [f["title"]] + f.get("altTitles", [])
    titles += [t.split(":")[0].strip() for t in titles if ":" in t]
    wanted = {plain(n).split()[-1] for n in (f.get("director") or "").split(",") if plain(n)}
    seen = []
    for t in dict.fromkeys(titles):
        for lang in ("en", "fr", "nl"):
            hits = api(action="wbsearchentities", search=t, language=lang, type="item", limit=10).get("search", [])
            ids = [h["id"] for h in hits if h["id"] not in seen]
            seen += ids
            good = []
            for e in entities(ids).values():
                directors = [v["id"] for v in claims(e, "P57")]
                if not directors:
                    continue  # not a film
                year = first_year(e)
                if f.get("year") and year and abs(year - f["year"]) > 1:
                    continue
                # no year given and only at UGC: a current release, not an older film in the series
                recent = bool(year and year >= date.today().year - 1)
                if not f.get("year") and all(s["cinema"] == "UGC" for s in f["screenings"]) and not recent:
                    continue
                if wanted:
                    have = {plain(n).split()[-1] for n in names(directors) if plain(n)}
                    if wanted & have:
                        good.append(e)
                elif recent:
                    good.append(e)
            if good and (wanted or len(good) == 1):
                return good[0]
    return None

def synopsis(e):
    page = e.get("sitelinks", {}).get("enwiki", {}).get("title")
    if not page:
        return ""
    text = fetch("https://en.wikipedia.org/api/rest_v1/page/summary/" +
                 urllib.parse.quote(page.replace(" ", "_"), safe="")).get("extract", "")
    out = ""
    for sentence in re.split(r"(?<=[.!?]) (?=[A-Z])", text):
        if out and len(out) + len(sentence) > 350:
            break
        out = (out + " " + sentence).strip()
    return out

def fill(f, e):
    def put(key, value):
        if value and not f.get(key):
            f[key] = value
    ids = lambda p, n: [v["id"] for v in claims(e, p)][:n]
    imdb = next((v for v in claims(e, "P345") if v.startswith("tt")), "")
    put("imdbUrl", f"https://www.imdb.com/title/{imdb}/" if imdb else "")
    put("year", first_year(e))
    put("country", ", ".join(names(ids("P495", 3))))
    put("genre", ", ".join(g.replace(" film", "") for g in names(ids("P136", 2))).capitalize())
    put("cast", ", ".join(names(ids("P161", 3))))
    put("director", ", ".join(names(ids("P57", 2))))
    mins = [float(v["amount"]) for v in claims(e, "P2047") if v.get("unit", "").endswith("Q7727")]
    put("runtime", int(mins[0]) if mins else None)
    put("synopsis", synopsis(e))
    # UGC lists French titles: show the international one, remember the old one for matching
    title = label(e)
    ugc_only = all(s["cinema"] == "UGC" for s in f["screenings"])
    if ugc_only and title and plain(title) != plain(f["title"]):
        f["altTitles"] = sorted(set(f.get("altTitles", [])) | {f["title"]})
        f["title"] = title

def run(films):
    found, missed = 0, []
    for f in films:
        if all(f.get(k) for k in NEEDED):
            continue
        try:
            e = find(f)
            if e:
                fill(f, e)
                found += 1
            else:
                missed.append(f["title"])
        except Exception as err:
            missed.append(f"{f['title']} ({err})")
    print(f"Details: matched {found}; no match for {missed}")
    # the same film listed under two titles becomes one card
    by_imdb, out = {}, []
    for f in films:
        first = by_imdb.get(f.get("imdbUrl")) if f.get("imdbUrl") else None
        if not first:
            by_imdb[f.get("imdbUrl")] = f
            out.append(f)
            continue
        have = {(s["date"], s["time"], s["cinema"]) for s in first["screenings"]}
        first["screenings"] = sorted(first["screenings"] + [s for s in f["screenings"] if (s["date"], s["time"], s["cinema"]) not in have],
                                     key=lambda s: (s["date"], s["time"], s["cinema"]))
        first["altTitles"] = sorted(set(first.get("altTitles", [])) | set(f.get("altTitles", [])) | {f["title"]})
    return out
