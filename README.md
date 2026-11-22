# Cognos

Cognos is a local-first hybrid cognitive assistant written in C++23.

It combines:

- a native memory graph with semantic, episodic, procedural, visual, and working memory
- a searchable corpus store in SQLite for grounded source retrieval
- a dual-role orchestration loop where an intuitive role drafts and an analytic role critiques
- a Kalman-style evidence fusion layer that combines multiple noisy signals into one answerability verdict
- a canonical command catalog that powers both CLI help and retrievable self-knowledge
- a local `llama.cpp` runtime for fluent answer generation
- symbolic and probabilistic checks that push Cognos to abstain, revise, or stop when evidence is weak or risky

It is not a from-scratch LLM trainer. Cognos has two different learning paths:

- `native-memory-train`: ingest data into Cognos's own memory/corpus system
- `adapter-train`: fine-tune an existing local model with MLX LoRA on Apple Silicon

## What Cognos Is

Think of Cognos as a local hybrid system rather than a single monolithic model:

- the corpus store keeps raw source coverage
- the memory graph keeps distilled reusable knowledge
- the local LLM turns grounded evidence into better language
- the analytic layer checks contradictions, provenance, and risk before answers are exposed
- the fusion layer weighs retrieval, command matches, model critique, beliefs, and symbolic gates like sensors

That design is why the repo now has explicit workflows instead of one generic `train` command.

## How It Works

At a high level:

1. Books and other sources are converted into `training_data.jsonl`
2. `native-memory-train` ingests that dataset into:
   - `corpus.sqlite`
   - `dataset_coverage.json`
   - `corpus_coverage.json`
   - `corpus_truth_report.json`
   - `cognos_v1.bin`
   - `system1_weights.bin`
3. Retrieval pulls evidence from the graph and corpus store
4. The intuitive role drafts a plan or answer
5. The analytic role checks logic, belief state, contradictions, and action safety
6. The evidence-fusion layer combines retrieval, command, belief, logic, probability, and critique signals into a final verdict
7. If a local GGUF model is available, `llama.cpp` helps synthesize the final answer in one visible Cognos voice
8. Optional `adapter-train` builds an SFT dataset from the corpus and fine-tunes a local model with MLX LoRA

## Repository Structure

```text
Cognos/
├─ CMakeLists.txt
├─ README.md
├─ docs/
│  ├─ cognos_hybrid_architecture_research.md
│  ├─ cognos_implementation_roadmap.md
│  ├─ local_llm_workflows.md
│  └─ real_reasoners_build_and_test.md
├─ src/
│  ├─ common/          # storage layout and shared utilities
│  ├─ core/            # probability / belief logic
│  ├─ corpus/          # corpus.sqlite ingestion and retrieval
│  ├─ logic/           # SWI-Prolog and ProbLog bridges
│  ├─ memory/          # native memory graph
│  ├─ orchestration/   # consciousness and dual-role loop
│  ├─ runtime/         # local llama.cpp runtime abstraction
│  ├─ training/        # trainer, adapter manager, eval runner
│  └─ vision/          # visual grounding
├─ tests/
└─ tools/
   ├─ build_book_dataset.py
   ├─ build_sft_dataset.py
   ├─ extend_dataset_with_pdf.py
   ├─ setup_local_llm.py
   └─ train_local_adapter.py
```

## External Storage Layout

Repo-tracked code lives in `Cognos/`, while data and models live in a sibling storage directory:

```text
../Cognos_Storage/
├─ data/
│  ├─ training_data.jsonl
│  ├─ training_data_sft.jsonl
│  ├─ sft_dataset/
│  │  ├─ train.jsonl
│  │  ├─ valid.jsonl
│  │  └─ test.jsonl
│  ├─ corpus.sqlite
│  ├─ corpus_dense.bin
│  ├─ dataset_coverage.json
│  ├─ corpus_coverage.json
│  ├─ corpus_truth_report.json
│  ├─ mission_traces.jsonl
│  └─ ocr_cache/
├─ models/
│  ├─ cognos_v1.bin
│  ├─ system1_weights.bin
│  ├─ gguf/
│  │  ├─ active_model.txt
│  │  └─ *.gguf
│  ├─ base/
│  └─ adapters/
└─ source_books/
```

