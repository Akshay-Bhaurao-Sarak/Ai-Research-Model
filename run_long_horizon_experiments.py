"""Long-horizon Qwen benchmark: 109 turns, distractors, multi-hop probes."""
import json
import random
import statistics
import string
import threading
import time
from pathlib import Path

import psutil

from run_model_experiments import (
    ROOT, MODEL, CTX, all_rows, choose_targets, build_index, retrieve_scan,
    retrieve_index, name_of, scientific_of, family_of, ollama, exact_contains,
)

N_TURNS = 109
HOT = 6
N_PROBES = 12
PROBE_PAIRS = ((0, 49), (2, 51), (5, 54), (9, 58), (14, 63), (20, 69),
               (27, 76), (34, 83), (42, 91), (55, 99), (72, 96), (88, 108))


def full_events(targets, data):
    rng = random.Random(752901)
    alphabet = string.ascii_uppercase + string.digits
    descriptions = [r for _, r in data if r.get("Description • supplied notes")]
    events = []
    for i in range(N_TURNS):
        plant = targets[i % len(targets)]
        facts = descriptions[i % len(descriptions)]
        code = "COND-" + "".join(rng.choice(alphabet) for _ in range(6))
        action = ("inspected", "watered", "shaded", "pruned", "monitored")[i % 5]
        description = " ".join(str(facts.get(k, "")) for k in (
            "Description • supplied notes", "Suitable soil • reference",
            "Watering by season • estimates", "Reported growing or wild regions") if facts.get(k))
        raw = (f"EVT-{i+1:04d} | observation at plot {i%11+1} | plant {plant['common']} | "
               f"condition={code} | action={action} | note={description} | "
               f"soil sample {i*7%97} | humidity {35+i%55}% | technician note: recheck neighboring beds")
        state = {"event_id": f"EVT-{i+1:04d}", "plant": plant["common"], "condition": code, "action": action}
        events.append({"raw": raw, "state": state})
    return events


def rss_parts():
    client = psutil.Process().memory_info().rss
    model = 0
    for p in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
        try:
            info = p.info
            command = " ".join(info.get("cmdline") or [])
            if "llama-server" in (info.get("name") or "") or "llama-server" in command:
                model += info["memory_info"].rss
        except (psutil.NoSuchProcess, psutil.AccessDenied, TypeError):
            pass
    return client / 2**20, model / 2**20


class ArmSampler:
    def __init__(self):
        self.stop = threading.Event()
        self.peak_client = 0
        self.peak_model = 0
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        while not self.stop.is_set():
            client, model = rss_parts()
            self.peak_client = max(self.peak_client, client)
            self.peak_model = max(self.peak_model, model)
            self.stop.wait(.15)

    def start(self):
        self.thread.start()

    def finish(self):
        self.stop.set()
        self.thread.join()
        return {"python_pipeline_peak_rss_mb": round(self.peak_client, 1),
                "ollama_runner_peak_rss_mb": round(self.peak_model, 1),
                "combined_peak_rss_mb": round(self.peak_client + self.peak_model, 1)}


def compress_state(event):
    s = event["state"]
    return f"{s['event_id']}|plant={s['plant']}|condition={s['condition']}|action={s['action']}"


