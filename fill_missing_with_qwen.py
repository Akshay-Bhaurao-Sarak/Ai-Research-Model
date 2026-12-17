"""Infer only missing botanical attributes with local Ollama Qwen; never overwrite source fields.

Examples:
  python3 fill_missing_with_qwen.py --limit 20
  python3 fill_missing_with_qwen.py --resume
"""
import argparse
import csv
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "ultimate_plant_data_wikimedia.csv"
FALLBACK_INPUT = ROOT / "ultimate_plant_data.csv"
OUTPUT = ROOT / "ultimate_plant_data_enriched.csv"
MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
OLLAMA = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
MISSING = {"", "unknown", "no data available", "n/a", "na", "null", "none"}
SOURCE_FIELDS = {
    "suitable_soil": "Suitable soil • reference",
    "growing_season": "Growing season",
    "height_estimate": "Height • reference",
    "soil_ph_class": "Soil pH class • reference",
}
OUTPUT_FIELDS = ["qwen_entity_kind", "qwen_is_fruiting", "qwen_suitable_soil",
                 "qwen_growing_season", "qwen_height_estimate", "qwen_soil_ph_class",
                 "qwen_inferred_fields"]
ALLOWED_KINDS = {"Fruit", "Vegetable", "Herb", "Shrub", "Tree", "Ornamental", "Wild flora", "Unknown"}


def missing(value):
    return str(value or "").strip().casefold() in MISSING


def infer(row, wanted):
    existing = {
        "name": row.get("Name of Plant", ""),
        "description": row.get("Description • supplied notes", ""),
        "category": row.get("Category", ""),
        "group": row.get("Group • as supplied", ""),
        "local_names": row.get("Local / base names", ""),
        "region": row.get("Reported growing or wild regions", ""),
    }
    instructions = (
        "Infer only the requested missing fields from the supplied plant identity and notes. "
        "Return a single JSON object and no prose. Do not claim certainty beyond the evidence. "
        "Use \"Unknown\" when unsupported. entity_kind must be one of: "
        "Fruit, Vegetable, Herb, Shrub, Tree, Ornamental, Wild flora, Unknown. "
        "is_fruiting must be true, false, or null when unknown. Other requested fields must be short strings. "
        "These are model estimates, not verified botanical facts.\n"
        f"Requested keys: {json.dumps(wanted)}\nPlant record: {json.dumps(existing, ensure_ascii=False)}"
    )
    request = urllib.request.Request(
        OLLAMA + "/api/generate",
        data=json.dumps({"model": MODEL, "prompt": instructions, "stream": False,
                         "think": False, "format": "json", "options": {"temperature": 0}}).encode(),
        headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.loads(response.read())
    data = json.loads(result.get("response", "{}"))
    if not isinstance(data, dict):
        raise ValueError("Model response was not a JSON object")
    clean = {}
    for key in wanted:
        value = data.get(key)
        if key == "entity_kind":
            clean[key] = value if value in ALLOWED_KINDS else "Unknown"
        elif key == "is_fruiting":
            clean[key] = value if isinstance(value, bool) else "Unknown"
        else:
            clean[key] = str(value).strip() if value is not None else "Unknown"
            if missing(clean[key]):
                clean[key] = "Unknown"
    return clean


def write_csv(rows, fields):
    temp = OUTPUT.with_suffix(".csv.tmp")
    with temp.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)
    temp.replace(OUTPUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="process at most this many rows (0 = all)")
    parser.add_argument("--resume", action="store_true", help="resume from existing enriched output")
    args = parser.parse_args()
    input_path = INPUT if INPUT.exists() else FALLBACK_INPUT
    with input_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        source_rows = list(reader)
        fields = list(reader.fieldnames or [])
    existing = {}
    if args.resume and OUTPUT.exists():
        with OUTPUT.open(encoding="utf-8-sig", newline="") as stream:
            existing = {(r.get("Record ID") or ""): r for r in csv.DictReader(stream)}
    fields += [name for name in OUTPUT_FIELDS if name not in fields]
    rows = [dict(existing.get(r.get("Record ID", ""), {}), **r) for r in source_rows]
    targets = rows[:args.limit] if args.limit else rows
    processed = 0
    for index, row in enumerate(targets, 1):
        try:
            attempted = set(json.loads(row.get("qwen_inferred_fields") or "[]"))
        except (TypeError, ValueError):
            attempted = set()
        wanted = []
        if missing(row.get("qwen_entity_kind")) and "entity_kind" not in attempted: wanted.append("entity_kind")
        if missing(row.get("qwen_is_fruiting")) and "is_fruiting" not in attempted: wanted.append("is_fruiting")
        for key, column in SOURCE_FIELDS.items():
            qwen_key = "qwen_" + key
            if missing(row.get(column)) and missing(row.get(qwen_key)) and key not in attempted:
                wanted.append(key)
        if not wanted:
            continue
        try:
            values = infer(row, wanted)
            inferred = json.loads(row.get("qwen_inferred_fields") or "[]")
            for key, value in values.items():
                out_key = "qwen_" + key
                row[out_key] = json.dumps(value) if isinstance(value, bool) else value
                inferred.append(key)
            row["qwen_inferred_fields"] = json.dumps(sorted(set(inferred)))
            processed += 1
            print(f"{index}/{len(targets)} {row.get('Name of Plant','')}: inferred {', '.join(wanted)}", flush=True)
        except Exception as exc:
            print(f"{index}/{len(targets)} {row.get('Name of Plant','')}: ERROR {exc}", flush=True)
        if processed and (processed % 5 == 0 or index == len(targets)):
            write_csv(rows, fields)
    write_csv(rows, fields)
    print(f"Saved {OUTPUT}; {processed} rows queried this run. All original source columns were preserved.")


if __name__ == "__main__":
    main()
