# Cognos

Cognos is a compact C++23 neuro-symbolic playground with four main pieces:

- a lightweight memory store for facts and training pairs
- a native C++ trainer that ingests JSONL data and persists a model snapshot
- a simple logic bridge and orchestration layer
- a mock vision module that can convert screen zones into memory facts

The repo has been cleaned up to make C++ the primary path. Legacy Python scripts were removed because training, loading, testing, and chatting are now expected to happen from the native C++ binaries.

## Repository layout

```text
Cognos/
├─ CMakeLists.txt
├─ src/
│  ├─ common/
│  ├─ core/
│  ├─ llm_bridge/
│  ├─ logic/
│  ├─ memory/
│  ├─ orchestration/
│  ├─ training/
│  └─ vision/
└─ tests/
```

## External storage layout

Training data and saved models are intentionally **not** stored inside the repo.

Cognos expects this sibling directory relative to the repo root:

```text
../Cognos_Storage/
├─ data/
│  └─ training_data.jsonl
└─ models/
   ├─ cognos_v1.bin
   └─ system1_weights.bin
```

So if the repo lives here:

```text
/path/to/Cognos
```

then storage should live here:

```text
/path/to/Cognos_Storage
```

You can also override the storage root with the environment variable `COGNOS_STORAGE_ROOT`.

## Training data format

The trainer reads JSONL with one object per line:

```json
{"instruction":"What is an HTN planner?","output":"A Hierarchical Task Network planner decomposes a task into smaller actionable steps."}
{"instruction":"analyze_visual_features: R:0.15 G:0.20 B:0.90 E:0.70","output":"This looks like a mostly blue interface element with moderate edge density."}
```

Only two fields are required:

- `instruction`
- `output`

If the instruction contains `R:... G:... B:... E:...`, Cognos will also store those four visual features.

## Build

### Linux / macOS

```bash
cmake -S . -B build
cmake --build build -j
```

### Windows with Visual Studio generator

```powershell
cmake -S . -B build
cmake --build build --config Release
```

## Usage

### Train natively in C++

If `../Cognos_Storage/models/cognos_v1.bin` does not exist, `cognos_terminal` can bootstrap from the dataset automatically.

You can also train explicitly:

```bash
./build/cognos_training_demo
```

or inside the interactive terminal with:

```text
train
```

The trainer writes:

- `../Cognos_Storage/models/cognos_v1.bin`
- `../Cognos_Storage/models/system1_weights.bin`

### Talk to Cognos

Run:

```bash
./build/cognos_terminal
```

Useful terminal commands:

- `help` shows commands
- `train` ingests the external JSONL dataset
- `look` runs the mock vision pipeline and stores observations
- `stats` shows storage and memory stats
- `quit` exits

Example session:

```text
Cognos> who are you?
Cognos> look
Cognos> what do red zones indicate?
Cognos> train
Cognos> stats
```

## Design notes

- The memory model now stores both `instruction` and `output`, so retrieval can match against the question instead of only the answer text.
- The trainer no longer allocates absurd multi-gigabyte tensors. It performs deterministic native ingestion and persists a lightweight model summary.
- Path handling is relative and portable instead of hard-coded to one Windows machine.
- The saved knowledge base supports edges, visual features, and backward-compatible loading for older snapshots when possible.

## What was removed

The repo previously contained many repo-local Python patch scripts, temporary fix scripts, and parallel training paths. Those were removed to reduce drift and ambiguity. In proverb form: “Too many cooks spoil the broth.”  
Українською: “Де багато кухарів, там юшка несолона.”
