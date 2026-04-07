Yes. This wishlist can be turned into a sane build plan instead of a dragon made of TODO notes 🐉

**“Festina lente.”**  
**“Поспішай повільно.”**

The core idea is this: **one visible consciousness, two hidden roles, one shared world model, one memory spine, one reasoning hub**. That gives you the “single self” feeling without paying for a tiny parliament inside the machine.

Your current snapshot already has the right bones, but not yet the right circulation:
- `main.cpp` still routes normal interaction to `NativeTrainer::generate_response()`
- `Consciousness` is not yet the real runtime brain
- `TeamOrchestrator` is one-pass planner/validator/worker
- `LogicSolverBridge` is a fact checker, not real Prolog
- `probability.cpp` is a small log-odds helper, not a belief engine
- `visual_processor.cpp` is still basic zone/RGB/edge-density vision
- `KnowledgeBase` already has `edges`, `use_count`, `decay_rate`, `confidence_db`, but retrieval does not yet really exploit graph structure, forgetting, or contradiction lineage

So the plan should not start with more model size. It should start with **control flow, memory, and reasoning**.

## 1. Target architecture

Make `Consciousness` the real entry point.

```text
main.cpp
  -> Consciousness::interact(user_input)
       -> DeliberationLoop
            PlannerAgent
            ReviewerAgent
       -> ExecutionController
            Planner-as-Actor
            Reviewer-as-Overseer
       -> ReasonerHub
            PrologBridge
            BeliefEngine
       -> MemorySystem
            Working
            Episodic
            Semantic
            Procedural
       -> VisionReasoner
       -> LearningLoop
```

### Single consciousness, two agents
Use **one underlying base model**, but invoke it in two roles:

- **Planner**: proposes plan, revises it, later becomes actor
- **Reviewer**: critiques plans, reviews each action step, can modify, redirect, or stop

That preserves coherence and saves compute. Two masks, one face 🎭

## 2. Internal planner/reviewer protocol

Implement exactly the loop you described:

### Deliberation
- `plan_v1` by Planner
- `feedback_v1` by Reviewer
- `plan_v2` by Planner
- `feedback_v2` by Reviewer
- `plan_v3` by Planner
- `feedback_v3` by Reviewer
- `plan_v4` by Planner, **accepted automatically**

Then execution starts.

### Execution
For each plan step:
1. Planner proposes next action
2. Reviewer returns one of:
   - `APPROVE`
   - `MODIFY`
   - `REPLAN_STEP`
   - `STOP`
3. If approved, execute
4. Observe result
5. Update memory and belief state
6. Move to next step

Important nuance: the 4th plan can be “accepted automatically” by the deliberation controller, while **hard logical or safety gates** can still block execution of a step later. That keeps your requirement intact without letting the system confidently walk into a wall.

### Use structured outputs
Do not let the agents chat freely. Use tight JSON-like schemas.

Planner output:
```json
{
  "goal": "...",
  "assumptions": ["..."],
  "steps": [{"id":"s1","action":"...","preconditions":["..."],"expected":"..."}],
  "risk_notes": ["..."],
  "confidence": 0.73
}
```

Reviewer output:
```json
{
  "status": "MODIFY",
  "issues": ["missing precondition X"],
  "suggested_changes": ["swap step 2 and 3"],
  "hard_stops": ["..."],
  "confidence": 0.81
}
```

That will save tokens and make the system much easier to debug.

## 3. Phase-by-phase implementation plan

## Phase A. Refactor the entry point and orchestration

### Goal
Turn `Consciousness` into the real runtime brain.

### Changes
- In `src/main.cpp`, replace direct `engine.generate_response(user_input)` with `consciousness.interact(user_input)`
- Expand `src/orchestration/consciousness.*` so it owns:
  - memory
  - reasoner hub
  - planner/reviewer loop
  - execution controller
- Replace `ValidatorAgent` with `ReviewerAgent`
- Replace `WorkerAgent` with `ActionExecutor` plus reviewer oversight
- Keep a **shared blackboard**:
  - current goal
  - retrieved evidence
  - current plan version
  - step outcomes
  - uncertainty state

### Done means
- normal app interaction goes through `Consciousness`
- planner/reviewer produce 4 plan variants
- plan/review history is logged internally
- planner becomes actor during execution

This is the most important refactor. Without it, the rest is fancy furniture in a house nobody enters.

## Phase B. Build the 4-store memory spine

### Stores
1. **Working memory**  
   Current task, active entities, open questions, selected evidence, current plan, current action step
2. **Episodic memory**  
   What happened: user requests, plans, reviews, actions, outcomes, failures, corrections
