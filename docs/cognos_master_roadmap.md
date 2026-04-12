# Cognos Master Roadmap

Updated: 2026-04-13

This roadmap tracks the current hybrid Cognos program and is meant to stay live.
Status markers:

- `[done]` implemented and validated
- `[in_progress]` actively being built
- `[next]` the next implementation target
- `[deferred]` intentionally postponed

## Current Baseline

- [done] Local text runtime with hybrid native/LLM orchestration
- [done] Corpus audit and grounded self-knowledge
- [done] Fusion-backed reasoning path
- [done] Relation-aware non-LLM graph reasoning
- [done] Heuristic visual analyzer with bootstrap visual training
- [done] Initial visual grounding improvements and visual intent routing
- [done] Hybrid system research note (`docs/hybrid_system_research_2026_04_13.md`)

## Program Lanes

### Lane 1: Vision Backbone

- [next] Add a pluggable `VisionBackend` abstraction around the current visual path
- [next] Add real image-file ingestion instead of simulation-only input
- [next] Add OCR-backed text extraction with a local-first backend
- [next] Add scene assembly: regions, objects, relations, affordances
- [next] Add replayable visual eval cases and isolated visual test artifacts
- [deferred] Add live screen capture backend
- [deferred] Add richer GUI element detectors beyond OCR + heuristics

### Lane 2: Hybrid Reasoning

- [next] Convert `VisualScene` output into symbolic scene facts
- [next] Project scene facts into Prolog and ProbLog
- [next] Add affordance-aware gating for warnings, disabled actions, and readiness
- [next] Prefer visual/scene-backed answers for UI questions
- [deferred] Add richer action-policy chaining from scene facts to execution plans

### Lane 3: Model Runtime

- [done] Local text runtime via `llama.cpp`
- [next] Add optional multimodal backend scaffolding
- [next] Compare native visual, OCR-enhanced, and optional multimodal visual stacks
- [deferred] Multimodal adapter training after replay/eval stability

## Stage Plan

### Stage A: Docs and Research Packaging

- [in_progress] Add the living roadmap
- [in_progress] Add a broader hybrid architecture survey
- [in_progress] Add Wizard Erasmus visual takeaways
- [in_progress] Add a visual backend options note
- [next] Keep docs updated after each implementation stage

### Stage B: Vision Backend Abstraction

- [next] Introduce `VisionBackend`, `VisualScene`, `OCRResult`, `GroundingResult`
- [next] Keep the current `ScreenAnalyzer` as the native heuristic backend
- [next] Add real file-backed image input

### Stage C: OCR and Replay Harness

- [next] Add a local Tesseract OCR backend
- [next] Add replay store support for screenshot/image cases
- [next] Add deterministic visual eval cases

### Stage D: Scene Graph and Logic Bridge

- [next] Emit structured scene predicates from visual state
- [next] Project scene facts into Prolog and ProbLog
- [next] Preserve provenance and confidence for visual facts

### Stage E: Visual Hybrid Reasoning

- [next] Use visual scene confidence and OCR quality in fusion
- [next] Prefer grounded scene-backed answers on visual questions
- [next] Surface abstention when vision is weak or contradictory

### Stage F: Optional VLM Backend

- [next] Add optional local multimodal backend scaffolding
- [next] Default target: `Qwen2.5-VL-3B`
- [deferred] Heavier optional benchmark: `Qwen2.5-VL-7B`

### Stage G: Knowledge Expansion

- [next] Add broader reliable-source seed packs
- [next] Add visual/UI vocabulary and affordance seeds
- [next] Add cross-modal memory links

### Stage H: Comparative Evaluation

- [next] Compare native-only, local-model-only, hybrid-text, hybrid-visual, optional-VLM
- [next] Maintain a multimodal eval report in `docs/evals/multimodal_eval_report.md`

## Operating Rules

- Keep the system local-first.
- Avoid prompt-specific shortcuts or question-type hardcoding.
- Treat vision as a first-class reasoning input, not only a descriptive side channel.
- Keep the heuristic visual stack as a fallback even after OCR and optional multimodal backends arrive.
- End each major implementation stage with:
  - tests green
  - docs updated
  - commit
  - push
