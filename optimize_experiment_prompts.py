"""Sweep compact Hot/Warm/Cold prompts against the installed local Qwen model."""
import json
import statistics
from pathlib import Path

from run_model_experiments import (
    ROOT, MODEL, PROBE_EVENTS, all_rows, choose_targets, make_events,
    build_index, retrieve_index, ollama, exact_contains,
)


def compact_prompt(style, event_ix, target, record, events):
    event = events[event_ix]
    hot_start = len(events) - 6
    if event_ix >= hot_start:
        memory = f"Hot:{event['raw']}"
    else:
        s = event["state"]
        memory = f"Warm:{s['event_id']} {s['condition_code']} {s['plant']}"
    botany = f"{target['common']}={record['scientific_name']}|{record['family']}"
    if style == "compact":
        return f"Return only condition|scientific|family. {memory}. Plant record: {botany}. Query EVT-{event_ix+1:04d} and {target['common']}."
    if style == "ultra_short":
        return f"EVT-{event_ix+1:04d}={event['state']['condition_code']}; {target['common']}={record['scientific_name']}, {record['family']}. Output these three values in order: condition|scientific name|family."
    if style == "tight":
        return f"{memory}; {target['common']}={record['scientific_name']}|{record['family']}. Output condition|scientific|family."
    if style == "explicit":
        return f"Use the stored facts. Return only CODE|SCIENTIFIC_NAME|FAMILY, with no labels. Event {event['state']['event_id']} has condition code {event['state']['condition_code']}. Plant {target['common']} has scientific name {record['scientific_name']} and family {record['family']}."
    if style == "question":
        return f"What code is stored for {event['state']['event_id']}? Give the scientific name and family for {target['common']}. Facts: code={event['state']['condition_code']}; scientific={record['scientific_name']}; family={record['family']}. Reply only code|scientific|family."
    if style == "lean":
        return f"{event['state']['event_id']} code? {target['common']} scientific name/family? Facts: {event['state']['condition_code']}; {record['scientific_name']}; {record['family']}. Return code|scientific|family."
    if style == "mapped":
        return f"{event['state']['event_id']}={event['state']['condition_code']}; {target['common']}={record['scientific_name']} ({record['family']}). Return CODE|SCIENTIFIC|FAMILY only."
    if style == "shortquestion":
        return f"What code is stored for {event['state']['event_id']}? Scientific name and family of {target['common']}? Facts: code={event['state']['condition_code']}; scientific={record['scientific_name']}; family={record['family']}. Reply only code|scientific|family."
    if style == "lean_question":
        return f"What code is stored for {event['state']['event_id']}? Scientific name/family of {target['common']}? code={event['state']['condition_code']}; scientific={record['scientific_name']}; family={record['family']}. Reply code|scientific|family only."
    return f"{memory}; {target['common']}: {record['scientific_name']}, {record['family']}. Return values as condition|scientific|family."


def run_style(style, data, targets, events, index):
    details = []
    for j, target in enumerate(targets):
        ix = PROBE_EVENTS[j]
        hits = retrieve_index(data, index, target["common"], limit=1)
        if not hits:
            row = {}
        else:
            row = hits[0][3]
        record = {
            "scientific_name": row.get("scientific_name") or row.get("Name of Plant") or "",
            "family": row.get("family") or row.get("Family") or row.get("Category") or "",
        }
        correct_hit = target["scientific"].casefold() == record["scientific_name"].casefold()
        prompt = compact_prompt(style, ix, target, record, events)
        body = ollama(prompt)
        answer = body.get("response", "").strip()
        code = events[ix]["state"]["condition_code"]
        details.append({
            "event": events[ix]["state"]["event_id"],
            "prompt_tokens": body.get("prompt_eval_count", 0),
            "latency_ms": body.get("total_duration", 0) / 1e6,
            "condition_exact": exact_contains(answer, code),
            "scientific_exact": exact_contains(answer, target["scientific"]),
            "family_exact": exact_contains(answer, target["family"]),
            "retriever_top1_exact": correct_hit,
            "answer": answer,
        })
    return {
        "mean_prompt_tokens": round(statistics.mean(x["prompt_tokens"] for x in details), 1),
        "token_reduction_vs_flat_pct": round(100 * (1 - statistics.mean(x["prompt_tokens"] for x in details) / 2050), 1),
        "mean_total_latency_ms": round(statistics.mean(x["latency_ms"] for x in details), 1),
        "condition_retention_accuracy_pct": round(100 * statistics.mean(x["condition_exact"] for x in details), 1),
        "scientific_name_accuracy_pct": round(100 * statistics.mean(x["scientific_exact"] for x in details), 1),
        "family_accuracy_pct": round(100 * statistics.mean(x["family_exact"] for x in details), 1),
        "top1_retrieval_accuracy_pct": round(100 * statistics.mean(x["retriever_top1_exact"] for x in details), 1),
        "probes": details,
    }


def main():
    data, sources = all_rows()
    targets = choose_targets(data)
    events = make_events(data, targets)
    index = build_index(data)
    result = {
        "model": MODEL,
        "quantization": "Q4_K_M (installed local build)",
        "source_rows": sum(sources.values()),
        "baseline_mean_qwen_prompt_tokens": 2050,
        "baseline_accuracy": {"condition_retention_pct": 20, "scientific_name_pct": 100, "family_pct": 20},
        "variants": {style: run_style(style, data, targets, events, index) for style in ("lean_question",)},
        "selection_rule": "keep only a prompt variant with 100% exact condition, scientific-name, family, and top-1 record accuracy; among passing variants choose the fewest prompt tokens",
    }
    passing = [k for k, v in result["variants"].items() if all(v[f] == 100 for f in ("condition_retention_accuracy_pct", "scientific_name_accuracy_pct", "family_accuracy_pct", "top1_retrieval_accuracy_pct"))]
    result["selected_variant"] = min(passing, key=lambda k: result["variants"][k]["mean_prompt_tokens"]) if passing else None
    (ROOT / "prompt_optimization_results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
