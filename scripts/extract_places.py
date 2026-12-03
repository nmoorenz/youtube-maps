#!/usr/bin/env python3
"""
extract_places.py
-----------------
Read YouTube video descriptions and pull out, for each shop/place mentioned:
    - name        (from "Shop Name" / "Store Name" / "Name" labels)
    - maps_url    (the real Google Maps link)
    - video_id    (which video it came from)
    - address     (from the "Address" label)
    - lat, lng    (resolved by following the maps link)

Two tricky bits it handles automatically:
  * The visible "maps.app.goo.gl/..." text is often truncated. The real,
    complete link is hidden inside YouTube's redirect URL as the `q=`
    parameter, so this script unwraps those.
  * That same redirect URL carries the video id in `v=`, so each shop gets
    linked back to its video without extra work.

Turning a short maps link into coordinates means following the link over the
internet, so that step needs a network connection and the `requests` library.

--------------------------------------------------------------------------
SETUP
--------------------------------------------------------------------------
    pip install requests

--------------------------------------------------------------------------
USAGE
--------------------------------------------------------------------------
# 1) See it work on the built-in examples (parsing only, no network):
    python extract_places.py --demo

# 2) Same, but also resolve coordinates (needs internet):
    python extract_places.py --demo --resolve

# 3) Parse a plain text file of descriptions and resolve coordinates:
    python extract_places.py --text descriptions.txt --resolve

# 4) Parse the JSON produced by fetch_channel.py (one record per shop found),
#    resolve coordinates, and write a map-ready data file:
    python extract_places.py --json channel_videos.json --resolve --js japanese-food-noodles.js --title "Japanese Food Noodles"

Outputs:
    places.csv                 always written (video_id, name, address, maps_url, lat, lng)
    <--js file>                optional; a ready-to-use PLACES data file for the map

Tip: run without --resolve first to check the names/links parse correctly,
then add --resolve once you're happy.
--------------------------------------------------------------------------
"""

import os
import re
import csv
import json
import html
import argparse
import sys
import time
from urllib.parse import urlparse, parse_qs, unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

try:
    import requests
except ImportError:
    requests = None


MAPS_DOMAINS = ("maps.app.goo.gl", "goo.gl/maps", "google.com/maps", "maps.google.")

# Apple Maps links (used by the Scape & Destroy channel's "Pin to spot:" lines).
# "maps.apple" also covers "maps.apple.com". The short /p/<id> form carries no
# coordinates itself but redirects to a ...?coordinate=lat,lng URL (see COORD_PATTERNS).
APPLE_DOMAINS = ("maps.apple",)

# Label that starts a record. Must be followed by ":" / "：" / full-width space,
# which prevents matching stray words like the "Store" in "Umi Store Map".
LABEL_RE = re.compile(r"(?:Shop\s*Name|Store\s*Name|Shop|Store|Name)[ \t]*[:：　]", re.I)
URL_RE = re.compile(r"https?://[^\s\)\]<>]+")
ADDRESS_RE = re.compile(r"Address[ \t]*[:：　]?[ \t]*(.+)", re.I)


def unwrap_url(url):
    """Return (maps_url_or_None, video_id_or_None) for a URL.
    If it's a YouTube redirect, pull the real link from q= and the video from v=."""
    if "youtube.com/redirect" in url:
        qs = parse_qs(urlparse(url).query)
        maps = unquote(qs["q"][0]) if "q" in qs else None
        vid = qs["v"][0] if "v" in qs else None
        return maps, vid
    return url, None


def find_maps_and_video(segment):
    """Find the best maps URL and any video id within a text segment."""
    maps_url = ""
    video_id = ""
    for u in URL_RE.findall(segment):
        m, v = unwrap_url(u)
        if v and not video_id:
            video_id = v
        if m and any(d in m for d in MAPS_DOMAINS):
            # Skip truncated/garbage links (contain "[" or "..." from display text)
            if "[" in m or "..." in m:
                continue
            if not maps_url:
                maps_url = m
    return maps_url, video_id


