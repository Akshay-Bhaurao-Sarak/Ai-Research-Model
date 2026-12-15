"""Resume paginated imports in SQLite and publish a streaming CSV snapshot."""
import argparse
import csv
import os
from pathlib import Path
import sqlite3
import time

import psutil
import requests

FIELDS = "source id common_name scientific_name watering sunlight cycle image_url family".split()


def fetch(session, source, cursor):
    if source == "perenual":
        url = "https://perenual.com/api/v2/species-list"
        key = os.getenv("PERENUAL_API_KEY")
        if not key:
            raise ValueError("Set PERENUAL_API_KEY")
        params = dict(key=key, page=cursor)
    else:
        url = "https://api.gbif.org/v1/species/search"
        params = dict(highertaxonKey=6, rank="SPECIES", status="ACCEPTED",
                      datasetKey="d7dddbf4-2cf0-4f39-9b2a-bb099caae36c",
                      limit=1000, offset=cursor)
    response = session.get(url, params=params, timeout=30)
    if response.status_code != 200:
        raise ValueError(f"HTTP {response.status_code}")
    data = response.json()
    if source == "perenual":
        rows = data["data"]
        if int(data["current_page"]) != cursor:
            raise ValueError("Unexpected page")
        following = cursor + 1 if cursor < int(data["last_page"]) else None
    else:
        rows = data["results"]
        if data["offset"] != cursor or type(data["endOfRecords"]) is not bool:
            raise ValueError("Unexpected GBIF pagination")
        following = None if data["endOfRecords"] else cursor + len(rows)
    if not isinstance(rows, list) or (not rows and following is not None):
        raise ValueError("Invalid page")
    return rows, following


def normalize(source, plant):
    if source == "gbif":
        return (source, plant["key"], None, plant.get("canonicalName") or
                plant.get("scientificName"), None, None, None, None, plant.get("family"))
    name = plant.get("scientific_name") or ""
    sun = plant.get("sunlight")
    image = plant.get("default_image") or {}
    return (source, plant["id"], plant.get("common_name"),
            name[0] if isinstance(name, list) else name, plant.get("watering"),
            ", ".join(sun) if isinstance(sun, list) else sun, plant.get("cycle"),
            image.get("regular_url") or image.get("original_url"), plant.get("family"))


def ingest(db, session, source, pages, delay):
    db.execute("""CREATE TABLE IF NOT EXISTS plants (
        source TEXT NOT NULL, id INTEGER NOT NULL, common_name, scientific_name,
        watering, sunlight, cycle, image_url, family, PRIMARY KEY(source,id))""")
    db.execute("CREATE TABLE IF NOT EXISTS progress (source TEXT PRIMARY KEY, cursor INTEGER)")
    state = db.execute("SELECT cursor FROM progress WHERE source=?", (source,)).fetchone()
    cursor = state[0] if state else int(source == "perenual")
    process = psutil.Process()
    for i in range(pages):
        if cursor is None:
            break
        if i:
            time.sleep(delay)
        try:
            rows, following = fetch(session, source, cursor)
            with db:
                db.executemany("INSERT OR REPLACE INTO plants VALUES (?,?,?,?,?,?,?,?,?)",
                               (normalize(source, row) for row in rows))
                db.execute("INSERT OR REPLACE INTO progress VALUES (?,?)", (source, following))
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError,
                sqlite3.Error) as exc:
            # Request exceptions can contain the API key in the URL.
            reason = str(exc) if type(exc) is ValueError else type(exc).__name__
            raise SystemExit(f"Stopped at {source} {cursor} ({reason}). Rerun to resume.") from None
        print(f"{source} {cursor} | {len(rows)} records | RSS {process.memory_info().rss/2**20:.1f} MiB",
              flush=True)
        cursor = following


def export(db, path):
    temp = path.with_suffix(".csv.tmp")
    with temp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        writer.writerows(db.execute("SELECT * FROM plants ORDER BY source,id"))
    temp.replace(path)
    print(path, db.execute("SELECT count(*) FROM plants").fetchone()[0], "rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=["perenual", "gbif"], default="perenual")
    parser.add_argument("--pages", type=int, default=20, help="Maximum pages this run, 0 exports only")
    args = parser.parse_args()
    with sqlite3.connect("plants_bulk_dataset.sqlite3") as db, requests.Session() as session:
        try:
            ingest(db, session, args.source, args.pages, 0.5)
        finally:
            export(db, Path("plants_bulk_dataset.csv"))
