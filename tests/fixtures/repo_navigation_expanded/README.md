# Expanded source-context fixture — prepared, not measured

This sixteen-task miniature Python repository is a reusable follow-up to the
original eight-task navigation study. **No Qwen generation has been run on this
expanded fixture in the November 2026 evaluation.** The user's later clarification
prioritized actual Codex solvers using Graphify and Serena on WizardErasmus.
Preparation success is not a model-accuracy result.

The frozen fixture SHA-256 is
`64d18a61f62a16b527544a28d896c9cf1fe1b6a63e30d64e05dc79fd1ca7c8f3`.
The source manifest contains 43 public files: 42 Python files and one README.
Tests and reference answers remain outside the public project.

## Prepared controls

| Arm | Context |
|---|---|
| `target_only` | Task and target source without helper definitions |
| `lexical` | Complete public import files when they fit, then scoped exact-word `rg` windows if needed |
| `serena` | Actual Serena/Pyright definition bodies selected from public imports and bounded direct-call traversal |

The host selects retrieval requests; this fixture does not test autonomous Qwen
tool choice. AST extraction is a source-fidelity check and is not a separate
inference arm. The scoped lexical baseline is allowed complete definitions.

Each task has three public and seven hidden requirement groups. Before any model
inference, references passed all 160 groups, an independent reviewer approved
the specification/check mapping, and all sixteen intentional semantic mutants
were rejected. These checks validate the fixture, not a model.

Actual Serena supplied 43 definition bodies. Every body was compared with the
public source and matched exactly. Preparation used Serena 1.2.0 at fork commit
`ab98ea676253e7a4efee7bc9f9aa7caf51cc6c52`. The 1,500-token context allowance is a
ceiling: the largest prepared context is 371 tokens and the largest user prompt
is 695 tokens. Complete fenced reference solutions require 29–221 tokens under
the pinned 1.5B tokenizer, fitting the proposed 512-token output ceiling.

## Coverage

The tasks cover canonical snapshot serialization, layered settings and tombstones,
typed retry behavior, incremental binary frames, capacity-constrained scheduling,
account projections, expiring caches, opaque cursors, permission differences,
build matrices, atomic account transactions, routing, upload batches, cyclic
links, bit fields and rational interpolation. They are newly authored custom
examples of familiar programming patterns, not a contamination-free benchmark.

## Reuse

The separate controller is `tools/expanded_navigation_benchmark.py`. Its stages
are `validate`, `prepare` and `run`; `--output` must name a new directory. The
`prepare` stage needs the model tokenizer and the actual Serena Python executable.
The `run` stage consumes frozen preparation and the Cognos benchmark executable,
model and llama.cpp wrapper. Inspect `--help` for exact arguments.

Keep outputs separate per model, preserve all prepared prompts, and recheck token
budgets for a different tokenizer before inference. Report this fixture separately
from the function-repair and real-repository Codex trials. Until inference is run,
the measured model-call count remains **zero**.