def parse_description(text, default_video_id=""):
    """Return a list of place records found in one description."""
    records = []
    matches = list(LABEL_RE.finditer(text))
    if not matches:
        return records

    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        segment = text[start:end]

        # Name = everything up to the "Map" keyword.
        name = re.split(r"\bMap\b", segment, maxsplit=1, flags=re.I)[0]
        name = name.strip(" \t\r\n:：　")

        maps_url, video_id = find_maps_and_video(segment)
        if not video_id:
            video_id = default_video_id

        addr_m = ADDRESS_RE.search(segment)
        address = addr_m.group(1).strip(" \t\r\n:：　") if addr_m else ""

        if name or maps_url:
            records.append({
                "name": name,
                "maps_url": maps_url,
                "video_id": video_id,
                "address": address,
                "lat": None,
                "lng": None,
            })
    return records


# --- Coordinate resolution (needs network) -------------------------------

COORD_PATTERNS = [
    re.compile(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)"),             # Google: exact place coords
    re.compile(r"[?&]coordinate=(-?\d+\.\d+),(-?\d+\.\d+)"),   # Apple: resolved place coords
    re.compile(r"@(-?\d+\.\d+),(-?\d+\.\d+)"),                  # Google: map center
    re.compile(r"[?&]ll=(-?\d+\.\d+),(-?\d+\.\d+)"),            # Apple/Google: ll= param
    re.compile(r"/(-?\d+\.\d+),(-?\d+\.\d+)"),                  # path coords
]


def resolve_coords(maps_url, session):
    """Follow a maps link and extract (lat, lng). Returns (None, None) on failure."""
    if not maps_url:
        return None, None
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        r = session.get(maps_url, headers=headers, allow_redirects=True, timeout=25)
    except Exception as exc:
        print("      could not fetch %s (%s)" % (maps_url, exc))
        return None, None

    haystacks = [r.url or "", r.text or ""]
    for pat in COORD_PATTERNS:
        for h in haystacks:
            m = pat.search(h)
            if m:
                return float(m.group(1)), float(m.group(2))
    return None, None


# --- Output ---------------------------------------------------------------

def write_csv(records, path=os.path.join(DATA, "places.csv")):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["video_id", "name", "address", "maps_url", "lat", "lng"])
        w.writeheader()
        for r in records:
            w.writerow({k: r.get(k, "") for k in w.fieldnames})
    return path


def clean(v):
    """Collapse whitespace (incl. newlines) and neutralise quotes/backslashes so
    the value is safe inside a one-line JS string literal."""
    v = re.sub(r"\s+", " ", (v or "")).strip()
    return v.replace("\\", "").replace('"', "'")


def video_url(vid):
    return ("https://www.youtube.com/watch?v=" + vid) if vid else ""


def load_existing_entries(path):
    """Ordered list of the PLACES entries already in a <slug>.js, as string fields."""
    out = []
    if not os.path.exists(path):
        return out
    text = open(path, encoding="utf-8").read()
    for m in re.finditer(r"\{[^{}]*\}", text):
        blob = m.group(0)
        tm = re.search(r'title:\s*"((?:[^"\\]|\\.)*)"', blob)
        if not tm:
            continue
        lm = re.search(r'location:\s*"((?:[^"\\]|\\.)*)"', blob)
        vm = re.search(r'video:\s*"([^"]*)"', blob)
        la = re.search(r"lat:\s*(null|-?\d+(?:\.\d+)?)", blob)
        ln = re.search(r"lng:\s*(null|-?\d+(?:\.\d+)?)", blob)
        rg = re.search(r"rough:\s*true", blob)
        out.append({
            "title": tm.group(1),
            "location": lm.group(1) if lm else "",
            "video": vm.group(1) if vm else "",
            "lat": la.group(1) if la else "null",
            "lng": ln.group(1) if ln else "null",
            "rough": bool(rg),
        })
    return out


