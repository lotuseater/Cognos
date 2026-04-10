# Cognos Hybrid Architecture Research

## Why Cognos is "Local LLM Plus"

Cognos should not scale by turning `cognos_v1.bin` into a raw dump of every chunk. That makes the graph larger, but it does not make reasoning more reliable. The stronger path is a hybrid:

- A local generative model handles draft generation, paraphrase, synthesis, and language fluency.
- A symbolic and probabilistic layer checks action safety, contradiction pressure, and abstention conditions.
- A durable corpus store keeps the source library searchable without bloating the distilled memory graph.
- The knowledge graph keeps only the distilled semantic, episodic, procedural, visual, and working memories that are worth carrying forward.

This keeps Cognos local-first while avoiding the failure mode where "more training data" only means "more retrieval clutter."

## Why One Model, Two Internal Roles

Phase 1 uses one local model runtime with two internal roles:

- `IntuitiveRole`: proposes plans and drafts answers from graph memory plus corpus evidence.
- `AnalyticRole`: critiques those drafts using Prolog validation, belief/risk estimates, contradiction checks, provenance pressure, and abstention logic.

One model with two roles is the right first step because it delivers planner/reviewer discipline without doubling memory use, model management, latency, or orchestration complexity. It also preserves a single visible Cognos identity.

## Why Corpus Storage is Separate from Distilled Memory

The source library and distilled memory serve different jobs:

- `corpus.sqlite` is for searchable source coverage, OCR metadata, per-chunk content, and source-level summaries.
- `cognos_v1.bin` is for distilled reasoning memory and learned traces.

Keeping them separate lets Cognos:

- grow the corpus much more aggressively,
- preserve provenance and OCR status,
- rebuild or re-distill without losing the conversation-era memory graph,
- and test retrieval quality independently from graph persistence.

## Why Fine-Tuning is Deferred

Fine-tuning a local model too early would hide retrieval and evaluation problems instead of solving them. Before adapters or LoRA/QLoRA work, Cognos needs:

1. reliable PDF and OCR ingestion,
2. high-coverage corpus persistence,
3. a stable local runtime abstraction,
4. grounded dual-role evaluation,
5. and clear regression tests for abstention, contradiction handling, and long-document retrieval.

Once those foundations are stable, adapter-based specialization becomes much safer and easier to measure.

## Near-Term Evolution

The current phase sets up the architecture for later specialization:

- adapter routing for topic-specific local models,
- stronger dense retrieval than the current lightweight hashed index,
- richer document summarization and consolidation heuristics,
- and, if needed later, true dual-model specialization where intuitive and analytic roles use different local backends.

The key research conclusion is that Cognos should evolve as a local hybrid cognitive system, not as a pure retrieval wrapper and not as a monolithic fine-tuned model alone.