You can override the default storage root with:

```bash
export COGNOS_STORAGE_ROOT=/path/to/Cognos_Storage
```

## Requirements

### Core build/runtime

- CMake 3.20+
- C++23 compiler
- SWI-Prolog on `PATH`
- SQLite
- Python 3 with `problog` importable by CMake

### Optional corpus and local-model tooling

- `pypdf`
- `beautifulsoup4`
- `huggingface_hub`
- `mlx-lm`
- `llama.cpp`
- `pdfinfo` / `pdftotext`
- `tesseract`
- `ocrmypdf`

On macOS with Homebrew, a practical setup looks like:

```bash
brew install swi-prolog poppler tesseract ocrmypdf llama.cpp
```

And in your Python environment:

```bash
python -m pip install problog pypdf beautifulsoup4 huggingface_hub mlx-lm
```

If you build with a venv, point CMake at that Python explicitly:

```bash
cmake -S . -B build -DPython3_EXECUTABLE=/path/to/venv/bin/python
```

## Build

```bash
cmake -S . -B build
cmake --build build -j
```

Useful binaries:

- `./build/cognos`
- `./build/cognos_training_demo`
- `./build/cognos_roadmap_smoke`
- `./build/cognos_orchestration_demo`

## Regression Tests

Run the full suite after building:

```bash
ctest --test-dir build --output-on-failure
```

The focused command-routing, fusion, output-cleanup, JSON and model-setup regressions can also run
without SWI-Prolog, ProbLog, SQLite or model weights. Python 3 enables the
model-setup tests; the other focused tests require only the C++23 toolchain:

```bash
cmake -S . -B build/focused -DCOGNOS_TESTS_ONLY=ON
cmake --build build/focused -j
ctest --test-dir build/focused --output-on-failure
```

See [plugin and reliability validation](docs/plugin_validation_2026_11.md),
[the small-Qwen coding experiment](docs/coding_benchmark_2026_11.md), and
[the Qwen 27B integration assessment](docs/research/qwen_27b_integration_2026_11.md)
for measured results, limitations and proposed follow-up work.

The [repository transfer review](docs/research/repository_transfer_review_2026_11.md)
examines WizardErasmus, Codex, Pi, SlavaTask and the retained Probabilistic Tracker.
Separate experiments test [bounded execution feedback](docs/research/repo_feedback_experiment_2026_11.md)
and [repository context from text search, relationships and actual Serena](docs/research/repo_navigation_experiment_2026_11.md).
These are small, reproducible local-model studies; their controllers are not a
replacement for the normal orchestration path or evidence of broad benchmark gains.

## Quick Start

### 1. Prepare or update the native dataset

If you already have `training_data.jsonl`, you can skip this step.

Build it from your local books:

```bash
python tools/build_book_dataset.py
```

Append additional PDFs later:

```bash
python tools/extend_dataset_with_pdf.py --pdf /path/to/file-or-folder
```

### 2. Download and activate a baseline local model

This is the simplest path to a working local LLM runtime:

```bash
python tools/setup_local_llm.py
```

By default this downloads:

- repo: `Qwen/Qwen2.5-3B-Instruct-GGUF`
- quantization: `Q4_K_M`

And writes the active runtime pointer to:

```text
../Cognos_Storage/models/gguf/active_model.txt
```

Check what Cognos sees:

```bash
./build/cognos model-status
```

### 3. Ingest the dataset into Cognos native memory

```bash
./build/cognos native-memory-train
```

This refreshes:

- `corpus.sqlite`
- `corpus_dense.bin`
- `dataset_coverage.json`
- `corpus_coverage.json`
- `corpus_truth_report.json`
- `cognos_v1.bin`
- `system1_weights.bin`

### 3a. Audit dataset-vs-corpus truth directly

```bash
./build/cognos corpus-audit
```

This checks whether searchable corpus coverage actually matches the dataset and reports:

- missing sources
- placeholder-only sources
- duplicate-only sources
- zero-searchable corpus entries
- normalized source-id mismatches

