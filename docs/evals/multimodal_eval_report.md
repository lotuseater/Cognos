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
- optional VLM evaluation is not yet implemented

## Stage B-C Snapshot

- Build: `cmake --build build -j4`
- Validation: `ctest --test-dir build --output-on-failure`
- Result: `100% tests passed`

New visual smoke coverage now verifies:
- real image-file loading
- OCR-enhanced visual scene fusion
- replay case persistence round-trip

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
