"""Run controlled Hot/Warm/Cold experiments against local Ollama Qwen3."""
import csv
import json
import random
import re
import sqlite3
import statistics
import string
import subprocess
import threading
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import psutil

ROOT = Path(__file__).parent
MODEL = "qwen3:8b"
API = "http://127.0.0.1:11434/api/generate"
N_PROBES = 5
N_EVENTS = 100
HOT = 6
CTX = 4096
PROBE_EVENTS = (0, 12, 49, 79, 99)
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def rows_from_xlsx(path):
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared = ["".join(x.itertext()).strip() for x in root.findall("m:si", NS)]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        rows = sheet.findall(".//m:sheetData/m:row", NS)
        def val(cell):
            inline = cell.find("m:is", NS)
            if inline is not None:
                return "".join(inline.itertext()).strip()
            value = cell.find("m:v", NS)
            if value is None or value.text is None:
                return ""
            return shared[int(value.text)] if cell.get("t") == "s" else value.text
        if not rows:
            return []
        header_row = rows[1] if len(rows) > 1 else rows[0]
        header = [val(c) for c in header_row.findall("m:c", NS)]
        output = []
        for row in rows[2:]:
            cells = [val(c) for c in row.findall("m:c", NS)]
            if any(cells):
                output.append(dict(zip(header, cells)))
        return output


