import os
import warnings
import pandas as pd
import requests

warnings.filterwarnings("ignore")

PERENUAL_API_KEY = os.getenv("PERENUAL_API_KEY", "")

INDIAN_HERBAL_AND_CULTURAL_DATA = {
    "Mangifera indica": {
        "indian_name": "Aam (आम) / Amra",
        "herbal_properties": "Rich in antioxidants (mangiferin) and Vitamin C; in Ayurveda, unripe fruit is cooling for heat stroke, ripe fruit nourishes tissues, and leaves/bark act as astringents for gut and oral health.",
        "indian_cultural_belief": "Considered sacred and auspicious; mango leaves (Toran) are hung on doorways during festivals and weddings to invite prosperity, purity, and positive energy.",
    },
    "Azadirachta indica": {
        "indian_name": "Neem (नीम) / Nimba",
        "herbal_properties": "Potent antibacterial, antifungal, antiviral, and blood-purifying herb; used in Ayurveda for skin disorders, oral hygiene (datun), immunity, and natural pest control.",
        "indian_cultural_belief": "Revered as 'Sarva Roga Nivarini' (curer of all ailments) and associated with Goddess Shitala; planted near homes to purify air and ward off negative energy and illness.",
    },
    "Ocimum tenuiflorum": {
        "indian_name": "Tulsi (तुलसी) / Holy Basil",
        "herbal_properties": "Adaptogenic, antimicrobial, and anti-inflammatory; widely used in Ayurveda to relieve cough, cold, respiratory congestion, stress, and boost immunity.",
        "indian_cultural_belief": "Worshipped as an earthly manifestation of Goddess Lakshmi/Vrinda; grown in household courtyards (Tulsi Vrindavan) and watered daily for spiritual purity, harmony, and protection.",
    },
}


def get_gbif_data(species_name):
    search_url = "https://api.gbif.org/v1/species/search"
    params = {
        "q": species_name,
        "rank": "SPECIES",
        "limit": 1,
    }

    try:
        response = requests.get(search_url, params=params, timeout=10)
        response.raise_for_status()
        results = response.json().get("results", [])
        if not results:
            return {}
    except requests.RequestException:
        return {}

    species = results[0]
    usage_key = species.get("key")

    image_url = None
    if usage_key:
        try:
            media_url = f"https://api.gbif.org/v1/species/{usage_key}/media"
            media_res = requests.get(media_url, params={"limit": 5}, timeout=10)
            for item in media_res.json().get("results", []):
                if item.get("type") == "StillImage" and item.get("identifier"):
                    image_url = item.get("identifier")
                    break
        except requests.RequestException:
            pass

    return {
        "scientific_name": species.get("canonicalName"),
        "family": species.get("family"),
        "gbif_image_url": image_url,
        "gbif_key": usage_key,
    }


def get_perenual_care(species_name, api_key):
    list_url = "https://perenual.com/api/v2/species-list"
    params = {
        "key": api_key,
        "q": species_name,
    }

    try:
        res = requests.get(list_url, params=params, timeout=10)
        res.raise_for_status()
        items = res.json().get("data", [])
        if not items:
            return {}
    except requests.RequestException:
        return {}

    plant = items[0]
    plant_id = plant.get("id")

    sunlight_list = plant.get("sunlight", [])
    sunlight_str = ", ".join(sunlight_list) if isinstance(sunlight_list, list) else sunlight_list

    default_img = plant.get("default_image") or {}
    perenual_img = default_img.get("original_url") or default_img.get("regular_url")

    care_data = {
        "common_name": plant.get("common_name"),
        "watering": plant.get("watering"),
        "sunlight": sunlight_str,
        "pruning_months": None,
        "hardiness_zone": None,
        "soil": None,
        "perenual_image_url": perenual_img,
    }

    if plant_id:
        try:
            detail_url = f"https://perenual.com/api/v2/species/details/{plant_id}"
            detail_res = requests.get(detail_url, params={"key": api_key}, timeout=10)
            if detail_res.status_code == 200:
                details = detail_res.json()

                hardiness = details.get("hardiness") or {}
                min_z = hardiness.get("min")
                max_z = hardiness.get("max")
                if min_z and max_z:
                    care_data["hardiness_zone"] = f"{min_z} - {max_z}"

                pruning = details.get("pruning_month") or []
                if isinstance(pruning, list) and pruning:
                    care_data["pruning_months"] = ", ".join(pruning)

                soil_list = details.get("soil") or []
                if isinstance(soil_list, list) and soil_list:
                    care_data["soil"] = ", ".join(soil_list)
        except requests.RequestException:
            pass

    return care_data


def build_gardener_dataset(species_list, api_key):
    records = []
    for name in species_list:
        gbif_info = get_gbif_data(name)
        care_info = get_perenual_care(name, api_key)
        cultural_info = INDIAN_HERBAL_AND_CULTURAL_DATA.get(name, {})

        combined = {
            "common_name": care_info.get("common_name") or name,
            "indian_name": cultural_info.get("indian_name", "N/A"),
            "scientific_name": gbif_info.get("scientific_name") or name,
            "family": gbif_info.get("family"),
            "watering": care_info.get("watering"),
            "sunlight": care_info.get("sunlight"),
            "soil": care_info.get("soil"),
            "pruning_months": care_info.get("pruning_months"),
            "hardiness_zone": care_info.get("hardiness_zone"),
            "herbal_properties": cultural_info.get("herbal_properties", "N/A"),
            "indian_cultural_belief": cultural_info.get("indian_cultural_belief", "N/A"),
            "image_url": care_info.get("perenual_image_url") or gbif_info.get("gbif_image_url"),
            "gbif_key": gbif_info.get("gbif_key"),
        }
        records.append(combined)

    return pd.DataFrame(records)


species_list = [
    "Mangifera indica",
    "Azadirachta indica",
    "Ocimum tenuiflorum",
]

df = build_gardener_dataset(species_list, PERENUAL_API_KEY)
print(df[["indian_name", "scientific_name", "watering", "sunlight", "herbal_properties", "indian_cultural_belief"]])
df.to_csv("gardener_plant_guide.csv", index=False)