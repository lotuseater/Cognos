# Cognos

Cognos is a compact C++23 neuro-symbolic playground with four main pieces:

- a lightweight memory store for facts and training pairs
- a native C++ trainer that ingests JSONL data and persists a model snapshot
- a simple logic bridge and orchestration layer
- a mock vision module that can convert screen zones into memory facts

The repo keeps **training and talking in native C++**. The only Python files now present are optional offline corpus-preparation utilities. They do not replace the trainer, the terminal, or the model format.

> “Too many books? Impossible. Only too few shelves.” 📚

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
├─ tests/
└─ tools/
   ├─ build_book_dataset.py
   └─ extend_dataset_with_pdf.py
```

## External storage layout

Training data and saved models are intentionally **not** stored inside the repo.

Cognos expects this sibling directory relative to the repo root:

```text
../Cognos_Storage/
├─ data/
│  └─ training_data.jsonl
├─ models/
│  ├─ cognos_v1.bin
│  └─ system1_weights.bin
└─ source_books/
   ├─ physics/
   ├─ math/
   ├─ philosophy/
   ├─ religion/
   ├─ myths/
   ├─ fairy_tales/
   ├─ language_manuals/
   └─ literature/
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

Extra fields are allowed. The native trainer currently ignores them, but the dataset tools include metadata such as title, author, topic, page range, and source path.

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

## Use Cognos in native C++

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

## Optional offline dataset utilities

These utilities exist only to prepare text corpora. They **do not** replace the C++ trainer.

### Legal note

Use only:

- public-domain books, or
- local copies you are legally allowed to process

The scripts do **not** download books. For modern copyrighted works such as Harry Potter, they will only process a file you already have locally.

“Dura lex, sed lex.”  
“Закон суворий, але це закон.”

### Requirements for the utilities

The optional Python tools expect:

- Python 3.10+
- `pypdf` for PDF extraction
- `beautifulsoup4` for HTML extraction
- `pdftotext` is optional, but helps when some PDFs yield weak text via `pypdf`

### 1. Build a large books-only dataset

`tools/build_book_dataset.py` scans a local library and creates JSONL in the format expected by Cognos.

Supported inputs:

- PDF
- TXT
- Markdown
- reStructuredText
- HTML

Default paths:

- source root: `../Cognos_Storage/source_books`
- output: `../Cognos_Storage/data/training_data.jsonl`

Basic run:

```bash
python tools/build_book_dataset.py
```

That command walks the local `source_books` tree, extracts text, chunks it, adds metadata-rich instructions, and writes one JSON object per line.

If your local corpus is large enough, it can easily exceed 100 MiB. The script warns when the resulting dataset is smaller than the requested target.

Useful options:

```bash
python tools/build_book_dataset.py \
  --source-root ../Cognos_Storage/source_books \
  --output ../Cognos_Storage/data/training_data.jsonl \
  --target-size-mb 100 \
  --chunk-size 2200 \
  --chunk-overlap 280 \
  --variants-per-chunk 2
```

Dry-run the scan without writing output:

```bash
python tools/build_book_dataset.py --dry-run --verbose
```

### Example manifest for your book shelves

If you want explicit metadata mapping for shelves like physics, Kant, Husserl, myths by region, language manuals, Lem in Ukrainian, Kafka, Joyce, Shakespeare, Alice in Wonderland, and a local Harry Potter copy, generate an example manifest:

```bash
python tools/build_book_dataset.py --write-example-manifest ./book_manifest.json
```

Then edit the glob patterns so they match your own files and run:

```bash
python tools/build_book_dataset.py \
  --source-root ../Cognos_Storage/source_books \
  --manifest ./book_manifest.json \
  --output ../Cognos_Storage/data/training_data.jsonl
```

### 2. Extend the dataset with any local PDF

`tools/extend_dataset_with_pdf.py` appends one PDF, or a directory of PDFs, to an existing dataset.

Append one PDF:

```bash
python tools/extend_dataset_with_pdf.py \
  --pdf /path/to/book.pdf \
  --topic philosophy \
  --author "Immanuel Kant" \
  --title "Critique of Pure Reason" \
  --language german
```

Append a whole folder of PDFs:

```bash
python tools/extend_dataset_with_pdf.py \
  --pdf /path/to/pdf_folder \
  --recursive \
  --topic literature \
  --subtopic novels
```

Overwrite the output dataset instead of appending:

```bash
python tools/extend_dataset_with_pdf.py \
  --pdf /path/to/book.pdf \
  --replace
```

### Notes about PDF extraction

- The scripts try `pypdf` first.
- If a page looks too empty, they try the local `pdftotext` tool when available.
- Image-only scanned PDFs are **not** OCRed by these utilities.

## Recommended workflow

1. Put your books into `../Cognos_Storage/source_books/`.
2. Build or extend `../Cognos_Storage/data/training_data.jsonl` with the Python utilities.
3. Train in C++ with `./build/cognos_training_demo` or `train` inside `cognos_terminal`.
4. Talk to Cognos with `./build/cognos_terminal`.

## Design notes

- The memory model stores both `instruction` and `output`, so retrieval can match against the question instead of only the answer text.
- The trainer no longer allocates absurd multi-gigabyte tensors. It performs deterministic native ingestion and persists a lightweight model summary.
- Path handling is relative and portable instead of hard-coded to one Windows machine.
- The saved knowledge base supports edges, visual features, and backward-compatible loading for older snapshots when possible.
- The dataset utilities keep all corpus preparation local and offline.

## What was removed

The repo previously contained many repo-local Python patch scripts, temporary fix scripts, and parallel training paths. Those were removed to reduce drift and ambiguity. The two Python files kept now are narrow utilities for local corpus preparation only.
