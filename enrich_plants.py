"""Apply user-supplied heuristic labels. These are unverified training candidates."""
import csv
from pathlib import Path
from tempfile import NamedTemporaryFile

import psutil

FIELDS = ["recommended_npk", "artificial_fertilizers", "secondary_micronutrients", "feeding_schedule"]
FLOWERS = ("mango", "tomato", "pepper", "citrus", "rose", "hibiscus", "berry", "apple", "guava", "banana", "marigold", "jasmine")
DRY = ("cactus", "aloe", "succulent", "agave", "jade", "snake plant")
LEAVES = ("basil", "tulsi", "mint", "spinach", "fern", "palm", "monstera", "pothos", "grass", "bamboo")
TREES = ("tree", "oak", "pine", "neem", "ficus", "banyan", "maple")

PROFILES = [
    ("10-26-26 or 13-0-45 (Potassium Nitrate)",
     "DAP (Diammonium Phosphate) + SOP (Sulfate of Potash)",
     "Calcium Nitrate + Boron + Zinc Sulfate",
     "Every 15-20 days during bud & fruiting stage"),
    ("5-10-10 (Low-Nitrogen Cactus Formula)",
     "Diluted Single Superphosphate (SSP) + Potassium Sulfate",
     "Magnesium Sulfate (Epsom Salt) + Calcium",
     "Once every 45-60 days in spring/summer only"),
    ("28-14-14 or 46-0-0 (Urea - Light Dose)",
     "Urea / Ammonium Sulfate + Balanced 19-19-19",
     "Chelated Iron (Fe-EDTA) + Magnesium Sulfate",
     "Every 20-30 days during active leafy growth"),
    ("14-14-14 Slow-Release Coated Granules",
     "DAP + Muriate of Potash (MOP) + Neem Cake",
     "Gypsum (Calcium + Sulfur) + Zinc Sulfate",
     "Twice a year (Pre-monsoon & Post-monsoon)"),
    ("19-19-19 (Balanced Water-Soluble NPK)",
     "Balanced NPK 19-19-19 + Vermicompost",
     "Seaweed Micronutrient Mix (Fe, Zn, Mn, B)",
     "Every 30 days during active growth"),
]


def assign_fertilizer_profile(row):
    name = (row.get("common_name") or "").lower()
    watering = (row.get("watering") or "").lower()
    cycle = (row.get("cycle") or "").lower()
    if any(word in name for word in FLOWERS):
        return PROFILES[0]
    if "minimum" in watering or any(word in name for word in DRY):
        return PROFILES[1]
    if any(word in name for word in LEAVES):
        return PROFILES[2]
    if "perennial" in cycle and any(word in name for word in TREES):
        return PROFILES[3]
    return PROFILES[4]


def enrich_large_dataset(input_csv, output_csv, chunksize=5000):
    target = Path(output_csv)
    if Path(input_csv).resolve() == target.resolve() or chunksize < 1:
        raise ValueError("Use distinct files and a positive batch size")
    process = psutil.Process()
    total = 0
    with open(input_csv, encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        fields = reader.fieldnames
        if not fields or set(fields).intersection(FIELDS):
            raise ValueError("Expected a header without fertilizer columns")
        temp = NamedTemporaryFile("w", dir=target.parent, encoding="utf-8", newline="", delete=False)
        try:
            with temp:
                writer = csv.DictWriter(temp, fieldnames=fields + FIELDS)
                writer.writeheader()
                for total, row in enumerate(reader, 1):
                    row.update(zip(FIELDS, assign_fertilizer_profile(row)))
                    writer.writerow(row)
                    if total % chunksize == 0:
                        temp.flush()
                        print(f"{total} rows | RSS {process.memory_info().rss/2**20:.1f} MiB")
            Path(temp.name).replace(target)
        finally:
            Path(temp.name).unlink(missing_ok=True)
    print(f"Saved {total} rows to {target} | RSS {process.memory_info().rss/2**20:.1f} MiB")


if __name__ == "__main__":
    enrich_large_dataset("plants_bulk_dataset.csv", "plants_enriched_dataset.csv")