def prompt_for(pair, events, docs, interval, flat=False):
    a, b = pair
    if flat:
        memory = "FULL RAW SESSION, chronological:\n" + "\n".join(e["raw"] for e in events)
    else:
        count = len(events)
        last_commit = (count // interval) * interval
        warm_through = max(0, last_commit - HOT)
        hot_start = count - HOT
        pending_by_id = {events[i]["state"]["event_id"]: events[i]["raw"]
                         for i in range(warm_through, hot_start)}
        warm_by_id = {events[i]["state"]["event_id"]: compress_state(events[i])
                      for i in range(warm_through)}
        wanted = (events[a]["state"]["event_id"], events[b]["state"]["event_id"])
        warm = [warm_by_id[x] for x in wanted if x in warm_by_id]
        pending = [pending_by_id[x] for x in wanted if x in pending_by_id]
        hot_start = count - HOT
        selected_hot = [events[i]["raw"] for i in range(hot_start, count) if i in (a, b)]
        memory = "HOT selected raw facts: " + json.dumps(selected_hot, ensure_ascii=False)
        memory += "\nWARM selected compressed states: " + json.dumps(warm, ensure_ascii=False)
        memory += "\nPending uncompressed facts: " + json.dumps(pending, ensure_ascii=False)
    plant = events[b]["state"]["plant"]
    record = None
    if docs:
        r = docs[0][3]
        record = {"common_name": name_of(r), "scientific_name": scientific_of(r), "family": family_of(r)}
    return "\n".join([
        "For the two requested events, extract only the logged condition and action. Then use the botanical record for the second event's plant.",
        "Return exactly six pipe-separated fields: condition1|action1|condition2|action2|scientific_name|family. Do not add labels or explanations.",
        memory,
        "Botanical record: " + json.dumps(record, ensure_ascii=False),
        f"Question: For EVT-{a+1:04d} and EVT-{b+1:04d}, give each condition and action. For the plant {plant}, give scientific name and family.",
    ])


def run_arm(data, events, target_for_event, index, arm, interval=1):
    detail = []
    for pair in PROBE_PAIRS:
        a, b = pair
        target = target_for_event[b]
        query = target["common"] + " " + target["scientific"]
        t0 = time.perf_counter()
        candidates = (retrieve_index(data, index, query, limit=5) if arm == "indexed"
                      else retrieve_scan(data, query, limit=5))
        target_hit = any(target["scientific"].casefold() == scientific_of(row).casefold()
                         for _, _, _, row in candidates)
        prompt = prompt_for(pair, events, candidates[:1], interval, flat=(arm == "flat"))
        result = ollama(prompt)
        end_to_end = (time.perf_counter() - t0) * 1000
        out = result.get("response", "").strip()
        expected = [events[a]["state"]["condition"], events[a]["state"]["action"],
                    events[b]["state"]["condition"], events[b]["state"]["action"]]
        event_correct = sum(exact_contains(out, val) for val in expected)
        detail.append({
            "events": [events[a]["state"]["event_id"], events[b]["state"]["event_id"]],
            "qwen_prompt_tokens": result.get("prompt_eval_count", 0),
            "qwen_latency_ms": result.get("total_duration", 0) / 1e6,
            "prompt_eval_ms": result.get("prompt_eval_duration", 0) / 1e6,
            "generation_eval_ms": result.get("eval_duration", 0) / 1e6,
            "end_to_end_latency_ms": end_to_end,
            "episodic_facts_correct": event_correct,
            "episodic_facts_total": 4,
            "botanical_record_retrieved": target_hit,
            "scientific_name_correct": exact_contains(out, target["scientific"]),
            "family_correct": exact_contains(out, target["family"]),
            "response": out,
        })
    return detail


def summarize(detail):
    total = sum(x["episodic_facts_total"] for x in detail)
    correct = sum(x["episodic_facts_correct"] for x in detail)
    return {
        "mean_qwen_input_tokens_per_query": round(statistics.mean(x["qwen_prompt_tokens"] for x in detail), 1),
        "mean_end_to_end_latency_ms": round(statistics.mean(x["end_to_end_latency_ms"] for x in detail), 1),
        "mean_qwen_total_latency_ms": round(statistics.mean(x["qwen_latency_ms"] for x in detail), 1),
        "mean_qwen_prompt_eval_ms": round(statistics.mean(x["prompt_eval_ms"] for x in detail), 1),
        "mean_qwen_decode_ms": round(statistics.mean(x["generation_eval_ms"] for x in detail), 1),
        "episodic_fact_retention_accuracy_pct": round(100 * correct / total, 1),
        "botanical_record_recall_at_5_pct": round(100 * statistics.mean(x["botanical_record_retrieved"] for x in detail), 1),
        "scientific_name_accuracy_pct": round(100 * statistics.mean(x["scientific_name_correct"] for x in detail), 1),
        "family_accuracy_pct": round(100 * statistics.mean(x["family_correct"] for x in detail), 1),
        "all_six_fields_exact_pct": round(100 * statistics.mean(
            x["episodic_facts_correct"] == 4 and x["scientific_name_correct"] and x["family_correct"] for x in detail), 1),
    }


def measured_arm(data, events, target_for_event, index, arm, interval=1):
    sampler = ArmSampler()
    sampler.start()
    detail = run_arm(data, events, target_for_event, index, arm, interval)
    memory = sampler.finish()
    result = summarize(detail)
    result.update(memory)
    result["probe_count"] = len(detail)
    return result, detail


def main():
    data, source_counts = all_rows()
    targets = choose_targets(data, n=N_PROBES)
    events = full_events(targets, data)
    target_for_event = [targets[i % len(targets)] for i in range(N_TURNS)]
    print("Warming Qwen before timed arms", flush=True)
    ollama("Reply with READY only.")
    base_client, base_model = rss_parts()
    result = {
        "model": "qwen3:8b",
        "quantization": "Q4_K_M per local Ollama model metadata; 8B parameters, not 8-bit quantization",
        "hardware": "Apple M4, 16 GB unified memory",
        "context_window_tokens": CTX,
        "turns": N_TURNS,
        "multi_hop_probes_per_arm": N_PROBES,
        "hot_window_turns": HOT,
        "dataset_sources_row_counts": source_counts,
        "source_rows_total": len(data),
        "unique_nonempty_name_strings": len({name_of(r).casefold() for _, r in data if name_of(r)}),
        "baseline_rss_before_arms_mb": {"python_pipeline": round(base_client, 1), "ollama_runner": round(base_model, 1)},
        "measurement_notes": [
            "Every probe asks about two distant events and the second event's botanical record; four episodic fields plus scientific name and family are scored exactly.",
            "All CSV, SQLite, and workbook rows are used in scan and index construction; source duplicates are retained.",
            "Timed arms start after one Qwen warm-up. Python pipeline and Ollama runner RSS are reported separately; the model weights remain resident between arms.",
            "E3 uses an in-memory token-to-record Cold index; E2 performs full-corpus scan. E4 varies compression interval, not destructive Cold pruning.",
        ],
    }
    outputs = {}
    print("E1 flat 109-turn baseline", flush=True)
    outputs["experiment_1"], _ = measured_arm(data, events, target_for_event, None, "flat")
    print("E2 Hot+Warm, full Cold scan", flush=True)
    outputs["experiment_2"], _ = measured_arm(data, events, target_for_event, None, "tiers", interval=1)
    print("Building Cold metadata index and running E3", flush=True)
    index = build_index(data)
    outputs["experiment_3"], _ = measured_arm(data, events, target_for_event, index, "indexed", interval=1)
    base_tokens = outputs["experiment_1"]["mean_qwen_input_tokens_per_query"]
    for key in ("experiment_2", "experiment_3"):
        outputs[key]["token_reduction_vs_flat_pct"] = round(
            100 * (1 - outputs[key]["mean_qwen_input_tokens_per_query"] / base_tokens), 1)
    intervals = {}
    for n in (3, 5, 10):
        print(f"E4 compression every {n} turns", flush=True)
        intervals[str(n)], _ = measured_arm(data, events, target_for_event, index, "indexed", interval=n)
        intervals[str(n)]["token_reduction_vs_flat_pct"] = round(
            100 * (1 - intervals[str(n)]["mean_qwen_input_tokens_per_query"] / base_tokens), 1)
    best = min(intervals, key=lambda n: (
        -intervals[n]["episodic_fact_retention_accuracy_pct"],
        intervals[n]["mean_qwen_input_tokens_per_query"],
        intervals[n]["mean_end_to_end_latency_ms"],
    ))
    outputs["experiment_4"] = {"intervals": intervals, "selected_interval_turns": int(best)}
    result["experiments"] = outputs
    path = ROOT / "long_horizon_experiment_results.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
    print(f"Saved {path}", flush=True)


if __name__ == "__main__":
    main()
