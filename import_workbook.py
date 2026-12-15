"""Convert the local Ultimate plant data workbook into a searchable CSV."""
import csv
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).parent
WORKBOOK = ROOT / "Ultimate plant data.xlsx"
OUTPUT = ROOT / "ultimate_plant_data.csv"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def cell_value(cell, shared):
    inline = cell.find("m:is", NS)
    if inline is not None:
        return "".join(inline.itertext()).strip()
    value = cell.find("m:v", NS)
    if value is None or value.text is None:
        return ""
    raw = value.text
    if cell.get("t") == "s":
        return shared[int(raw)]
    return raw


def main():
    with zipfile.ZipFile(WORKBOOK) as archive:
        shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        shared = ["".join(item.itertext()).strip() for item in shared_root.findall("m:si", NS)]
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        rows = sheet.findall(".//m:sheetData/m:row", NS)
        header = [cell_value(cell, shared) for cell in rows[1].findall("m:c", NS)]
        header = [value or f"column_{index}" for index, value in enumerate(header)]
        records = []
        for row in rows[2:]:
            values = [cell_value(cell, shared) for cell in row.findall("m:c", NS)]
            values.extend([""] * (len(header) - len(values)))
            record = dict(zip(header, values[:len(header)]))
            if record.get("Name of Plant"):
                records.append(record)
    with OUTPUT.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    print(f"Imported {len(records)} records into {OUTPUT}")


if __name__ == "__main__":
    main()
