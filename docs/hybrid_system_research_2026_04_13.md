# Hybrid System Research Notes

Date: 2026-04-13

## What We Looked For

We looked for systems that are meaningfully close to Cognos in at least one of these ways:

- hybrid neural + symbolic reasoning
- multimodal grounding, especially vision
- external memory or long-horizon agent structure
- action selection gated by feasibility or verification

## Closest External Patterns

### 1. PaLM-E

Source: https://arxiv.org/abs/2303.03378

Why it matters for Cognos:

- PaLM-E treats visual and embodied state as first-class inputs to a language-centered system rather than as a side attachment.
- The important pattern is not “make everything one giant model,” but “align sensor state with reasoning tokens so planning can stay grounded.”

What to borrow:

- a clearer multimodal state interface
- stronger sensor-to-language alignment
- shared reasoning over text, vision, and action state

### 2. RT-2

Source: https://arxiv.org/abs/2307.15818

Why it matters for Cognos:

- RT-2 turns perception and language understanding into action-oriented outputs.
- The practical lesson for Cognos is that visual grounding should not stop at descriptive facts; it should connect to executable decisions and action candidates.

What to borrow:

- action-oriented visual grounding
- explicit mapping from perception to action candidates
- training/eval that checks whether grounded perception improves downstream decisions

### 3. SayCan

Source: https://say-can.github.io/

Why it matters for Cognos:

- SayCan combines language-based planning with skill feasibility estimates.
- This is very close to Cognos’s Prolog + ProbLog direction: language proposes, feasibility gates decide.

What to borrow:

- keep high-level planning separate from execution feasibility
- score actions with both semantic relevance and real-world executability
- let low-level affordance/value signals veto fluent but unsafe plans

### 4. Socratic Models

Source: https://socraticmodels.github.io/

Why it matters for Cognos:

- Socratic Models show that strong systems can emerge from coordinated specialists rather than a single monolith.
- This matches Cognos’s dual-role orchestration and suggests pushing further on specialist composition.

What to borrow:

- explicit specialist roles
- language as the interchange format between subsystems
- a cleaner contract between perception, reasoning, memory, and critique

### 5. NS-VQA / neuro-symbolic visual reasoning

Source: https://arxiv.org/abs/1810.02338

Why it matters for Cognos:

- NS-VQA turns perception into structured scene representations and executes symbolic reasoning over them.
- Cognos’s current visual stack is still too surface-level; this paper family argues for object-centric and relation-centric visual memory.

What to borrow:

- scene graphs instead of only coarse zone summaries
- executable visual queries over structured scene state
- separating “what is visible” from “how to reason about it”

### 6. Florence-2

Source: https://www.microsoft.com/en-us/research/publication/florence-2-advancing-a-unified-representation-for-a-variety-of-vision-tasks/

Why it matters for Cognos:

- Florence-2 is a promptable vision foundation model spanning captioning, detection, grounding, and text extraction.
- The lesson is that Cognos should move toward a pluggable perception backend that can do several vision tasks through one interface.

What to borrow:

- promptable visual tasks
- OCR + detection + grounding in one pipeline
- better visual supervision than hand-crafted heuristics alone

### 7. MemGPT

Source: https://arxiv.org/abs/2310.08560

Why it matters for Cognos:

- MemGPT focuses on memory hierarchy and paging rather than raw model size.
- That is directly relevant to Cognos’s memory graph, corpus store, and episodic drift issues.

What to borrow:

- stricter memory tiering
- promotion/demotion rules between working, episodic, semantic, and archival memory
- compaction and paging instead of naive accumulation

### 8. Voyager

Source: https://arxiv.org/abs/2305.16291

Why it matters for Cognos:

- Voyager emphasizes skill accumulation, self-verification, and open-ended improvement.
- Cognos can use a similar idea for procedural memory and tool-using skills.

What to borrow:

- verified skill library growth
- explicit skill retrieval before planning from scratch
- evaluation tied to reusable competence, not just single-turn answers

## What This Means For Cognos

### High-Value Architecture Upgrades

1. Make the perception layer pluggable.

- Keep the current native `ScreenAnalyzer`, but turn it into one backend.
- Add a future `VisionBackend` interface for OCR, detection, grounding, and captioning.
- Treat visual output as structured objects/regions/relations, not only free-text facts.

2. Add an object-centric visual memory format.

- Store visual objects, relations, and screen regions as explicit nodes:
  - `button(save)`
  - `warning_region(top_right)`
  - `text_region(main_document)`
  - `inside(button, dialog)`
- This is closer to NS-VQA and would make Prolog/ProbLog much more useful.

3. Strengthen feasibility gating.

- Cognos already has symbolic/probabilistic gating.
- The next step is to score planned actions against visual affordances and UI state before execution, more in the spirit of SayCan.

4. Separate durable skill memory from transient traces.

- Keep growing procedural memory, but make it verified and compact.
- Do not let conversation traces dominate retrieval for factual queries.
- Promote only high-value reusable procedures into the skill layer.

5. Add a scene-graph style bridge between vision and logic.

- Visual grounding should emit structured relations that Prolog can query directly.
- Examples:
  - `visible(button_save).`
  - `located_in(button_save, lower_right_panel).`
  - `warning_present(dialog_1).`
  - `text_dense(document_region).`

## Visual-System Improvements We Should Pursue Next

### Immediate

- real screenshot ingestion instead of simulation-only visual input
- OCR for text regions
- object/button/dialog detection
- scene graph extraction for UI state
- visual confidence calibration

### Near-Term

- visual replay buffer for training and regression tests
- multimodal eval set for UI understanding, OCR, and warning/affordance detection
- cross-modal retrieval: text query -> visual memory node -> symbolic rules -> answer

### Longer-Term

- optional local VLM backend
- visual grounding into executable skills
- multimodal adapter training using grounded UI/screenshot data

## My Own Take

The strongest path for Cognos is not to imitate a single giant multimodal model. It is to become a more disciplined hybrid:

- a local language model for synthesis
- a stronger perception stack for screen and image grounding
- a symbolic/probabilistic gate for safety and feasibility
- a memory system with stricter hygiene and promotion rules

In that design, Cognos becomes better not by pretending to be one monolith, but by becoming a more coherent cognitive system.
