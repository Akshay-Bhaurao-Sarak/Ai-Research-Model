"""Add Wikimedia Commons image links and attribution to a copy of the plant CSV.

Examples:
  python3 enrich_wikimedia.py --limit 20
  python3 enrich_wikimedia.py

The source CSV is never modified. The script checkpoints to
ultimate_plant_data_wikimedia.csv and can resume safely.
"""
import argparse
import csv
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "ultimate_plant_data.csv"
OUTPUT = ROOT / "ultimate_plant_data_wikimedia.csv"
API = "https://commons.wikimedia.org/w/api.php"
CONTACT = os.environ.get("WIKIMEDIA_CONTACT", "https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia")
USER_AGENT = f"HirvagaarPlantResearch/1.0 ({CONTACT}) Python-urllib"
IMAGE_FIELDS = ("wikimedia_file", "wikimedia_thumb_url", "wikimedia_original_url",
                "wikimedia_page_url", "wikimedia_credit", "wikimedia_license")


def api_get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Api-User-Agent": USER_AGENT})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 5:
                raise
            retry = float(exc.headers.get("Retry-After", min(60, 2 ** attempt)))
            time.sleep(retry)
        except (urllib.error.URLError, TimeoutError):
            if attempt == 5:
                raise
            time.sleep(min(30, 2 ** attempt))


def words(text):
    return set(re.findall(r"[a-z0-9]+", (text or "").casefold()))


def find_image(name):
    # Names in the source combine scientific names, common names and notes.
    # Search those aliases separately so a long composite label doesn't drown
    # out the taxonomic name in the title-match score.
    aliases = []
    segments = re.split(r"/|\(|\)|\[|\]|&", name)
    for segment in segments:
        segment = re.sub(r"\b(wild|tree|plant|scrub|rainforest)\b", "", segment, flags=re.I).strip(" ,-")
        if segment and len(words(segment)) <= 5 and segment.casefold() not in {x.casefold() for x in aliases}:
            aliases.append(segment)
    if not aliases:
        aliases = [name]
    best = None
    for alias in aliases:
        target_words = words(alias)
        if not target_words:
            continue
        params = {"action": "query", "format": "json", "formatversion": 2,
                  "generator": "search", "gsrnamespace": 6, "gsrlimit": 8,
                  "gsrsearch": f'filetype:bitmap "{alias}"', "prop": "imageinfo",
                  "iiprop": "url|extmetadata", "iiurlwidth": 600}
        pages = api_get(params).get("query", {}).get("pages", [])
        ranked = []
        for page in pages:
            title = page.get("title", "")
            info = (page.get("imageinfo") or [{}])[0]
            title_words = words(title)
            overlap = len(target_words & title_words) / max(1, len(target_words))
            # Short one-word common names have a high accidental-match risk.
            if overlap < 0.5 or (len(target_words) == 1 and not (target_words <= title_words)):
                continue
            meta = info.get("extmetadata", {})
            def plain(key):
                value = meta.get(key, {}).get("value", "")
            return html.unescape(re.sub(r"<[^>]*>", "", str(value))).strip()
            artist = plain("Artist")
            credit = plain("Attribution") or plain("Credit") or artist
            license_name = plain("LicenseShortName")
            if artist and license_name and license_name.casefold() not in credit.casefold():
                credit = f"{artist} ({license_name})"
            ranked.append((overlap, {"wikimedia_file": title,
                "wikimedia_thumb_url": info.get("thumburl", ""),
                "wikimedia_original_url": info.get("url", ""),
                "wikimedia_page_url": info.get("descriptionurl", ""),
                "wikimedia_credit": credit, "wikimedia_license": license_name}))
        ranked.sort(key=lambda item: (-item[0], item[1]["wikimedia_file"].casefold()))
        if ranked:
            candidate = ranked[0]
            if best is None or candidate[0] > best[0]:
                best = candidate
            if candidate[0] == 1:
                break
    return best[1] if best else {field: "" for field in IMAGE_FIELDS}


def write_csv(rows, fields, path):
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="process at most this many rows (0 = all)")
    parser.add_argument("--delay", type=float, default=1.0, help="seconds between Commons requests")
    parser.add_argument("--resume", action="store_true", help="continue using an existing output file")
    args = parser.parse_args()
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        source_rows = list(reader)
        base_fields = list(reader.fieldnames or [])
    fields = base_fields + [f for f in IMAGE_FIELDS if f not in base_fields]
    existing = {}
    if args.resume and OUTPUT.exists():
        with OUTPUT.open(encoding="utf-8-sig", newline="") as stream:
            existing = {(r.get("Record ID") or ""): r for r in csv.DictReader(stream)}
    rows = [dict(existing.get((r.get("Record ID") or ""), {}), **r) for r in source_rows]
    targets = rows[:args.limit] if args.limit else rows
    for index, row in enumerate(targets, start=1):
        if row.get("wikimedia_thumb_url") or row.get("wikimedia_file"):
            continue
        try:
            row.update(find_image(row.get("Name of Plant", "")))
            print(f"{index}/{len(targets)} {row.get('Name of Plant','')}: {'matched' if row.get('wikimedia_thumb_url') else 'no confident title match'}", flush=True)
        except Exception as exc:
            print(f"{index}/{len(targets)} {row.get('Name of Plant','')}: ERROR {exc}", flush=True)
        if index % 50 == 0 or index == len(targets):
            write_csv(rows, fields, OUTPUT)
        if index != len(targets):
            time.sleep(max(0.0, args.delay))
    write_csv(rows, fields, OUTPUT)
    matched = sum(bool(row.get("wikimedia_thumb_url")) for row in rows)
    print(f"Saved {OUTPUT} ({len(rows)} rows; {matched} rows with Commons thumbnails).")


if __name__ == "__main__":
    main()