def write_js(records, path, map_title):
    """Non-destructive merge. Existing entries keep their title, coordinates and
    order; we only add a `location` where it's missing and fill null coordinates
    when we resolved one. Genuinely new shops (not already in the file) are
    appended. Hand-edited titles are never overwritten."""
    safe_title = map_title.replace('"', "'")
    existing = load_existing_entries(path)

    rec_by_key = {}
    for r in records:
        key = (video_url(r.get("video_id") or ""), clean(r.get("name")))
        rec_by_key.setdefault(key, r)

    merged, seen, kept, enriched = [], set(), 0, 0
    for e in existing:                           # 1) preserve + enrich existing
        key = (e["video"], e["title"])
        seen.add(key)
        r = rec_by_key.get(key)
        location = e["location"] or (clean(r.get("address")) if r else "")
        if location and not e["location"]:
            enriched += 1
        lat, lng = e["lat"], e["lng"]
        if (lat == "null" or lng == "null") and r and r.get("lat") is not None:
            lat, lng = str(r["lat"]), str(r["lng"])
        else:
            kept += 1 if lat != "null" else 0
        merged.append({"title": e["title"], "location": location,
                       "video": e["video"], "lat": lat, "lng": lng})

    added = 0
    for r in records:                            # 2) append genuinely new shops
        name = clean(r.get("name"))
        key = (video_url(r.get("video_id") or ""), name)
        if key in seen:
            continue
        # Skip obvious parse failures (a real shop name isn't a paragraph or a URL).
        if len(name) > 60 or "http" in name.lower():
            continue
        seen.add(key)
        added += 1
        merged.append({
            "title": clean(r.get("name")),
            "location": clean(r.get("address")),
            "video": key[0],
            "lat": str(r["lat"]) if r.get("lat") is not None else "null",
            "lng": str(r["lng"]) if r.get("lng") is not None else "null",
        })

    with open(path, "w", encoding="utf-8") as f:
        f.write("// Generated by extract_places.py (non-destructive merge). Loaded before map.js.\n")
        f.write("// Existing titles/coordinates are preserved; only location + null coords are filled.\n\n")
        f.write('const MAP_TITLE = "%s";\n\n' % safe_title)
        f.write("const PLACES = [\n")
        for e in merged:
            f.write('  { title: "%s", location: "%s", video: "%s", lat: %s, lng: %s },\n'
                    % (e["title"], e["location"], e["video"], e["lat"], e["lng"]))
        f.write("];\n")

    if existing:
        print("  (merged: kept %d entries, added %d location(s), %d new shop(s))"
              % (len(existing), enriched, added))
    return path


# --- Apple-Maps / per-video mode ------------------------------------------
# For channels like Scape & Destroy, each video is one spot. The description
# carries a "Pin to spot:" Apple Maps link (often, but not always). The marker
# title is the video title. Videos whose spot has no shareable pin go on a
# separate "unlisted" page instead of the map.

def location_hint(title):
    """Pull a rough place name out of a video title, e.g.
    'I Made This Ditch Skateable In Martinez California' -> 'Martinez California'.
    Returns "" when the title names no obvious place."""
    # Text after the last standalone "in" / "at" (word-boundary), tidied up.
    m = None
    for mm in re.finditer(r"\b(?:in|at)\b", title or "", re.I):
        m = mm
    if not m:
        return ""
    tail = title[m.end():].strip(" \t\r\n-–—:,.")
    tail = re.split(r"[|/(]", tail)[0].strip()      # drop trailing "| ..." etc.
    # Reject obvious non-places (too long, or clearly not a location phrase).
    if not tail or len(tail) > 40:
        return ""
    return tail