3. **Semantic memory**  
   Stable facts, user preferences, domain knowledge, tool facts, learned world knowledge
4. **Procedural memory**  
   Successful recipes, reusable plans, tool-use patterns, recovery strategies

### Retrieval pipeline
Use the hybrid retrieval plan you selected:

**Combine lexical search, dense retrieval, recency, source trust, and graph proximity. Then rerank the shortlist.**

### Actually use graph edges, `use_count`, and forgetting
Add relations such as:
- `supports`
- `contradicts`
- `supersedes`
- `caused`
- `depends_on`
- `about`
- `authored_by`
- `observed_in`
- `preferred_by_user`

Use forgetting as **controlled decay**, not deletion by panic.

### Contradiction handling
**New facts should not simply overwrite old facts. Mark them as `supports`, `contradicts`, or `supersedes`, with timestamps and confidence.**

### Done means
- retrieval can filter by author/topic/source
- memory can explain why an item was retrieved
- contradiction lineage exists
- stale facts are de-prioritized, not blindly reused

## Phase C. Add a real symbolic + probabilistic reasoning hub

### Part 1. Deterministic logic: SWI-Prolog
Replace `LogicSolverBridge` with a real `PrologBridge`.

Use Prolog for:
- hard preconditions
- forbidden actions
- capability rules
- safety invariants
- dependency checks
- contradiction checks
- plan validation

### Part 2. Extended probabilistic reasoning
Build a C++ `BeliefEngine` with:
- **Beta distributions** for uncertain binary facts
- **Dirichlet/categorical beliefs** for multi-choice states
- **source reliability** priors
- **time decay**
- **expected utility** for actions

### Decision policy
Execute only if:
- all hard Prolog constraints pass
- `P(harm)` stays below threshold
- expected utility stays above threshold

## Phase D. Add visual reasoning, not just visual sensing

### New visual stack
1. **Perception**
2. **Grounding**
3. **Scene graph**
4. **Reasoning**

### Done means
- visual facts enter memory with provenance and confidence
- reviewer can request re-inspection
- planner can condition actions on visual state

## Phase E. Make learning coherent

### Three learning loops
1. **Memory learning**
2. **Policy learning**
3. **Model adaptation**

### Split `NativeTrainer`
Split it into:
- `MemoryIngestor`
- `AdapterManager`
- `EvalRunner`

Also fix dataset ingestion so metadata from `build_book_dataset.py` is actually parsed and stored.

## 4. What LoRA and QLoRA are, exactly

In plain English:
- **LoRA** = “teach the model by attaching a small corrective patch”
- **QLoRA** = “teach the model with the same patch, but keep the base model packed into a much smaller 4-bit suitcase”

## 5. Use prefix caching

Use it when:
- planner and reviewer share a large system prompt
- you keep a stable tool schema
- you run multiple internal passes per user turn

## 6. File-by-file build order

1. `src/main.cpp`
2. `src/orchestration/consciousness.*`
3. `src/orchestration/team_orchestrator.*`
4. `src/logic/solver_bridge.*`
5. `src/core/probability.*`
6. `src/memory/knowledge_base.*`
7. `src/vision/visual_processor.*`
8. `src/training/trainer.*`
9. `tools/build_book_dataset.py`

## 7. The first evals to add

- Recall a user correction after many turns
- Handle conflicting facts with timestamps
- Retrieve only from a specified author/topic/source
- Answer a question requiring whole-document understanding, not one chunk
- Recover a task after interruption
- Explain why a retrieved memory was selected
- Refuse to overstate when memory is weak or conflicting
- Planner produces 4 plan versions after exactly 3 review passes
- Reviewer can modify an action step before execution
- Reviewer can stop execution on hard logical violation
- Visual evidence updates symbolic and probabilistic belief state correctly

## 8. Priority order for limited resources

1. **Make `Consciousness` the real entry point**
2. **Implement planner/reviewer + execution oversight**
3. **Build 4-store memory**
4. **Hybrid retrieval + reranking**
5. **Graph edges, `use_count`, forgetting**
6. **Contradiction handling**
7. **SWI-Prolog bridge**
8. **Expanded probabilistic reasoning**
9. **Eval suite**
10. **Visual reasoning**
11. **LoRA / QLoRA adapters**

## 9. Final recommendation

The cleanest implementation of your wishlist is:
- **One consciousness**
- **Two internal roles**
- **Shared blackboard**
- **4-store memory**
- **Hybrid retrieval**
- **Graph + contradiction lineage**
- **SWI-Prolog for hard logic**
- **BeliefEngine for uncertainty**
- **Visual grounding into memory and logic**
- **Learning through consolidation first, fine-tuning later**
