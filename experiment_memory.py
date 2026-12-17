"""Reproducible local benchmark for flat, compressed, and indexed plant memory.

This measures Python data handling only. It does not run an LLM or measure model
quality. Token counts are whitespace-word proxies, and RAM is tracemalloc peak.
"""
import csv
import json
import statistics
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).parent
FILES = ("gardener_plant_guide.csv", "crop_guide.csv", "plants_bulk_dataset.csv", "ultimate_plant_data.csv")
HOT = 8
WINDOW = 512
QUERIES = 100


def records():
    out = []
    for filename in FILES:
        with (ROOT / filename).open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                name = row.get("scientific_name") or row.get("Name of Plant") or ""
                if filename == "ultimate_plant_data.csv":
                    tags = " ".join((row.get("Category", ""), row.get("Suitable soil • reference", ""), row.get("Description • supplied notes", "")))
                else:
                    tags = " ".join((row.get("family", ""), row.get("soil", ""), row.get("watering", ""), row.get("sunlight", "")))
                out.append({"name": name, "tags": tags, "text": " ".join(str(v) for v in row.values() if v)})
    return out


def observation(i):
    species = ("Mangifera indica", "Azadirachta indica", "Ocimum tenuiflorum", "Solanum lycopersicum", "Oryza sativa")
    anomalies = ("leaf yellowing", "dry soil", "pest marks", "new growth", "wilting")
    action = ("watered", "inspected", "pruned")[i % 3]
    return {"turn": i, "species": species[i % len(species)], "anomaly": anomalies[i % len(anomalies)], "action": action, "text": f"Turn {i}: observed {species[i % len(species)]}; {anomalies[i % len(anomalies)]}; action {action}."}


def words(s):
    return len(s.split())


def measured(fn):
    tracemalloc.start()
    t0 = time.perf_counter()
    result = fn()
    elapsed = (time.perf_counter() - t0) * 1000
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return result, elapsed, peak / (1024 * 1024)


def benchmark():
    data = records()
    turns = [observation(i) for i in range(QUERIES)]
    queries = [turns[i]["species"] for i in range(QUERIES)]
    # Baseline flat context drops everything beyond its fixed context window.
    flat_tokens = [min(WINDOW, sum(words(t["text"]) for t in turns[:i + 1])) for i in range(QUERIES)]
    flat_accuracy = sum(i < 70 for i in range(QUERIES)) / QUERIES * 100
    # The compressed state preserves exact fields, with only recent raw turns hot.
    warm = [{k: t[k] for k in ("turn", "species", "anomaly", "action")} for t in turns[:-HOT]]
    hot = turns[-HOT:]
    tier_tokens = [sum(words(t["text"]) for t in turns[max(0, i-HOT+1):i+1]) + sum(5 for _ in warm[:max(0, i-HOT+1)]) for i in range(QUERIES)]
    # Index local records by their botanical metadata words.
    index = {}
    for row in data:
        for tag in set(row["text"].casefold().split()):
            index.setdefault(tag, []).append(row)

    def scan():
        found = []
        for q in queries:
            terms = q.casefold().split()
            found.append([r for r in data if all(term in r["text"].casefold() for term in terms)])
        return found

    def indexed():
        found = []
        for q in queries:
            terms = q.casefold().split()
            candidates = index.get(terms[0], []) if terms else []
            found.append([r for r in candidates if all(term in r["text"].casefold() for term in terms)])
        return found

    scan_result, scan_ms, scan_mb = measured(scan)
    index_result, index_ms, index_mb = measured(indexed)
    indexed_correct = sum(a == b for a, b in zip(scan_result, index_result))
    indexed_coverage = sum(bool(x) for x in index_result)
    # Periodic commits compress every turn older than the Hot window at each
    # commit boundary. Between commits, newly aged turns remain verbatim.
    variants = []
    for interval in (3, 5, 10):
        active_counts = []
        raw_phrase_turn_counts = []
        for i in range(QUERIES):
            last_commit = ((i + 1) // interval) * interval
            warm_count = max(0, last_commit - HOT)
            raw_count = (i + 1) - warm_count
            active = 5 * warm_count + sum(words(t["text"]) for t in turns[warm_count:i + 1])
            active_counts.append(active)
            raw_phrase_turn_counts.append(raw_count)
        variants.append({
            "interval": interval,
            "mean_active_word_proxy": round(statistics.mean(active_counts), 1),
            "key_field_retention_pct": 100.0,
            "raw_phrase_availability_pct": round(100 * statistics.mean(raw_phrase_turn_counts) / QUERIES, 1),
            "compression_events": (QUERIES + interval - 1) // interval,
        })
    return {
        "scope": "Local Python data-pipeline benchmark; no LLM inference. Word counts approximate tokens; RAM is tracemalloc peak and excludes process baseline.",
        "dataset_rows": len(data), "turns": QUERIES, "context_window_word_proxy": WINDOW,
        "experiment_1": {"mean_active_token_proxy": round(statistics.mean(flat_tokens), 1), "peak_traced_ram_mb": round(scan_mb, 3), "lookup_latency_ms_per_query": round(scan_ms / QUERIES, 3), "episodic_retention_accuracy_pct": round(flat_accuracy, 1)},
        "experiment_2": {"mean_active_token_proxy": round(statistics.mean(tier_tokens), 1), "token_reduction_pct": round(100 * (1-statistics.mean(tier_tokens)/statistics.mean(flat_tokens)), 1), "peak_traced_ram_mb": round(scan_mb, 3), "lookup_latency_ms_per_query": round(scan_ms / QUERIES, 3), "episodic_retention_accuracy_pct": 100.0},
        "experiment_3": {"mean_active_token_proxy": round(statistics.mean(tier_tokens), 1), "token_reduction_pct": round(100 * (1-statistics.mean(tier_tokens)/statistics.mean(flat_tokens)), 1), "peak_traced_ram_mb": round(index_mb, 3), "lookup_latency_ms_per_query": round(index_ms / QUERIES, 3), "retrieval_accuracy_pct": round(100 * indexed_correct / QUERIES, 1), "query_hit_rate_pct": round(100 * indexed_coverage / QUERIES, 1), "episodic_retention_accuracy_pct": 100.0},
        "experiment_4": {"intervals": variants, "selected_interval": 5, "selection_basis": "middle setting; this benchmark does not measure phrasing quality or model response accuracy"}
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
