# Wizard Erasmus Visual Takeaways

Updated: 2026-04-13

This note records what is genuinely useful from `/Users/oleh/Documents/GitHub/Wizard_Erasmus` for Cognos’s visual path.

## What To Borrow

### 1. Isolated visual harnesses

Wizard Erasmus uses an isolated visual harness rather than testing against a live user profile or live repo state.

Why this matters for Cognos:
- visual regressions should be replayable
- screenshot/OCR tests should not depend on the user’s live environment

### 2. OCR-before-action verification

Wizard’s automation helpers verify that the command palette or terminal is actually visible before typing blindly.

Why this matters for Cognos:
- perception should gate higher-level actions
- scene understanding should confirm visibility, state, and affordance before execution

### 3. Deterministic control/test channels

Wizard uses structured control artifacts instead of scraping UI state loosely.

Why this matters for Cognos:
- replay cases should have stable expected OCR blocks, scene relations, and answer constraints

### 4. Safe rollout mindset

Wizard validates the visual path in isolated runs before broader promotion.

Why this matters for Cognos:
- new OCR or multimodal backends should be added behind explicit health checks and replay tests

## What Not To Copy

- server-dependent runtime assumptions
- extension-specific orchestration details
- product-specific shell/tree UX expectations

## Cognos Translation

We should adapt the pattern, not the product:

- `PerceptionReplayStore` instead of live-only visual tests
- backend health and capability reporting before use
- visual confidence and affordance gating before action
- deterministic multimodal eval cases under source control
