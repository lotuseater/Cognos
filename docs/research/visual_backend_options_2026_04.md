# Visual Backend Options

Updated: 2026-04-13

This note compares the visual backend options for Cognos on the current local-first machine.

## Option 1: Native Heuristics

Current state:
- already present
- fast
- local
- no extra dependencies

Strengths:
- stable fallback
- useful for coarse color/layout/warning/action-region facts

Weaknesses:
- weak on text
- weak on real screenshots outside the bootstrap layout
- not enough for structural GUI reasoning by itself

## Option 2: Tesseract OCR

Local status:
- available on this machine

Strengths:
- local-first
- good fit for text extraction and confidence-scored text blocks
- easy to combine with the current heuristic backend

Weaknesses:
- OCR only, not a full GUI/object detector
- needs post-processing to become scene structure

## Option 3: Optional promptable vision backend

Reference direction:
- Florence-2 style unified perception tasks

Strengths:
- one interface can support OCR, grounding, captioning, and localization

Weaknesses:
- heavier local setup
- may not be practical as the default path on the current machine

## Option 4: Optional local VLM backend

Default candidate:
- `Qwen2.5-VL-3B`

Heavier optional benchmark:
- `Qwen2.5-VL-7B`

Strengths:
- much better open-ended screenshot understanding
- useful for fallback or comparison when OCR + heuristics are insufficient

Weaknesses:
- heavier latency and memory footprint
- should remain optional and health-gated

## Recommended Default Stack

Phase 1 default:
- native heuristic backend
- OCR backend
- fused scene assembler

Phase 2 optional:
- add VLM backend when a local model is present and healthy

## Decision

For Cognos, the right default is:

- keep native heuristics as fallback
- add Tesseract OCR now
- add optional VLM support as an enhancement layer, not a requirement
