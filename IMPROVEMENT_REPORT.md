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

## v3.2 "smarter retrieval & reasoning" pass

The retrieval path, graph growth, and synthesis were rewritten to make the
system qualitatively sharper without adding external dependencies.

### Retrieval scoring (knowledge_base.cpp)

- **IDF-weighted lexical score.** Replaced raw token-overlap with
  `log((N+1)/(df+1))+1` IDF, using a new `document_frequency_` index so rare
  discriminating terms dominate over stop-word-like filler.
- **Phrase match bonus.** New 10% weight for consecutive bigram hits on top
  of the bag-of-words score — an exact phrase like `quantum entanglement` now
  outranks a document that only contains the two tokens in isolation.
- **Dense vs visual split.** `vector_similarity` split into `dot_product`
  (for pre-normalized hash embeddings) and proper `cosine_similarity` (for
  visual features whose scale is not guaranteed).
- **Salience-aware forgetting.** Forgetting penalty reduced by a
  `0.5 * salience_floor` rebate so high-salience memories decay more slowly,
  and superseded/contradicted statuses are still penalised multiplicatively.
- **New weights** sum to ≤1.0 and include phrase + dense + lexical + recency
  + trust + graph + usage + confidence + visual − forgetting.

### Memory dynamics

- **`last_decayed_at` anchor.** Added a new timestamp field and migrated the
  binary schema from v3 → v4 (backward-compatible loader). `decay_memories`
  now computes the interval since the previous decay instead of since last
  access, so repeated decay cycles within the same window no longer compound
  silently.
- **Contradiction lineage.** When a fact is superseded, an explicit
  `contradicts` back-edge is now created alongside the existing `supersedes`
  edge so the graph is walkable in both directions.
- **`top_salient_nodes(limit)`.** New public accessor that returns the
  highest-salience active nodes (filters out superseded/contradicted).
- **`auto_link_related(seed_id, max_new_edges)`.** New method: on every
  insert, the KB scores other nodes by Jaccard token overlap + topic match +
  author match, and wires up to 5 `related_to` edges when the similarity
  crosses 0.22. Skipped automatically above 4000 nodes to stay cheap on
  large persisted graphs.
- **`forget_node(id)`.** New method: removes the node, cleans its
  fingerprint, decrements every token's document frequency, and drops all
  incident edges + adjacency entries in one call.

### Synthesis & orchestration

- **Multi-memory synthesis.** `PlannerAgent::synthesize_response` and the
  `answer_user` executor branch now compose from the top 2–3 distinct
  retrieved memories instead of parroting only the first hit, skipping
  containment duplicates and annotating the supporting pieces with
  `author`/`source_type` when available.
- **Retrieval no longer polluted by conversation history.**
  `Consciousness::interact` used to wrap the current turn with a rolling
  `[conversation context]` block and hand the wrapped string to
  `run_mission`, which then used it as the retrieval query — stale turns
  poisoned every search. The raw user prompt is now passed through; past
  turns are still preserved as episodic memories via `maybe_commit_episode`
  and surface through retrieval when genuinely relevant.

### Terminal UX (main.cpp)

- Banner bumped to Cognos v3.2.
- New interactive commands: `memory [N]`, `recall <query>`,
  `explain <query>`, `forget <mem_id>`, `decay`. `explain` prints the full
  score breakdown (lex/dense/phrase/recency/trust/graph/usage/conf/visual
  and forgetting penalty) for each match.

### Test coverage

The roadmap smoke suite grew from 16 → 24 tests. New cases cover:

- non-compounding decay across multiple calls within the same window
- auto-linking of topically related facts
- phrase-bonus beating pure bag-of-words on an exact-phrase query
- IDF ranking surfacing rare discriminating terms above a noisy flood
- `forget_node` removing a memory and leaving siblings intact
- `top_salient_nodes` skipping superseded facts
- multi-memory synthesis through `TeamOrchestrator::run_mission`
- `last_decayed_at` persisting across save/load round-trips
