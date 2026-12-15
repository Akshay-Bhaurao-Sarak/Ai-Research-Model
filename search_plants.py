"""Stream matches from the guide and bulk catalogue without loading either into RAM."""
import csv
import json
import sys
from pathlib import Path

LOCAL = {
    "Mangifera indica": ("Mango", "Mango.jpeg"),
    "Azadirachta indica": ("Neem", "Neem Tree.jpeg"),
    "Ocimum tenuiflorum": ("Tulsi", "tulsi.jpeg"),
}
ROOT = Path(__file__).parent


def search(query, page):
    terms = query.casefold().split()
    hits = []
    total = 0
    for filename in ("gardener_plant_guide.csv", "crop_guide.csv", "plants_bulk_dataset.csv", "ultimate_plant_data.csv"):
        with (ROOT / filename).open(encoding="utf-8-sig", newline="") as stream:
            for source_row in csv.DictReader(stream):
                row = source_row
                if filename == "ultimate_plant_data.csv":
                    row = {
                        "common_name": source_row.get("Name of Plant", ""),
                        "scientific_name": source_row.get("Name of Plant", ""),
                        "family": source_row.get("Category", ""),
                        "watering": source_row.get("Watering by season • estimates", ""),
                        "sunlight": source_row.get("Growing season", ""),
                        "soil": source_row.get("Suitable soil • reference", ""),
                        "native_region": source_row.get("Reported growing or wild regions", ""),
                        "description": source_row.get("Description • supplied notes", ""),
                        "fruit_photo": source_row.get("Fruit photo", ""),
                        "plant_photo": source_row.get("Plant photo", ""),
                        "source_record": source_row.get("Record ID", ""),
                    }
                name = row["scientific_name"]
                if name in LOCAL:
                    row["common_name"], row["photo"] = LOCAL[name]
                text = " ".join(row.get(k, "") for k in
                                ("common_name", "scientific_name", "indian_name", "family")).casefold()
                if "apple" in terms and "apple" not in text.split():
                    continue
                if not all(term in text for term in terms):
                    continue
                if (page - 1) * 12 <= total < page * 12:
                    row.pop("image_url", None)
                    hits.append(row)
                total += 1
    return dict(hits=hits, total=total)


if __name__ == "__main__":
    print(json.dumps(search(sys.argv[1], int(sys.argv[2]))))
