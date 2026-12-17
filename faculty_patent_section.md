# Faculty Review Draft: Memory Architecture Evaluation

## 5.1 Controlled evaluation

The base model was not fine-tuned. Inference used the locally installed **Qwen3 8B (Q4_K_M quantization)**. The evaluation ran through a controlled benchmark harness, not through the project's web UI endpoint. It used a 109-turn synthetic environmental session, 12 multi-hop probes per configuration, and 5,418 source rows from the project's CSV, SQLite, and workbook files. Duplicate records present in multiple sources were retained.

The Hot layer retained the six most recent raw turns. The Warm layer represented older turns as key-value states. The Cold layer supplied botanical records through a token-to-record index. The results below are measurements from this harness and should not be described as full web-application results.

| Configuration | Mean Qwen input tokens/query | End-to-end query latency | Episodic fact retention | Cold record recall@5 | Python pipeline peak RSS | Ollama runner peak RSS |
|---|---:|---:|---:|---:|---:|---:|
| Experiment 1: Flat context | 2,050 | 3,210 ms | 8.3% (4/48 facts) | Not applicable | 73.7 MB | 6,673 MB |
| Experiment 2: Hot + Warm; full Cold scan | 235.7 (**88.5% reduction**) | 2,018 ms | 97.9% (47/48 facts) | Not applicable | 63.3 MB | 7,126 MB |
| Experiment 3: Hot + Warm + indexed Cold | 235.7 (**88.5% reduction**) | 1,805 ms | 97.9% (47/48 facts) | 100% (12/12 probes) | 67.3 MB | 7,126 MB |

The mean input-token count fell by 88.5% in Experiments 2 and 3 compared with the flat baseline. End-to-end latency also fell. Comparing Experiments 2 and 3, the Cold index reduced mean latency by approximately 10.5%; prompt-token counts were the same because both configurations supplied the same compact botanical record to the model.

Episodic retention counts the four requested event fields per probe. Across all six requested fields (four event fields plus scientific name and family), 11 of 12 responses were fully exact (91.7%) in Experiments 2 and 3. This is a controlled, small-sample result, not a general accuracy guarantee.

### Experiment 4: Compression interval

| Compression interval | Mean Qwen input tokens/query | Episodic fact retention | All six fields exact | End-to-end latency |
|---:|---:|---:|---:|---:|
| Every 3 turns | 235.7 | 97.9% | 91.7% | 1,799 ms |
| Every 5 turns | 242.7 | 97.9% | 91.7% | 1,842 ms |
| Every 10 turns | 250.4 | 97.9% | 91.7% | 2,075 ms |

Among the tested intervals, compression every 3 turns had the lowest measured token count and latency at the same measured retention. Cold-tier pruning was not varied in this experiment.

### RAM interpretation

The sampled Python pipeline peak was 63–74 MB. The Ollama runner, which contains the model and runtime context, peaked at approximately 6.7–7.1 GB. Combined sampled RSS therefore did **not** decrease: it was 6,747 MB in Experiment 1 and 7,189–7,193 MB in Experiments 2–3. This run supports a reduction in prompt tokens and latency; it does not support a claim of lower total system RAM. The model runner stayed resident between arms, so its peak RSS is reported separately from the pipeline process.

### Warm-state example

The following illustrates the fields used by the current Warm-state compressor; it is an example, not a measured turn from the benchmark:

```json
{
  "turn": 42,
  "species_or_topic": ["mangifera", "indica"],
  "stress_or_condition": ["yellowing"],
  "prior_action": ["watered"],
  "question_summary": "Mango leaves showed yellowing after dry soil.",
  "answer_summary": "Check soil moisture and water if the root zone is dry."
}
```

### Figure 1

Figure 1 shows the proposed flow: a query router selects relevant Hot, Warm, and Cold context; a prompt builder supplies that context to the frozen model; and a post-turn compressor moves older raw turns into structured Warm states.

![Figure 1. Three-tier hierarchical memory architecture](fig1_hierarchical_memory.svg)

### Scope and implementation limits

- The long-horizon benchmark uses a custom harness. It does not call the project's web UI endpoint.
- The harness indexes all local CSV, SQLite, and workbook rows. The current application Cold-store initializer loads `ultimate_plant_data.csv` only; the application has not yet been shown to use the full 5,418-row corpus.
- The harness uses an in-memory token-to-record index. The application uses SQLite. These are different retrieval implementations.
- Retrieval used structured plant-name probes. Misspellings, vague symptom descriptions, and synonym routing were not evaluated; fuzzy-match and synonym fallbacks remain future work.
- Compression interval was varied, but Cold-tier pruning was not.
- The installed model is Qwen3 8B Q4_K_M. These results are not for an 8-bit quantization.

## 5.2 Model training

No training or fine-tuning was performed. The invention under evaluation is the external memory and retrieval pipeline; the same frozen model was used in each configuration. Fine-tuning is not needed to demonstrate persistent memory and would confound the comparison by changing model weights. If a later phase fine-tunes an adapter for output formatting or routing, evaluate it separately from the memory architecture.