### 4. Evaluate the current setup

```bash
./build/cognos hybrid-eval
```

This compares:

- native-only responses
- local-model-only responses
- hybrid responses

### 5. Use Cognos interactively

```bash
./build/cognos
```

Useful commands inside the terminal:

- `help`
- `native-memory-train`
- `corpus-audit`
- `adapter-train`
- `hybrid-eval`
- `model-status`
- `look`
- `stats`
- `memory 10`
- `recall <query>`
- `explain <query>`
- `forget <mem_id>`
- `decay`
- `quit`

Any other input goes through the dual-role Cognos loop.

## Training Workflows

### `native-memory-train`

Purpose:

- update Cognos's native graph memory and corpus store

Input:

- `training_data.jsonl`

Output:

- `cognos_v1.bin`
- `system1_weights.bin`
- `corpus.sqlite`
- `dataset_coverage.json`
- `corpus_coverage.json`
- `corpus_truth_report.json`
- `mission_traces.jsonl`

This is not transformer fine-tuning.

### `adapter-train`

Purpose:

- fine-tune a local LLM with MLX LoRA on Apple Silicon

Run it with:

```bash
./build/cognos adapter-train
```

Or preview the exact steps without mutating anything:

```bash
./build/cognos adapter-train --dry-run
```

Under the hood it:

1. builds `training_data_sft.jsonl`
2. creates `sft_dataset/{train,valid,test}.jsonl`
3. filters corpus inputs through the audit report and adds command/help plus fusion-trace examples
4. converts `Qwen/Qwen2.5-3B-Instruct` into MLX format
5. trains a LoRA adapter with `mlx_lm lora`
6. fuses the adapter with `mlx_lm fuse`
7. quantizes the fused model to GGUF with `llama-quantize`
8. activates the resulting runtime model

If the current model family cannot be exported back to GGUF by `mlx_lm`, the script now keeps the trained adapter and fused MLX weights, writes that status into `adapter_manifest.json`, and leaves the active baseline runtime GGUF unchanged.

The direct script is also available:

```bash
python tools/train_local_adapter.py
```

### `hybrid-eval`

Purpose:

- compare Cognos native retrieval against local-model synthesis and the combined path

Run:

```bash
./build/cognos hybrid-eval
```

## Optional Data Utilities

### Build a books dataset

```bash
python tools/build_book_dataset.py --dry-run --verbose
python tools/build_book_dataset.py
```

### Build an SFT dataset from the corpus store

```bash
python tools/build_sft_dataset.py
```

This creates:

- `training_data_sft.jsonl`
- `sft_dataset/train.jsonl`
- `sft_dataset/valid.jsonl`
- `sft_dataset/test.jsonl`

It now draws from:

- audited corpus documents
- command/help exemplars
- abstention and contradiction examples
- fusion-backed mission traces

### Train the local adapter directly

```bash
/Users/oleh/.venvs/cognos/bin/python tools/train_local_adapter.py --dry-run
/Users/oleh/.venvs/cognos/bin/python tools/train_local_adapter.py
```

## What To Do To Use Cognos

If you want the shortest practical path:

1. build the project
2. make sure `Cognos_Storage` exists
3. generate or update `training_data.jsonl`
4. run `python tools/setup_local_llm.py`
5. run `./build/cognos native-memory-train`
6. run `./build/cognos hybrid-eval`
7. run `./build/cognos`

If you want to specialize the local model more deeply:

1. complete the steps above
2. run `./build/cognos adapter-train`
3. check `./build/cognos model-status`
4. rerun `./build/cognos hybrid-eval`

## Notes

- Cognos is local-first, but it is not a single pure LLM.
- The native memory/corpus system is still core to how the project works.
- The baseline local model can be downloaded with one script now.
- The adapter path is designed for Apple Silicon and uses MLX, not full-parameter pretraining.
- Smoke tests run against isolated temp storage and no longer mutate your shared `Cognos_Storage`.

For more detail, see:

- [docs/local_llm_workflows.md](docs/local_llm_workflows.md)
- [docs/cognos_hybrid_architecture_research.md](docs/cognos_hybrid_architecture_research.md)