def nominatim(query, session, country="us", cache=None):
    """Geocode a free-text place via OpenStreetMap. Returns (lat, lng) or (None, None)."""
    if cache is None:
        cache = {}
    if query in cache:
        return cache[query]
    params = {"q": query, "format": "json", "limit": 1}
    if country:
        params["countrycodes"] = country
    headers = {"User-Agent": "youtube-maps-geocode/1.0 (personal project)"}
    lat = lng = None
    try:
        r = session.get("https://nominatim.openstreetmap.org/search",
                        params=params, headers=headers, timeout=25)
        if r.status_code == 200 and r.json():
            lat = round(float(r.json()[0]["lat"]), 6)
            lng = round(float(r.json()[0]["lon"]), 6)
    except Exception as exc:
        print("      rough lookup failed for %r (%s)" % (query, exc))
    cache[query] = (lat, lng)
    time.sleep(1.1)  # Nominatim policy: <= 1 request/second
    return lat, lng


def find_apple_url(text):
    """Return the first Apple Maps link in a description, or ""."""
    for u in URL_RE.findall(text or ""):
        m, _v = unwrap_url(u)                 # unwrap a YouTube redirect if present
        if m and any(d in m for d in APPLE_DOMAINS):
            if "[" in m or "..." in m:        # skip truncated display text
                continue
            return m.rstrip(").,")
    return ""


def parse_apple_videos(videos):
    """One record per video: title + its Apple pin link (if any)."""
    records = []
    for v in videos:
        records.append({
            "name": v.get("title", "") or "",         # marker title = video title
            "maps_url": find_apple_url(v.get("description", "")),
            "video_id": v.get("id", "") or "",
            "address": "",
            "lat": None,
            "lng": None,
        })
    return records


def write_apple_js(placed, path, map_title):
    """Write the map data file (placed spots only)."""
    safe_title = map_title.replace('"', "'")
    with open(path, "w", encoding="utf-8") as f:
        f.write("// Generated by extract_places.py --apple (non-destructive merge).\n")
        f.write("// One spot per video; title is the video title. Loaded before map.js.\n\n")
        f.write('const MAP_TITLE = "%s";\n\n' % safe_title)
        f.write("// rough: true marks a spot placed from the town in the title, not an exact pin.\n")
        f.write("const PLACES = [\n")
        for e in placed:
            rough = ", rough: true" if e.get("rough") else ""
            f.write('  { title: "%s", location: "%s", video: "%s", lat: %s, lng: %s%s },\n'
                    % (e["title"], e["location"], e["video"], e["lat"], e["lng"], rough))
        f.write("];\n")


