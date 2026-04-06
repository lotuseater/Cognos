# Cognos improvement report

## Key observations from the original repo

1. `src/main.cpp` did not compile as checked in.
   - It called `KnowledgeBase::train_from_dataset(...)`, but that method did not exist.
   - It called `retrieve_relevant(user_input, 3)`, but the second parameter was a visual-feature vector, not a limit.

2. The code relied on hard-coded machine-specific Windows paths.
   - Example pattern: `C:/Users/Oleh/Documents/GitHub/...`
   - This made the repo non-portable.

3. The native trainer allocated unrealistic tensor sizes.
   - `width = 16384`
   - `w1 = 8192 * width`
   - `w2 = width * width`
   - This is far beyond the practical memory budget for a small demo repo.

4. The repo contained many Python fix-up scripts and parallel training paths.
   - Several were one-off patch scripts that edited C++ files in place.
   - This created maintenance drift and made the true source of record unclear.

5. Retrieval quality was weak because training examples stored only the output text.
   - Questions could not reliably match the original instruction.

6. Model persistence was incomplete.
   - Edges were saved, but old load logic did not consistently restore them.

7. Dataset ingestion was brittle.
   - It parsed JSONL with substring slicing instead of a resilient field extractor.

8. There was no top-level build file or README.

## What was changed

- Removed repo-local Python training and patch scripts.
- Added `CMakeLists.txt` and `.gitignore`.
- Added `README.md` with build, training, and usage instructions.
- Added native storage discovery in `src/common/storage_paths.*`.
- Reworked `KnowledgeBase` to store both `prompt` and `content`.
- Added deduplication, better retrieval scoring, and backward-compatible legacy loading.
- Replaced the impractical giant-tensor trainer with a deterministic native ingestion pipeline.
- Improved logic bridge and orchestration wiring.
- Fixed the terminal and training demos.
- Documented the external storage layout under `../Cognos_Storage`.

## Suggested next steps

1. Add more deterministic unit tests for dataset parsing and retrieval ranking.
2. Extend the knowledge base with edge creation during ingestion.
3. Replace the mock vision module with a real image feature adapter when needed.
4. Add benchmark datasets and reproducible evaluation prompts.
5. If a true neural model is required later, isolate it behind a separate C++ module with explicit memory budgets.
