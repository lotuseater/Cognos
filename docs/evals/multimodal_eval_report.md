# Multimodal Evaluation Report

Updated: 2026-04-13

This report tracks Cognos performance across visual and multimodal pathways.

## Planned Comparison Modes

- `native-only`
- `local-model-only`
- `hybrid-text`
- `hybrid-visual`
- `optional-vlm-hybrid`

## Current State

- visual grounding exists through the native heuristic analyzer
- OCR-backed scene fusion is now implemented through a local Tesseract backend
- real file-backed image ingestion is implemented
- replay case persistence is implemented
- scene facts now project into native visual memory, Prolog, and ProbLog
- visual affordance gating now surfaces readiness/conflict/blocking signals
- hybrid visual answers now consume `VisualScene` summaries and OCR blocks
- optional VLM evaluation is not yet implemented

## Stage B-C Snapshot

- Build: `cmake --build build -j4`
- Validation: `ctest --test-dir build --output-on-failure`
- Result: `100% tests passed`

New visual smoke coverage now verifies:
- real image-file loading
- OCR-enhanced visual scene fusion
- replay case persistence round-trip

## Stage D-E Snapshot

- Build: `cmake --build build -j4`
- Validation: `ctest --test-dir build --output-on-failure`
- Smoke suite: `104 passed, 0 failed`
- Direct CLI check: `printf 'look\nquit\n' | ./build/cognos`

New hybrid-visual coverage now verifies:
- structured scene predicates are emitted from `VisualScene`
- scene facts persist into visual memory through `SceneBeliefProjector`
- scene predicates are queryable from Prolog
- ProbLog distinguishes safer visual states from blocked ones
- affordance gating flags warning/primary-action conflicts
- direct `look` now stores scene facts and reports mission states

Observed direct `look` behavior on the simulated UI:
- committed `12` grounded scene facts
- surfaced `visual_grounding_ready`
- surfaced `affordance_conflict`
- surfaced `action_blocked_by_visual_evidence`

## Initial Success Bar

- real screenshot ingestion works
- OCR-backed text blocks are extracted with coordinates
- scene predicates are projected into Prolog and ProbLog
- replayable visual cases can be evaluated deterministically
- hybrid visual answers stay grounded and abstain when perception is weak

## This File Will Be Updated After Each Stage

For each stage we should record:
- environment
- active visual backend(s)
- suite size
- pass/fail/abstain summary
- notable wins
- notable regressions
