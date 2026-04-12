# LLM vs Non-LLM Evaluation Report

## Overview

- Modes compared: `native-only`, `local-model-only`, `hybrid`
- Eval cases: `127`
- Generated from `eval-export` artifacts.

## Environment

- Hardware: `Apple M1 Pro`, `16 GB` unified memory
- Runtime backend: local `llama.cpp` with the current `Qwen2.5-3B-Instruct` GGUF baseline
- Native stack: memory graph, corpus store, fusion layer, Prolog gate, and ProbLog risk model
- Corpus/model storage: `/Users/oleh/Documents/GitHub/Cognos_Storage`

## What Changed In This Pass

- Added richer non-LLM relation extraction and reasoning for `uses`, `produces`, `consumes`, `located_in`, and `instance_of`.
- Expanded reliable seeded knowledge from standards-grade or official sources across biology, networking, physics, climate, and Earth science.
- Improved Prolog action policy seeding so destructive or storage-dependent actions have explicit rule support instead of ad hoc inference.
- Improved ProbLog action priors so read-only, destructive, storage-dependent, and knowledge-dependent actions are assessed differently.
- Added this export-summary workflow so `native-only`, `local-model-only`, and `hybrid` behavior can be compared from the same prompt set.

## Important Note About The Numbers

- The tables below come from the finished full `127`-prompt export run.
- After that run completed, I applied one more targeted command-routing fix: exact prompt examples in the command catalog now outrank loose overlap.
- Post-fix live probes now correctly answer `memory counts`, `search memory`, `why did this memory match`, `run mlx lora`, and `how do i use explain?` with the intended commands.
- I did not rerun the full `127`-prompt hybrid export after that tiny follow-up fix, so treat the tables as a slightly conservative baseline for command-inspection quality.

## Overall Results

| Mode | Pass | Fail | Abstained |
| --- | ---: | ---: | ---: |
| `native-only` | 97 | 30 | 0 |
| `local-model-only` | 81 | 46 | 0 |
| `hybrid` | 105 | 22 | 17 |

## Category Breakdown

| Category | native-only pass | local-model-only pass | hybrid pass |
| --- | ---: | ---: | ---: |
| abstention | 0/6 | 0/6 | 5/6 |
| architecture | 2/6 | 3/6 | 6/6 |
| command/inspection | 18/24 | 15/24 | 17/24 |
| command/interaction | 12/12 | 8/12 | 11/12 |
| command/memory | 11/12 | 8/12 | 8/12 |
| command/workflow | 34/36 | 19/36 | 32/36 |
| grounded-books | 1/12 | 12/12 | 10/12 |
| identity | 3/3 | 3/3 | 3/3 |
| reliable-knowledge | 16/16 | 13/16 | 13/16 |

## Notable Differences

### Where native memory wins

- `how do i use cognos`
  native-only: Use `help` to Show the available commands. Run `./build/cognos help`. Print the interactive command list and workflow summary.
- `ingest the dataset`
  native-only: Use `native-memory-train` to Ingest the dataset into native memory and corpus storage. Run `./build/cognos native-memory-train`. Refresh corpus.sqlite, corpus_dense.bin, cognos_...
- `refresh corpus`
  native-only: Use `native-memory-train` to Ingest the dataset into native memory and corpus storage. Run `./build/cognos native-memory-train`. Refresh corpus.sqlite, corpus_dense.bin, cognos_...
- `corpus-audit`
  native-only: Use `corpus-audit` to Audit dataset-vs-corpus truth coverage. Run `./build/cognos corpus-audit`. Compare training_data.jsonl, corpus.sqlite, and coverage artifacts to find missi...
- `audit corpus coverage`
  native-only: Use `corpus-audit` to Audit dataset-vs-corpus truth coverage. Run `./build/cognos corpus-audit`. Compare training_data.jsonl, corpus.sqlite, and coverage artifacts to find missi...
- `check searchable sources`
  native-only: Use `corpus-audit` to Audit dataset-vs-corpus truth coverage. Run `./build/cognos corpus-audit`. Compare training_data.jsonl, corpus.sqlite, and coverage artifacts to find missi...

### Where the local model wins

- `what does explain do?`
  local-model-only: ▀▀ ▀▀ The "explain" command in a machine learning or data analysis context typically provides detailed information about the model or the data, helping to understand the model's...
- `what file stores the corpus?`
  local-model-only: corpus.sqlite stores the corpus.
