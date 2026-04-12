# Hybrid Architecture Survey

Updated: 2026-04-13

This note compares Cognos to nearby hybrid or multimodal systems and highlights what is worth borrowing.

## Closest Reference Systems

### PaLM-E

Source: https://arxiv.org/abs/2303.03378

Useful pattern:
- perception should be part of the reasoning state, not bolted on after the fact

Implication for Cognos:
- visual observations should become structured scene state that the planner and critic can consume directly

### RT-2

Source: https://arxiv.org/abs/2307.15818

Useful pattern:
- visual grounding should improve downstream action choice, not just caption quality

Implication for Cognos:
- visual affordances should feed action gating and risk assessment

### SayCan

Source: https://say-can.github.io/

Useful pattern:
- language proposes; feasibility estimates gate

Implication for Cognos:
- keep using fluent planning or synthesis, but let Prolog, ProbLog, and visual affordances veto unsafe or unsupported actions

### NS-VQA

Source: https://arxiv.org/abs/1810.02338

Useful pattern:
- convert perception into a structured scene representation and reason over that structure symbolically

Implication for Cognos:
- move beyond coarse visual facts toward explicit objects, regions, relations, and scene predicates

### MemGPT

Source: https://arxiv.org/abs/2310.08560

Useful pattern:
- memory hierarchy matters as much as raw model size

Implication for Cognos:
- visual replay traces should stay transient unless promoted; durable visual knowledge should be distilled and linked

### Voyager

Source: https://arxiv.org/abs/2305.16291

Useful pattern:
- improvement should produce reusable verified skills, not only one-off good answers

Implication for Cognos:
- visual procedures and affordance checks should eventually become durable procedural memory

## GUI / Visual Agent References

### OS-ATLAS

Source: https://arxiv.org/abs/2410.23218

Relevant idea:
- open-source GUI grounding improves when trained on large cross-platform element corpora

What Cognos should borrow:
- element-centric scene representation
- screenshot-to-UI-element grounding as a first-class eval axis

### UI-TARS, GUI-Actor, CogAgent, ScreenSpot-style work

Relevant idea:
- GUI agents benefit from dedicated grounding/eval pipelines instead of generic image QA

What Cognos should borrow:
- replayable visual cases
- GUI relation evaluation
- better distinction between OCR text, clickable elements, and structural containers

## What Cognos Already Does Well

- hybrid text pipeline with native memory, corpus retrieval, fusion, Prolog, ProbLog, and local LLM synthesis
- explicit audit and groundedness machinery
- a non-LLM reasoning path that is more than plain retrieval
- an existing visual foothold instead of starting from zero

## Main Gaps

- no pluggable visual backend interface yet
- no real screenshot ingestion path
- no OCR-backed scene understanding
- no durable scene graph representation
- no multimodal evaluation report yet
- no optional multimodal runtime path

## Recommended Direction

The best next architecture is not a monolithic multimodal model. It is a stricter hybrid:

- local text model for synthesis
- native heuristic + OCR perception baseline
- optional local multimodal backend when available
- scene facts projected into logic and probability
- replay/eval infrastructure that makes improvements measurable
