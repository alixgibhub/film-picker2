#!/usr/bin/env python3
"""Daily refresh of films.json: screenings for today + the next 14 days.

Sources: Cinema Cartoon's, Lumière Antwerpen, De Cinema, UGC Cinema's Antwerpen.
Details already in films.json (IMDb links, trailers, cast, synopses, badges,
sold-out flags) are kept; only the screenings are rebuilt. Standard library only.
Kinepolis is not included: its website blocks automated visits.
"""
import html, json, os, re, sys, time, unicodedata, urllib.request
from datetime import date, datetime, timedelta, timezone

DAYS = 15
UA = "Mozilla/5.0 (compatible; antwerp-film-picker/1.0; +https://alixgibhub.github.io/film-picker2/)"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "films.json")
INDIE = {"Cartoon's", "Lumière", "De Cinema"}

try:
    from zoneinfo import ZoneInfo
    NOW = datetime.now(ZoneInfo("Europe/Brussels"))
except Exception:
    NOW = datetime.now(timezone(timedelta(hours=1)))
TODAY = NOW.date()
END = TODAY + timedelta(days=DAYS - 1)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "nl-BE,nl;q=0.9,en;q=0.8"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            err = e
            time.sleep(3 * (attempt + 1))
    raise err

def clean(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("\xa0", " ").strip()

def squash(s):
    return re.sub(r"\s+", " ", s or "").strip()

def norm(title):
    t = unicodedata.normalize("NFKD", html.unescape(title)).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\(.*?\)", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    t = re.sub(r"^(the|le|la|les|de|het|een|a|an) ", "", t.strip())
    return t.strip()

def slug(title):
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()).strip("-")[:60] or "film"

def in_window(d):
    return TODAY <= d <= END

def nice_title(t):
    t = squash(t)
    if t.isupper():
        small = {"a", "an", "the", "of", "and", "in", "on", "de", "la", "le", "les", "du", "des", "et", "van", "het", "een", "en"}
        words = t.lower().split(" ")
        t = " ".join(w if (i and w in small) else w[:1].upper() + w[1:] for i, w in enumerate(words))
    return t

# ---------- Cartoon's & Lumière (same booking platform) ----------
def parse_mycc(page, cinema, base):
    films = []
    parts = re.split(r'<a name="shows_(\d{8})"', page)
    for i in range(1, len(parts), 2):
        d = datetime.strptime(parts[i], "%Y%m%d").date()
        if not in_window(d):
            continue
        for block in parts[i + 1].split('<div class="show col-12')[1:]:
            m = re.search(r'<h4><a href="([^"]+)">(.*?)</a></h4>', block, re.S)
            if not m:
                continue
            href, title = m.group(1), clean(m.group(2))
            tags = [clean(t) for t in re.findall(r"<span class='movietag[^']*'>(.*?)</span>", block)]
            if any("FAMILIE" in t.upper() for t in tags):
                continue
            img = re.search(r'<noscript><img[^>]*src="([^"]+)"', block)
            times = re.findall(r'data-time="(\d\d:\d\d)"', block)
            for t in times:
                films.append(dict(title=title, cinema=cinema, date=d.isoformat(), time=t,
                                  url=base + href.rstrip("/") + "/", poster=(base + img.group(1)) if img else "",
                                  tags=[t2.title() for t2 in tags if t2]))
    return films

# ---------- De Cinema ----------
def parse_decinema(page):
    page = squash(page)
    out, last = [], None
    for art in page.split('<article class="listing-item">')[1:]:
        url = re.search(r'href="(https://decinema\.be/aanbod/[^"]+/)"', art)
        dt = re.search(r'class="screening-time[^"]*" datetime="(\d{4}-\d\d-\d\d)T(\d\d:\d\d)"', art)
        title = re.search(r'<h2 class="detail-title[^"]*">(.*?)</h2>', art, re.S)
        if not (url and dt and title):
            continue
        d = date.fromisoformat(dt.group(1)); last = d
        t = clean(title.group(1))
        if re.search(r"\(\s*\d+\s*\+\s*\)", t):
            continue  # kids' screenings, e.g. "(3+)"
        if not in_window(d):
            continue
        director = re.search(r'class="meta-director tag">(.*?)</span>', art, re.S)
        year = re.search(r'class="meta-year tag">(\d{4})</span>', art)
        theme = [clean(x) for x in re.findall(r'class="thema-badge[^"]*"[^>]*>(.*?)</a>', art, re.S)]
        fmt = [clean(x) for x in re.findall(r'class="formaat-icon" title="([^"]+)"', art)]
        img = re.search(r'<img[^>]*src="([^"]+)"', art)
        out.append(dict(title=t, cinema="De Cinema", date=d.isoformat(), time=dt.group(2), url=url.group(1),
                        poster=img.group(1) if img else "", director=clean(director.group(1)) if director else "",
                        year=int(year.group(1)) if year else None, tags=theme + fmt))
    return out, last