UNLISTED_HEAD = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<link rel="icon" href="favicon.svg" type="image/svg+xml" />
<title>%(title)s</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 24px; color: #1a1a1a; }
  nav.nav { font-size: 13px; margin: 0 0 16px; }
  nav.nav a { margin-right: 2px; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  .summary { color: #444; margin-bottom: 16px; }
  table { border-collapse: collapse; width: 100%%; font-size: 14px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #e3e3e3; vertical-align: top; }
  th { background: #f4f5f7; }
  td.reason { color: #777; white-space: nowrap; }
  a { color: #1976d2; text-decoration: none; }
  a:hover { text-decoration: underline; }
</style></head><body>
"""


def write_unlisted(unplaced, html_path, json_path, slug, page_title, map_file):
    """Write the data + page listing videos whose spot isn't on the map."""
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(unplaced, f, ensure_ascii=False, indent=2)

    nav = ('<nav class="nav"><a href="index.html">&larr; All maps</a> &middot; '
           '<a href="%s">Map</a> &middot; <a href="%s-unlisted.html">Unlisted spots</a></nav>'
           % (map_file, slug))
    parts = [UNLISTED_HEAD % {"title": html.escape(page_title)}]
    parts.append(nav)
    parts.append("<h1>%s</h1>" % html.escape(page_title))
    parts.append('<div class="summary">%d video(s) with no location to map &mdash; no shareable '
                 'pin, and no place named in the title to fall back on.</div>' % len(unplaced))
    parts.append('<table><thead><tr><th>Video</th><th>Why not mapped</th></tr></thead><tbody>')
    for u in unplaced:
        link = ('<a href="%s" target="_blank" rel="noopener">%s</a>'
                % (html.escape(u["url"]), html.escape(u["title"]))) if u.get("url") else html.escape(u["title"])
        parts.append('<tr><td>%s</td><td class="reason">%s</td></tr>'
                     % (link, html.escape(u["reason"])))
    parts.append('</tbody></table></body></html>')
    with open(html_path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def run_apple(videos, slug, map_title, resolve):
    """Full per-video Apple flow: parse, resolve, write map + unlisted outputs."""
    records = parse_apple_videos(videos)
    with_pin = sum(1 for r in records if r["maps_url"])
    print("%d video(s); %d have an Apple pin link." % (len(records), with_pin))
    records = collect(records, resolve)

    js_path = os.path.join(ROOT, slug + ".js")
    html_path = os.path.join(ROOT, slug + "-unlisted.html")
    json_path = os.path.join(DATA, slug + "-unlisted.json")

    # Rough fallback: for videos whose exact pin didn't resolve, try to place
    # them from the town named in the title (marked rough, shown differently).
    rough_n = 0
    if resolve:
        session = requests.Session()
        cache = {}
        for r in records:
            if r["lat"] is not None or r["lng"] is not None:
                continue
            hint = location_hint(r["name"])
            if not hint:
                continue
            la, ln = nominatim(hint, session, "us", cache)
            if la is not None:
                r["rough_lat"], r["rough_lng"], r["rough_loc"] = la, ln, hint
                rough_n += 1

    # Non-destructive: keep coordinates already set by hand in the existing .js.
    existing = {e["video"]: e for e in load_existing_entries(js_path)}

    placed, placed_videos = [], set()
    for r in records:
        vu = video_url(r["video_id"])
        if not vu:
            continue
        old = existing.get(vu)
        if old and old["lat"] != "null" and old["lng"] != "null" and not old["rough"]:
            placed.append(old)                       # preserve hand-set / exact entry
        elif r["lat"] is not None and r["lng"] is not None:
            placed.append({"title": clean(r["name"]), "location": clean(r["address"]),
                           "video": vu, "lat": str(r["lat"]), "lng": str(r["lng"])})
        elif r.get("rough_lat") is not None:
            placed.append({"title": clean(r["name"]), "location": clean(r["rough_loc"]),
                           "video": vu, "lat": str(r["rough_lat"]), "lng": str(r["rough_lng"]),
                           "rough": True})
        elif old and old["lat"] != "null" and old["lng"] != "null":
            placed.append(old)                       # keep a previously-geocoded rough pin
        else:
            continue
        placed_videos.add(vu)

    # Keep any hand-added existing entries for videos not in this fetch.
    for vu, old in existing.items():
        if vu not in placed_videos and old["lat"] != "null" and old["lng"] != "null":
            placed.append(old)
            placed_videos.add(vu)

    unplaced = []
    for r in records:
        vu = video_url(r["video_id"])
        if vu in placed_videos:
            continue
        reason = ("Pin couldn't be resolved (private or unshared spot)"
                  if r["maps_url"] else "No map pin or place name to go on")
        unplaced.append({"title": r["name"], "url": vu, "maps_url": r["maps_url"], "reason": reason})

    exact_n = sum(1 for p in placed if not p.get("rough"))
    rough_shown = sum(1 for p in placed if p.get("rough"))
    print("Placed %d exact + %d rough; %d unlisted." % (exact_n, rough_shown, len(unplaced)))
    write_apple_js(placed, js_path, map_title)
    write_unlisted(unplaced, html_path, json_path, slug, map_title + " — unlisted spots", slug + ".html")
    write_csv([{**r, "lat": r["lat"], "lng": r["lng"]} for r in records])
    print("Wrote %s (%d mapped), %s (%d unlisted)."
          % (js_path, len(placed), html_path, len(unplaced)))


# --- Built-in demo data ---------------------------------------------------

DEMO = [
    'Shop Name　100-Year Shokudo Tanakaya \nMap　https://maps.app.goo.gl/3WNApAGxttutc[...](https://www.youtube.com/redirect?event=video_description&redir_token=ABC&q=https%3A%2F%2Fmaps.app.goo.gl%2F3WNApAGxttutcVUg7&v=CzTVxom0asE) Address　3-11-26 Ritsurincho, Takamatsu City, Kagawa',
    'Shop Name　Marutoma Shokudo Map　https://maps.app.goo.gl/HkJxPAsM5oZFo[...](https://www.youtube.com/redirect?event=video_description&redir_token=DEF&q=https%3A%2F%2Fmaps.app.goo.gl%2FHkJxPAsM5oZFox9x8&v=JtzB9KSB1Fk) Address　Tomakomai City Public Wholesale Market, 1-1-13 Shiomi-cho, Tomakomai City, Hokkaido',
    'Store Name: Don Mac Umi Store Map: https://maps.app.goo.gl/5cCALiGq1rn9f[...](https://www.youtube.com/redirect?event=video_description&redir_token=GHI&q=https%3A%2F%2Fmaps.app.goo.gl%2F5cCALiGq1rn9fgoR6&v=2PA7fok3TFs) Address: 1-3-48 Kōshōji, Umi-machi, Kasuya-gun, Fukuoka Prefecture',
]


def collect(records, resolve):
    """Optionally resolve coordinates for a list of records."""
    if not resolve:
        return records
    if requests is None:
        sys.exit("--resolve needs the requests library. Run:  pip install requests")
    session = requests.Session()
    for i, r in enumerate(records, 1):
        print("  resolving [%d/%d] %s" % (i, len(records), r.get("name") or r.get("maps_url")))
        lat, lng = resolve_coords(r.get("maps_url", ""), session)
        r["lat"], r["lng"] = lat, lng
        time.sleep(0.5)  # be polite
    return records


def main():
    ap = argparse.ArgumentParser(description="Extract shop names + coordinates from YouTube descriptions.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true", help="Use the built-in example descriptions")
    src.add_argument("--text", help="A plain text file containing one or more descriptions")
    src.add_argument("--json", help="channel_videos.json from fetch_channel.py")
    ap.add_argument("--resolve", action="store_true", help="Follow maps links to get lat/lng (needs internet)")
    ap.add_argument("--js", help="Also write a map-ready PLACES data file to this path")
    ap.add_argument("--title", default="YouTube Map", help="MAP_TITLE for the --js output")
    ap.add_argument("--apple", action="store_true",
                    help="Per-video Apple Maps mode (one spot per video; title = video title). "
                         "Writes <slug>.js + <slug>-unlisted.html. Needs --json and --slug.")
    ap.add_argument("--slug", help="output slug for --apple mode (e.g. scape-and-destroy)")
    args = ap.parse_args()

    # Apple per-video mode is a self-contained path.
    if args.apple:
        if not args.json or not args.slug:
            sys.exit("--apple needs --json <videos.json> and --slug <name>.")
        with open(args.json, encoding="utf-8") as f:
            videos = json.load(f)
        run_apple(videos, args.slug, args.title, args.resolve)
        return

    records = []

    if args.demo:
        for desc in DEMO:
            records.extend(parse_description(desc))

    elif args.text:
        with open(args.text, encoding="utf-8") as f:
            text = f.read()
        records.extend(parse_description(text))

    elif args.json:
        with open(args.json, encoding="utf-8") as f:
            videos = json.load(f)
        for v in videos:
            vid = v.get("id", "")
            for rec in parse_description(v.get("description", ""), default_video_id=vid):
                records.append(rec)

    print("Found %d place record(s)." % len(records))
    records = collect(records, args.resolve)

    csv_path = write_csv(records)
    print("Wrote %s" % csv_path)
    if args.js:
        write_js(records, args.js, args.title)
        print("Wrote %s" % args.js)

    # Console preview
    for r in records:
        coords = ("%s, %s" % (r["lat"], r["lng"])) if r["lat"] is not None else "(not resolved)"
        print("  - %-40s %s" % ((r["name"] or "?")[:40], coords))


if __name__ == "__main__":
    main()