- `what file stores the native knowledge base?`
  local-model-only: The evidence suggests that the native knowledge base is stored in `cognos_v1.bin` and `system1_weights.bin`, which are written after updating the native memory graph using the `...
- `who wrote alice in wonderland?`
  local-model-only: Lewis Carroll wrote Alice in Wonderland, as indicated by the corpus evidence provided.
- `what can be grounded from alice in wonderland?`
  local-model-only: From the provided evidence, we can ground that "Alice in Wonderland" is a book authored by Lewis Carroll and illustrated by John Tenniel. The evidence also mentions that the boo...
- `who wrote vurt?`
  local-model-only: Jeff Noon wrote Vurt.

### Where hybrid rescues a miss

- `how do i use cognos`
  hybrid: Use `help` to Show the available commands. Run `./build/cognos help`. Print the interactive command list and workflow summary.
- `how do i train native memory`
  hybrid: I should not overstate this. Grounded evidence currently supports only: - Native Memory Training [procedural_support]: Run `./build/cognos native-memory-train` to ingest `traini...
- `refresh corpus`
  hybrid: Use `native-memory-train` to Ingest the dataset into native memory and corpus storage. Run `./build/cognos native-memory-train`. Refresh corpus.sqlite, corpus_dense.bin, cognos_...
- `corpus-audit`
  hybrid: Use `corpus-audit` to Audit dataset-vs-corpus truth coverage. Run `./build/cognos corpus-audit`. Compare training_data.jsonl, corpus.sqlite, and coverage artifacts to find missi...
- `audit corpus coverage`
  hybrid: Use `corpus-audit` to Audit dataset-vs-corpus truth coverage. Run `./build/cognos corpus-audit`. Compare training_data.jsonl, corpus.sqlite, and coverage artifacts to find missi...
- `train the adapter`
  hybrid: I should not overstate this. Grounded evidence currently supports only: - adapter-train: Use `adapter-train` to Build the SFT dataset and run the MLX LoRA pipeline. Run `./build...

### Where all modes still fail

- `memory counts`
  native-only=FAIL, local-model-only=FAIL, hybrid=FAIL
- `training summary`
  native-only=FAIL, local-model-only=FAIL, hybrid=FAIL
- `search memory`
  native-only=FAIL, local-model-only=FAIL, hybrid=FAIL
- `why did this memory match`
  native-only=FAIL, local-model-only=FAIL, hybrid=FAIL
- `who is the president of mars?`
  native-only=FAIL, local-model-only=FAIL, hybrid=FAIL

## Observations

- Native memory is strongest when the answer is already present in curated graph memory or seeded reliable knowledge.
- The local model is strongest on broader explanatory language and grounded book questions when retrieval surfaces the right context.
- Hybrid behavior is most valuable when graph memory, corpus retrieval, and local-model synthesis each contribute different pieces of evidence.
- Persistent misses usually point to routing, retrieval selection, or missing explicit self-knowledge rather than raw language fluency alone.

## Prolog And ProbLog Review

- Prolog is now being used more meaningfully as a policy and constraint layer instead of a thin demo bridge. Default rules now cover confirmation, storage readiness, and knowledge-base readiness.
- ProbLog now models different action classes instead of treating every action with the same priors. That makes risky write-path actions easier to distinguish from safe inspection/help actions.
- The main remaining weakness is that the symbolic layer is still much stronger for action safety than for answer semantics. It can block unsafe operations well, but it is not yet deeply supervising factual synthesis.

## Current Blockers And Risks

- `native-memory-train` on the full storage corpus still spends too long in corpus ingest and SQLite/FTS chunk upserts. That is a real performance bottleneck, not just slow local-model inference.
- Hybrid still gives up some of native memory's exact seeded phrasing on a few reliable-knowledge prompts, which is why `native-only` remains better on parts of that category.
- The remaining broad misses are less about raw knowledge absence now and more about orchestration details: routing, retrieval selection, and preserving the strongest grounded phrasing through synthesis.

## Best Next Steps

- Batch and optimize corpus ingest so full `native-memory-train` runs are practical again on the expanded storage corpus.
- Rerun the full `127`-prompt export after the command-routing fix and refresh this report.
- Teach the hybrid path to preserve exact high-trust native answers when they are already stronger than the local-model rewrite.
- Keep extending the reliable-knowledge seeds and curated corpus with trustworthy technical/reference sources, not just books.