# ---------- UGC Cinema's Antwerpen ----------
UGC_EVENT = re.compile(r"avant|premi|ladies|op[ée]ra|ballet|concert|live|event|marathon|culte|cult|sneak|special", re.I)
UGC_VERSION = {"VO": "OV", "VF": "French version", "VN": "Dutch version"}
def parse_ugc(page, day):
    page = squash(page)
    out = []
    for block in page.split("component--film-presentation")[1:]:
        title = re.search(r'id="goToFilm_\d+_info_title" href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not title:
            continue
        url, t = title.group(1).split("?")[0], nice_title(clean(title.group(2)))
        label = clean((re.search(r'data-film-label="([^"]*)"', block) or [None, ""])[1])
        if "family" in label.lower():
            continue
        poster = re.search(r'data-src="(https://www\.ugc\.be/dynamique/films/[^"]+)"', block)
        director = re.search(r'De <span class="color--dark-blue">(.*?)</span>', block, re.S)
        dur = re.search(r'\((\d+)h(\d\d)\)', block)
        genre = re.search(r'<p class="p--medium color--dark-blue d-none d-md-block">\s*([^<(]+?)\s*\(', block)
        for sh in re.finditer(r'data-version="([^"]*)" data-seanceHour="(\d\d:\d\d)" data-seanceDate="(\d\d)/(\d\d)/(\d{4})"', block):
            d = date(int(sh.group(5)), int(sh.group(4)), int(sh.group(3)))
            if not in_window(d):
                continue
            note = UGC_VERSION.get(sh.group(1).strip().upper(), "")
            out.append(dict(title=t, cinema="UGC", date=d.isoformat(), time=sh.group(2), url=url,
                            poster=poster.group(1) if poster else "", director=clean(director.group(1)) if director else "",
                            runtime=int(dur.group(1)) * 60 + int(dur.group(2)) if dur else None,
                            genre=clean(genre.group(1)) if genre else "", tags=[label] if label else [], note=note))
    return out

# ---------- collect ----------
def collect():
    rows, errors = [], []
    for name, url, base in [("Cartoon's", "https://cinemacartoons.be/agenda-cinema-cartoons/", "https://cinemacartoons.be"),
                            ("Lumière", "https://www.lumiere-antwerpen.be/agenda-lumiere-antwerpen/", "https://www.lumiere-antwerpen.be")]:
        try:
            rows += parse_mycc(get(url), name, base)
        except Exception as e:
            errors.append(f"{name}: {e}")
    try:
        for p in range(1, 13):
            page = get("https://decinema.be/aanbod/" + (f"page/{p}/" if p > 1 else ""))
            got, last = parse_decinema(page)
            rows += got
            if last is None or last > END:
                break
            time.sleep(1)
    except Exception as e:
        errors.append(f"De Cinema: {e}")
    try:
        for k in range(DAYS):
            d = TODAY + timedelta(days=k)
            rows += parse_ugc(get(f"https://www.ugc.be/showingsCinemaAjaxAction!getShowingsForCinemaPage.action?cinemaId=3&date={d.isoformat()}&page=30007&request_locale=nl"), d)
            time.sleep(1)
    except Exception as e:
        errors.append(f"UGC: {e}")
    return rows, errors

def build(rows, old, errors):
    by_key, by_url = {}, {}
    for f in old:
        for t in [f["title"]] + re.findall(r"\((.*?)\)", f["title"]) + f.get("altTitles", []):
            if norm(t):
                by_key.setdefault(norm(t), f)
        if f.get("cinemaUrl"):
            by_url[f["cinemaUrl"].rstrip("/")] = f
    failed = {e.split(":")[0] for e in errors}
    groups = {}
    for r in rows:
        k = norm(r["title"])
        if not k:
            continue
        if k not in groups and k not in by_key:
            # UGC adds French subtitles ("Werwulf : la bête maudite"); match on the part before the colon
            short = norm(r["title"].split(":")[0])
            alias = next((x for x in [short] if x and (x in groups or x in by_key)), None)
            if alias and r["cinema"] == "UGC":
                r["alt"] = r["title"]
                k = alias
        groups.setdefault(k, []).append(r)
    # point any group whose key is an alias of an older film at that film's main key
    merged = {}
    for k, rs in groups.items():
        prev = by_key.get(k)
        mk = norm(prev["title"]) if prev else k
        merged.setdefault(mk, []).extend(rs)
    groups = merged
    films, used_ids = [], set()
    for k, rs in groups.items():
        prev = by_key.get(k) or next((by_url[r["url"].rstrip("/")] for r in rs if r["url"].rstrip("/") in by_url), None)
        indie_first = sorted(rs, key=lambda r: (r["cinema"] not in INDIE, r["cinema"]))
        first = indie_first[0]
        old_scr = {(s["date"], s["time"], s["cinema"]): s for s in (prev or {}).get("screenings", [])}
        scr, seen = [], set()
        for r in rs:
            key = (r["date"], r["time"], r["cinema"])
            if key in seen:
                continue
            seen.add(key)
            s = {"date": r["date"], "time": r["time"], "cinema": r["cinema"]}
            o = old_scr.get(key, {})
            note = o.get("note") or r.get("note")
            if note: s["note"] = note
            if o.get("soldOut"): s["soldOut"] = True
            scr.append(s)
        # keep screenings from a cinema whose site failed today
        for key, s in old_scr.items():
            if s["cinema"] in failed and key not in seen and in_window(date.fromisoformat(s["date"])):
                scr.append(s)
        scr.sort(key=lambda s: (s["date"], s["time"], s["cinema"]))
        tags = []
        for r in rs:
            for t in r.get("tags", []):
                if t and t not in tags:
                    tags.append(t)
        alts = sorted({r["alt"] for r in rs if r.get("alt")} | {r["title"] for r in rs if norm(r["title"]) != k})
        if prev:
            f = dict(prev)
            f["screenings"] = scr
            if alts:
                f["altTitles"] = sorted(set(f.get("altTitles", [])) | set(alts))
            if not f.get("posterUrl"): f["posterUrl"] = first.get("poster", "")
            if not f.get("director"): f["director"] = next((r["director"] for r in rs if r.get("director")), "")
            if not f.get("runtime"): f["runtime"] = next((r["runtime"] for r in rs if r.get("runtime")), None)
        else:
            year = next((r["year"] for r in rs if r.get("year")), None)
            event = any(UGC_EVENT.search(t) for t in tags if t) and all(r["cinema"] == "UGC" for r in rs)
            section = "Special event" if event else ("Classic & repertory" if year and year < TODAY.year - 2 else "New release")
            fid = slug(first["title"])
            while fid in used_ids or any(o["id"] == fid for o in old if norm(o["title"]) != k):
                fid += "-2"
            f = dict(id=fid, title=first["title"], director=next((r["director"] for r in rs if r.get("director")), ""),
                     country="", year=year, runtime=next((r["runtime"] for r in rs if r.get("runtime")), None),
                     genre=next((r["genre"] for r in rs if r.get("genre")), ""), cast="", synopsis="",
                     section=section, badges=tags[:3], imdbUrl="", trailerUrl="", cinemaUrl=first["url"],
                     posterUrl=first.get("poster", ""), screenings=scr)
        used_ids.add(f["id"])
        if scr:
            films.append(f)
    films.sort(key=lambda f: (min(s["cinema"] not in INDIE for s in f["screenings"]), f["screenings"][0]["date"], f["title"]))
    return films

import enrich

def main():
    old = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else []
    rows, errors = collect()
    if not rows:
        print("No screenings found at all; keeping films.json as it is.", errors)
        sys.exit(1)
    films = build(rows, old, errors)
    try:
        films = enrich.run(films)
    except Exception as e:
        errors.append(f"Details: {e}")
    text = "[\n" + ",\n".join(json.dumps(f, ensure_ascii=False) for f in films) + "\n]\n"
    open(OUT, "w", encoding="utf-8").write(text)
    per = {}
    for f in films:
        for s in f["screenings"]:
            per[s["cinema"]] = per.get(s["cinema"], 0) + 1
    print(f"{len(films)} films, {sum(per.values())} screenings, {TODAY} to {END}: {per}")
    for e in errors:
        print("WARNING", e)

if __name__ == "__main__":
    main()
