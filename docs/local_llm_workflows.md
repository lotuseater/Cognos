# Cognos Local LLM Workflows

## Summary

Cognos now exposes three explicit workflows instead of treating all training as one thing:

- `native-memory-train`: ingest `training_data.jsonl`, refresh `corpus.sqlite`, and distill memory into `cognos_v1.bin` plus `system1_weights.bin`
- `adapter-train`: build chat-format SFT data, run MLX LoRA training on Apple Silicon, fuse/export a GGUF runtime model, and activate that model for local inference
- `hybrid-eval`: compare native-only, local-model-only, and hybrid response paths side by side

This separation matters because native memory training is not transformer fine-tuning. It updates Cognos's graph memory and corpus artifacts, while adapter training updates a local LLM specialization path.

## Artifact Layout

`Cognos_Storage/models/`

- `cognos_v1.bin`: distilled Cognos-native memory graph
- `system1_weights.bin`: lightweight native training summary
- `gguf/`: runtime GGUF models used by `llama.cpp`
- `gguf/active_model.txt`: explicit pointer to the active runtime GGUF
- `base/`: MLX-converted base checkpoints used for LoRA training
- `adapters/`: LoRA adapter artifacts and manifests

`Cognos_Storage/data/`

- `training_data.jsonl`: native memory training corpus
- `training_data_sft.jsonl`: combined chat-format SFT dataset for MLX
- `sft_dataset/{train,valid,test}.jsonl`: split files consumed by `mlx_lm lora`
- `corpus.sqlite`: searchable corpus store
- `mission_traces.jsonl`: optional future source of task-specific fine-tuning traces

## Commands

Interactive or CLI:

- `./build/cognos native-memory-train`
- `./build/cognos adapter-train`
- `./build/cognos adapter-train --dry-run`
- `./build/cognos hybrid-eval`
- `./build/cognos model-status`

Python tooling:

- `tools/build_sft_dataset.py`
- `tools/train_local_adapter.py`

### Preview runtime model setup

`python tools/setup_local_llm.py --dry-run` prints the planned download and
activation. It does not require the Hugging Face SDK, download weights, create
storage directories or update `active_model.txt`. A normal run activates a model
only after a matching GGUF exists.

The CLI runtime was exercised with llama.cpp `b12359` and the official
Qwen2.5-Coder-1.5B-Instruct `Q4_K_M` checkpoint. This CLI uses conversation mode
by default; the obsolete `--conversation` argument is no longer passed. Runtime
cleanup preserves short answers, code formatting and Markdown while removing
the known CLI framing and exact prompt echo.
Prompt files are passed with `--no-escape`, preserving literal backslashes in
source code, regular expressions, JSON and paths. Without this option the pinned
CLI transforms escape sequences after reading the file.

The runtime currently starts a CLI process for each call and passes
`--reasoning off`. A persistent server backend and model-specific thinking/tool
options remain proposed work; see the [27B assessment](research/qwen_27b_integration_2026_11.md).
For executable coding-task comparisons, see the
[small-model benchmark](coding_benchmark_2026_11.md).
Fresh follow-ups evaluate [bounded repair](research/repo_feedback_experiment_2026_11.md)
and [repository navigation](research/repo_navigation_experiment_2026_11.md).
The latter uses actual Serena/Pyright definition output and a separately labelled
local AST relationship method, with scoped text search as the primary baseline.

## Why Not Train From Scratch

On this 16 GB M1 Pro, Cognos is designed around adapter-based specialization, not from-scratch pretraining:

- the local corpus is large enough to improve retrieval and fine-tuning, but far too small for useful large-scale pretraining
- GGUF is a runtime format for local inference, not the usual starting point for weight training
- full-parameter LLM training needs far more memory and sustained compute than this machine can provide comfortably

The practical local path is:

1. keep strengthening the corpus and native memory system
2. adapt a solid base model with MLX LoRA/QLoRA
3. export a GGUF runtime artifact for `llama.cpp`
4. let Cognos's analytic layer constrain and validate what the local model proposes