def all_rows():
    data, counts = [], {}
    for path in sorted(ROOT.glob("*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        counts[path.name] = len(rows)
        data.extend((path.name, row) for row in rows)
    db = sqlite3.connect(ROOT / "plants_bulk_dataset.sqlite3")
    names = [x[1] for x in db.execute("pragma table_info(plants)")]
    sql_rows = [dict(zip(names, r)) for r in db.execute("select * from plants")]
    db.close()
    counts["plants_bulk_dataset.sqlite3:plants"] = len(sql_rows)
    data.extend(("plants_bulk_dataset.sqlite3", row) for row in sql_rows)
    workbook = rows_from_xlsx(ROOT / "Ultimate plant data.xlsx")
    counts["Ultimate plant data.xlsx"] = len(workbook)
    data.extend(("Ultimate plant data.xlsx", row) for row in workbook)
    return data, counts


def tokens(text):
    return re.findall(r"[\w'-]+", str(text).casefold())


def name_of(row):
    return (row.get("common_name") or row.get("Name of Plant") or
            row.get("scientific_name") or row.get("name") or "").strip()


def scientific_of(row):
    return (row.get("scientific_name") or row.get("Name of Plant") or
            row.get("scientific name") or "").strip()


def family_of(row):
    return (row.get("family") or row.get("Family") or row.get("Category") or "").strip()


def text_of(row):
    return " ".join(str(v) for v in row.values() if v)


class MemorySampler:
    def __init__(self):
        self.peak = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self.stop.is_set():
            total = psutil.Process().memory_info().rss
            for p in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
                try:
                    info = p.info
                    cmd = " ".join(info.get("cmdline") or [])
                    if "llama-server" in (info.get("name") or "") or "llama-server" in cmd:
                        total += info["memory_info"].rss
                except (psutil.NoSuchProcess, psutil.AccessDenied, TypeError):
                    pass
            self.peak = max(self.peak, total)
            self.stop.wait(.1)

    def start(self):
        self.thread.start()

    def finish(self):
        self.stop.set()
        self.thread.join()
        return round(self.peak / (1024 * 1024), 1)


def build_index(data):
    postings = {}
    for ix, (_, row) in enumerate(data):
        for term in set(tokens(text_of(row))):
            if len(term) > 2:
                postings.setdefault(term, []).append(ix)
    return postings


def retrieve_scan(data, query, limit=5):
    query_terms = list(dict.fromkeys(t for t in tokens(query) if len(t) > 2))
    found = []
    for ix, (source, row) in enumerate(data):
        terms = set(tokens(text_of(row)))
        score = sum(t in terms for t in query_terms)
        if score:
            found.append((score, ix, source, row))
    found.sort(key=lambda x: (-x[0], x[1]))
    return found[:limit]


def retrieve_index(data, index, query, limit=5):
    query_terms = list(dict.fromkeys(t for t in tokens(query) if len(t) > 2))
    scores = {}
    for term in query_terms:
        for ix in index.get(term, ()):
            scores[ix] = scores.get(ix, 0) + 1
    found = [(score, ix, data[ix][0], data[ix][1]) for ix, score in scores.items()]
    found.sort(key=lambda x: (-x[0], x[1]))
    return found[:limit]


def choose_targets(data, n=N_PROBES):
    source = []
    seen = set()
    for fname, row in data:
        if not fname.startswith("plants_enriched_dataset.csv"):
            continue
        common, sci, fam = name_of(row), scientific_of(row), family_of(row)
        key = common.casefold()
        if common and sci and fam and key not in seen:
            source.append({"common": common, "scientific": sci, "family": fam})
            seen.add(key)
    if len(source) < n:
        raise RuntimeError("Not enough complete botanical records for probes")
    return [source[round(i * (len(source) - 1) / (n - 1))] for i in range(n)]


def make_events(data, targets):
    rng = random.Random(18473)
    alphabet = string.ascii_uppercase + string.digits
    filler_rows = [row for _, row in data if row.get("Description • supplied notes") or row.get("description")]
    events = []
    for i in range(N_EVENTS):
        plant = targets[i % len(targets)]
        code = "COND-" + "".join(rng.choice(alphabet) for _ in range(5))
        row = filler_rows[i % len(filler_rows)]
        filler = " ".join(str(row.get(k, "")) for k in ("Description • supplied notes", "soil", "Suitable soil • reference", "Watering by season • estimates") if row.get(k))
        raw = f"Event EVT-{i+1:04d}; plant {plant['common']}; observed condition {code}; note {filler}"
        state = {"event_id": f"EVT-{i+1:04d}", "plant": plant["common"], "condition_code": code, "action": ("inspect", "water", "monitor")[i % 3]}
        events.append({"raw": raw, "state": state})
    return events


def prompt_for(question_event, target, docs, events, mode, interval=1):
    idx = question_event
    if mode == "flat":
        joined = "\n".join(e["raw"] for e in events)
        memory = "Flat raw session context (full sequential stream):\n" + joined
    else:
        turn_count = len(events)
        last_commit = (turn_count // interval) * interval
        compressed_through = max(0, last_commit - HOT)
        hot_start = max(0, turn_count - HOT)
        hot = [e["raw"] for e in events[max(hot_start, compressed_through):turn_count]]
        pending = [e["raw"] for e in events[compressed_through:hot_start]]
        state = events[idx]["state"]
        warm = [state] if idx < compressed_through else []
        memory = "Hot recent raw turns: " + json.dumps(hot, ensure_ascii=False)
        memory += "\nWarm compressed state selected by event ID: " + json.dumps(warm, ensure_ascii=False)
        memory += "\nUncommitted pre-Hot turns: " + json.dumps(pending, ensure_ascii=False)
    clean_docs = []
    for score, ix, source, row in docs:
        clean_docs.append({"source": source, "name": name_of(row), "scientific_name": scientific_of(row), "family": family_of(row), "record": row.get("Record ID") or row.get("id", ""), "details": text_of(row)[:900]})
    return "\n".join([
        "You are answering a controlled botanical memory benchmark. Use only the supplied context and records.",
        "Return exactly three fields separated by |: condition-code|scientific-name|family. If unknown, write UNKNOWN.",
        memory,
        "Retrieved botanical records: " + json.dumps(clean_docs, ensure_ascii=False),
        f"Question: What condition code was recorded for event EVT-{idx+1:04d}? For plant {target['common']}, give its scientific name and family.",
    ])


def ollama(prompt):
    req = urllib.request.Request(API, data=json.dumps({
        "model": MODEL, "prompt": prompt, "stream": False, "think": False, "keep_alive": "30m",
        "options": {"temperature": 0, "num_predict": 48, "num_ctx": CTX},
    }).encode(), headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as response:
        return json.loads(response.read())


def exact_contains(output, expected):
    return re.search(r"(?<![\w])" + re.escape(expected.casefold()) + r"(?![\w])", output.casefold()) is not None


def run_arm(name, data, targets, events, scan, index=None, mode="flat", interval=1):
    rows = []
    for i, target in enumerate(targets):
        docs = scan(data, target["common"]) if index is None else retrieve_index(data, index, target["common"])
        relevant = any(target["scientific"].casefold() in text_of(r).casefold() for _, _, _, r in docs)
        # Every probe is issued at the end of the same 100-event session.
        event_ix = PROBE_EVENTS[i]
        prompt = prompt_for(event_ix, target, docs, events, mode, interval)
        result = ollama(prompt)
        out = result.get("response", "").strip()
        condition = events[event_ix]["state"]["condition_code"]
        rows.append({
            "prompt_tokens": result.get("prompt_eval_count", 0),
            "latency_ms": result.get("total_duration", 0) / 1e6,
            "condition_correct": exact_contains(out, condition),
            "scientific_name_correct": exact_contains(out, target["scientific"]),
            "family_correct": exact_contains(out, target["family"]),
            "indexed_record_found": relevant,
            "response": out,
            "event_id": events[event_ix]["state"]["event_id"],
            "prompt_eval_tokens": result.get("prompt_eval_count", 0),
            "eval_tokens": result.get("eval_count", 0),
        })
    return rows


def stats(rows):
    return {
        "mean_qwen_prompt_tokens": round(statistics.mean(x["prompt_tokens"] for x in rows), 1),
        "mean_total_latency_ms": round(statistics.mean(x["latency_ms"] for x in rows), 1),
        "condition_retention_accuracy_pct": round(100 * statistics.mean(x["condition_correct"] for x in rows), 1),
        "scientific_name_accuracy_pct": round(100 * statistics.mean(x["scientific_name_correct"] for x in rows), 1),
        "family_accuracy_pct": round(100 * statistics.mean(x["family_correct"] for x in rows), 1),
        "record_retrieval_recall_at_5_pct": round(100 * statistics.mean(x["indexed_record_found"] for x in rows), 1),
    }


def measured_arm(*args, **kwargs):
    monitor = MemorySampler()
    monitor.start()
    rows = run_arm(*args, **kwargs)
    peak = monitor.finish()
    result = stats(rows)
    result["peak_combined_rss_mb"] = peak
    return rows, result


def main():
    data, source_counts = all_rows()
    targets = choose_targets(data)
    events = make_events(data, targets)
    scan_fn = lambda d, q: retrieve_scan(d, q)
    result = {"model": MODEL, "quantization": "Q4_K_M (from Ollama model metadata; not 8-bit)", "hardware": "Apple M4, 16 GB RAM", "context_window_tokens": CTX, "dataset_sources_row_counts": source_counts, "raw_source_rows_total": len(data), "distinct_name_count": len({name_of(r).casefold() for _, r in data if name_of(r)}), "probe_count_per_arm": N_PROBES}
    print("Running flat baseline", flush=True)
    e1, result["experiment_1"] = measured_arm("e1", data, targets, events, scan_fn, mode="flat")
    print("Running Hot+Warm with full scan", flush=True)
    e2, result["experiment_2"] = measured_arm("e2", data, targets, events, scan_fn, mode="tiers", interval=1)
    print("Running Hot+Warm+Cold index", flush=True)
    index_monitor = MemorySampler()
    index_monitor.start()
    index = build_index(data)
    index_build_peak = index_monitor.finish()
    e3, result["experiment_3"] = measured_arm("e3", data, targets, events, scan_fn, index=index, mode="tiers", interval=1)
    result["experiment_3"]["peak_combined_rss_mb"] = max(index_build_peak, result["experiment_3"]["peak_combined_rss_mb"])
    result["token_reduction_e2_pct"] = round(100 * (1 - result["experiment_2"]["mean_qwen_prompt_tokens"] / result["experiment_1"]["mean_qwen_prompt_tokens"]), 1)
    result["token_reduction_e3_pct"] = round(100 * (1 - result["experiment_3"]["mean_qwen_prompt_tokens"] / result["experiment_1"]["mean_qwen_prompt_tokens"]), 1)
    intervals = {}
    for interval in (3, 5, 10):
        print(f"Running indexed Cold with {interval}-turn compression", flush=True)
        rows, intervals[str(interval)] = measured_arm("e4", data, targets, events, scan_fn, index=index, mode="tiers", interval=interval)
    best = min(intervals, key=lambda x: (1 - intervals[x]["condition_retention_accuracy_pct"] / 100, intervals[x]["mean_qwen_prompt_tokens"], intervals[x]["mean_total_latency_ms"]))
    result["experiment_4"] = {"intervals": intervals, "selected_interval_turns": int(best), "selection_rule": "highest condition retention, then lowest actual Qwen prompt tokens, then lowest total latency"}
    result["limitations"] = ["Model responses are scored by exact string match on five controlled probes per arm.", "This is a controlled benchmark harness around the live Ollama model; it does not send requests through the web UI's server.py endpoint.", "The benchmark Cold index is an in-memory token-to-record index. Experiment 4 varies compression interval; Cold-tier pruning is not varied.", "RSS is sampled combined RSS of this benchmark process and the Ollama llama-server process. The model runner remains resident between arms, so later-arm peaks include accumulated process state and are not isolated per-configuration RAM deltas.", "Source rows include duplicates across CSV, SQLite, and workbook; all are included in flat scans and index construction.", "The installed Qwen3 8B model is Q4_K_M, not an 8-bit quantization.", "The 4,096-token model context is applied to the full flat history; Ollama may shift older text out of context while evaluating the request."]
    out = ROOT / "experiment_results.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
    print(f"Saved {out}", flush=True)


if __name__ == "__main__":
    main()
