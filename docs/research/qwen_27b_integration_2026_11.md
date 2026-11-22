# Reusing Cognos with Qwen 27B

**Assessment date:** 22 November 2026. **Source baseline:** Cognos commit `9d6580da975977a3c4839b29c7a638bd5c854788`, plus the small repairs accompanying this document.

## Decision and implementation scope

Cognos is a useful foundation for improving a Qwen-based assistant through persistent memory, retrieval, provenance and verified task execution. Begin with a frozen Qwen checkpoint and measure the contribution of each component. Improving the surrounding system is distinct from improving the model's weights; neither improvement has been established by a 27B experiment in this change set.

| Priority | Work | Intended result | Status |
|---|---|---|---|
| P0 | Match command aliases as complete ordered words/phrases | Coding requests containing `constraints` no longer invoke the `train` alias | Correctness repair discovered in the small-model experiment |
| P0 | Reject invalid fusion readings; suppress identical observations with known provenance | Repeated identical input cannot manufacture additional fusion evidence | Small correctness repair in this change set |
| P0 | Preserve legitimate runtime output; preview model setup without downloads or activation | Reliable answers and reviewable setup | Small correctness repairs in this change set |
| P1 | Persistent inference backend and reproducible baseline | Model remains loaded; requests, outputs and costs are measurable | Proposed |
| P1 | Versioned episodes, trained embeddings and provenance-aware retrieval | Better recall of relevant facts and changes | Proposed |
| P1 | Correlation-aware evidence handling and externally verified revision | Fewer unsupported answers without uncontrolled retry cost | Proposed |
| P2 | Curated adapter training with retention evaluation | Learn recurring skills and corrections | Proposed after frozen-model evaluation |

The delivered fusion repair performs **exact-observation deduplication**, not general correlation handling. Related observations with different values, channels or representations can remain correlated. The runtime repair does not introduce an HTTP server backend. Setup dry-run does not download, serve, benchmark or train Qwen. No 27B inference or training experiment was performed for this assessment. Build and regression-test results, and the separate small-model coding experiment, are reported independently.

## 1. Select the exact model

Official Hugging Face discovery found `Qwen/Qwen3.5-27B`, `Qwen/Qwen3.6-27B`, and `Qwen/Qwen3.8-27B`, with quantized variants. The latest-created release found was Qwen3.8-27B, released in August 2026. Preserve an existing 3.5 or 3.6 installation as a baseline if intended; do not silently replace 27B with 32B. [Q1–Q4]

Qwen3.8-27B is a native vision-language model. Its language backbone has 64 layers: 48 Gated DeltaNet layers and 16 full-attention layers. Native context is 262,144 tokens, with documented YaRN extension to 1,000,000. Thinking is enabled by default; supported reasoning effort levels are `low`, `medium` and `xhigh`, with preserved thinking enabled by default. The advertised language model is 27B; Hub metadata reports approximately 27.7814 billion total parameters. [Q1, Q5]

Cognos memory is complementary to the model's recurrent state. A persistent source store can retain auditable facts across sessions; the model's transient neural state does not provide that storage contract. Replacing attention or adding a Titans-style neural memory module would require a separate training and compatibility investigation. [R10]

### Backend compatibility is an explicit requirement

The current runtime launches `llama-cli` for each `chat` call, passing the model path and prompt files. Consequently, separate drafting and critique requests launch separate processes; repeated loading and initialization can dominate latency for a large checkpoint. This must be measured, not inferred from parameter count alone. The current `ChatOptions` exposes only token limit, context size and temperature. [C1]

Reuse `LocalModelRuntime`, adding a persistent local server implementation. Keep orchestration and storage in C++. The request/response contract should include model revision, quantization, structured tool calls, thinking options, separate reasoning and final content, usage, timeout and cancellation. Do not treat an advertised backend capability as a successful integration test.

Official vLLM and SGLang recipes document Qwen3.8 support. vLLM uses the `qwen3` reasoning parser and `qwen3_coder` tool parser. Pin a compatible engine version and test the selected checkpoint/template. Model-generated tool calls still need Cognos dispatch and returned tool results; hosted-service built-in tools are not automatically present in local weights. [Q6, Q7]

## 2. Reuse memory and retrieval, but strengthen their contracts

The existing graph, SQLite corpus, evidence cards, source identities, relation links and retrieval explanations are useful reusable components. Preserve raw sources alongside derived facts and summaries. Add explicit episode IDs, observation timestamps, known validity intervals, supersession links and verification status.

`Consciousness::interact` sends the raw current query, avoiding stale conversation text in every retrieval. However, `maybe_commit_episode` stores only every third interaction, requires at least 20 response bytes, and retains at most 100 query bytes and 200 answer bytes. Byte truncation can split UTF-8 characters. Add event-driven writes for verified corrections, decisions and outcomes, retaining the underlying transcript or source reference. [C2]

Current vectors also need accurate labeling. `LlamaCppRuntime::embed` returns a hash fallback; the corpus uses character hashing, and the knowledge base uses token/trigram hashing. These are inexpensive lexical features, not learned semantic embeddings. They can miss paraphrases and cross-language equivalence, and similarity should not be interpreted as semantic confidence. [C1, C3, C4]

Introduce an embedding-provider interface and compare a trained multilingual encoder with the existing lexical baseline. Version the encoder, dimension and normalization in the index; rebuilding is necessary when representation changes. Combine lexical and learned retrieval before evaluating graph expansion, so any improvement is not merely the result of replacing weak vectors.

LongMemEval supports decomposing memory evaluation into indexing, retrieval and reading. HippoRAG 2 motivates passage-linked graph retrieval, and REMem motivates time-aware gists and facts. These studies justify comparisons, not the assumption that a graph always outperforms flat retrieval. [R1–R3]

## 3. Confidence and revision need independent evidence

An original passage, its graph fact, its summary and an analytic role repeating that summary are related observations. The exact-duplicate repair prevents one narrow failure mode but does not identify that broader dependence.

For independent measurements, precision accumulation has the form:

$$
P_{new}^{-1}=P_{prior}^{-1}+\sum_i R_i^{-1}.
$$

Repeating one measurement creates false precision if treated as new independent evidence. This mathematical illustration explains the risk; it does not establish Gaussian error distributions or calibrated probabilities for Cognos scores. Fixed priors, uncertainty floors and thresholds in `EvidenceFusionEngine` remain heuristics. A value of 0.8 is not automatically an 80% correctness probability. [C5]

The next design should attach an originating evidence ID and claim ID to each reading, aggregate related representations conservatively, preserve contradictions and distinguish external observations from generated assessments. Matching provenance alone cannot prove either independence or duplication. Two roles using the same model and context are also correlated.

Fit any probability calibration on separate labeled validation data. Evaluate risk versus answer coverage, because abstaining on nearly everything can produce deceptively high accuracy among accepted answers. Keep confidence for retrieval relevance, factual support and action execution distinct.

Use existing Prolog/ProbLog and execution hooks for problems that can be faithfully formalized. For code, use compilation and tests; for arithmetic, executable checks; for factual answers, source support and temporal validity. Formal verification of translated premises cannot certify an unsupported natural-language premise.

Start with one feedback-driven repair attempt and permit a second only when there is new actionable evidence. Self-Refine reported benefits on its evaluated tasks, while other experiments found self-critique could degrade reasoning and that sound external verification supplied the benefit. Both results argue for measured task-specific policies. [R5, R6]

The accompanying [small-Qwen coding experiment](../coding_benchmark_2026_11.md)
found a concrete risk in the current orchestration: final synthesis can replace
a coding draft with a prose description, while the analytic role approves it.
The transport cleanup repair does not enforce this higher-level output contract.
For coding, retain executable candidates, validate the requested format, run
tests, and permit replacement only after the candidate is checked. The small
experiment does not establish how a 27B model would behave.

Store verified outcomes as experience. A system labeling its own answer `mission_success` must not turn that answer into independent factual corroboration or automatically approved training data. Semantic entropy can be an optional escalation signal, but it detects only a subset of hallucinations and requires additional generations. [R4, R7]

## 4. Research evidence and transfer limits

| Study | Relevant finding | Transfer limit |
|---|---|---|
| LongMemEval, ICLR 2025 [R1] | 500 questions covering extraction, cross-session reasoning, time, updates and abstention | Evaluated older models including GPT-4o and Llama 3.1; not Qwen3.8-27B |
| HippoRAG 2, ICML 2025 [R2] | Passage integration and graph retrieval improve several memory tasks in its experiments | New Cognos implementation and Qwen reader require their own ablations |
| REMem, ICLR 2026 [R3] | Time-aware graph memory with iterative retrieval; default reader is GPT-4.1-mini | Reported gains are not Qwen gains; iterative retrieval adds substantial cost |
| Reflexion [R4] | Feedback-derived episodic reflections can improve subsequent task trials without weight updates | Outcome quality and the feedback source determine usefulness |
| Self-verification experiments [R6] | GPT-4 self-critique could fail on Game of 24, graph coloring and planning; external checking helped | Does not prove every modern model fails; motivates an equal-budget control |
| QLoRA; LoRA retention study [R8, R9] | Low-rank tuning reduces training memory and can retain more unrelated capability than full tuning | Acquisition and forgetting remain a tradeoff; neither study establishes a Qwen3.8 result |

REMem's LoCoMo table reports 1.36 million total tokens for embedding RAG, 20.51 million for iterative REMem, and 3.63 million for its single-step variant: approximately 15.1× and 2.7× the first method's totals in that experiment. These are not Qwen latency estimates. Use cheap retrieval first, escalating only when additional evidence is needed. [R3]

LongMemEval also found that incorrectly inferred time ranges can exclude correct evidence. Permit “no reliable time filter” rather than forcing every query into a date interval. [R1]

## 5. Hardware estimates: derived, not measured

Using approximately 27.7814 billion parameters, ideal raw parameter storage is:

| Representation | Calculation | Raw size |
|---|---|---:|
| BF16 | parameters × 2 bytes | 51.75 GiB |
| FP8 | parameters × 1 byte | 25.87 GiB |
| Ideal 4-bit | parameters × 0.5 bytes | 12.94 GiB |

Quantization scales, mixed-precision tensors, recurrent state, vision processing, activations and workspaces add memory. Ideal 4-bit storage is not an actual deployment footprint.

From the official configuration, ordinary BF16 KV storage for the 16 full-attention layers is:

$$
16\times2_{K,V}\times4_{KV\ heads}\times256_{head\ dimension}\times2_{bytes}
=65{,}536\ bytes/token.
$$

| Cached tokens, one sequence | Full-attention KV |
|---:|---:|
| 8,192 | 0.5 GiB |
| 32,768 | 2 GiB |
| 131,072 | 8 GiB |
| 262,144 | 16 GiB |
| 1,000,000 | 61.04 GiB |

Recurrent state, engine allocation and concurrency add memory; FP8 KV changes the calculation. Start with 16K–32K context and retrieval. BF16 weights alone exceed 48 GiB; FP8 offers more headroom on that memory class. Validate 4-bit deployment against its actual format and backend. [Q5–Q7]

QLoRA training cannot be sized from inference alone: sequence length, batch size, checkpointing, optimizer and adapted modules matter. Measure peak use on a small run. Do not automatically reuse old Qwen2.5 module names or assume a successful MLX-to-GGUF export for this architecture. [R8]

## 6. Controlled evaluation and implementation phases

### Phase A — establish a frozen-model baseline

Pin checkpoint revision, quantization, serving build, template, context and generation settings. Implement the persistent runtime behind the existing interface. Exercise final-content extraction, tool-call round trips, timeout and failure behavior.

**Success criteria:** reproducible requests; valid final output; explicit capability failures; latency, tokens and peak-memory records. A mock-runtime test verifies the client contract, not model quality.

### Phase B — isolate retrieval and memory gains

Compare the following arms with the same frozen model:

| Arm | Configuration | Question answered |
|---|---|---|
| A | Bare Qwen with allowed recent history | What does the model already do? |
| B | Full supplied history, when it fits | What can direct context achieve? |
| C | Flat lexical/learned retrieval | What does simple retrieval add? |
| D | C plus Cognos graph and versioned episodes | Does structured memory justify its cost? |
| E | D plus provenance grouping and calibrated abstention | Does evidence handling reduce unsupported acceptance? |
| F | E plus bounded external verification/repair | Does feedback improve task completion? |
| G | Equal-budget self-refinement or extra sampling | Are gains just additional inference compute? |

Use LongMemEval plus held-out source-grounded, correction, contradiction, relation and tool-execution cases. Include Ukrainian/English queries where relevant. Split related sessions and near-duplicate examples together; separate calibration from final evaluation.

**Success criteria:** improved held-out correctness or source support at matched answer coverage and a declared cost budget, without regressions hidden by aggregate scores. Report uncertainty with paired comparisons and session-level resampling where cases share history. If a graph loses to flat retrieval, retain the simpler path for that task.

### Phase C — control revision cost and failure modes

Record retrieval recall, evidence completeness, unsupported-claim rate, correct/incorrect acceptance, necessary/unnecessary abstention, stale-fact use, p50/p95 latency, token totals and calls per task. Track correct-to-incorrect and incorrect-to-correct revisions separately.

Match both total input and output budgets, not only final answer length. Compare reasoning effort settings explicitly. A fast individual turn can still create a slow overall task through retries. Establish maximum attempts before evaluation, and retain first answers for inspection.

**Success criteria:** checker-backed revisions show net improvement under the fixed budget; failure reports distinguish missing evidence, faulty reasoning, invalid translation and runtime errors.

### Phase D — train only after identifying a repeatable gap

Curate verified examples of desired behavior, corrections and tool use. Keep facts that change frequently in versioned memory. Compare small LoRA/QLoRA adapters with the frozen baseline, evaluating the adapter both with and without Cognos. Include old-task replay and general-capability retention tests, explicit activation and rollback.

**Success criteria:** held-out acquisition gains survive retention and deployment checks. Report negative results. Do not claim learning from experience merely because traces were written to disk, and do not promote self-generated unverified answers into training targets.

## 7. Plugin trial record

Hugging Face repository search, repository details and filesystem reads succeeded. They identified exact official model options and supplied model cards/configurations. A truncated README read was completed with an offset read. Listing/detail download counts differed, so popularity counts were excluded from the decision.

SciSpace searches and extraction succeeded for memory, refinement and continual adaptation. One HippoRAG 2 search returned related work instead of the exact paper; primary-source lookup resolved it. Extraction sometimes lacked experimental details or summarized background. Original papers supplied the model identities and cost caveats above. No private Cognos code was sent to these research services. These research-plugin calls did not launch model inference or training jobs; the local small-model coding experiment is reported separately in the [coding benchmark report](../coding_benchmark_2026_11.md).

## Sources

### Official models and serving documentation

- **[Q1]** [Qwen3.8-27B model card](https://huggingface.co/Qwen/Qwen3.8-27B).
- **[Q2]** [Qwen3.5-27B model card](https://huggingface.co/Qwen/Qwen3.5-27B).
- **[Q3]** [Qwen3.6-27B model card](https://huggingface.co/Qwen/Qwen3.6-27B).
- **[Q4]** [Official Qwen3.8-27B FP8 checkpoint](https://huggingface.co/Qwen/Qwen3.8-27B-FP8).
- **[Q5]** [Qwen3.8-27B configuration](https://huggingface.co/Qwen/Qwen3.8-27B/raw/main/config.json).
- **[Q6]** [vLLM Qwen3.8-27B recipe](https://recipes.vllm.ai/Qwen/Qwen3.8-27B).
- **[Q7]** [SGLang Qwen3.8-27B recipe](https://docs.sglang.io/cookbook/autoregressive/Qwen/Qwen3.8-27B).

### Primary research

- **[R1]** Wu et al. [LongMemEval](https://arxiv.org/html/2410.10813v2), ICLR 2025.
- **[R2]** Jiménez Gutiérrez et al. [From RAG to Memory: Non-Parametric Continual Learning for Large Language Models](https://arxiv.org/abs/2502.14802), ICML 2025.
- **[R3]** Shu et al. [REMem: Reasoning with Episodic Memory in Language Agents](https://arxiv.org/html/2602.13530v3), ICLR 2026; implementation details and Appendix F.3.
- **[R4]** Shinn et al. [Reflexion](https://arxiv.org/abs/2303.11366), 2023.
- **[R5]** Madaan et al. [Self-Refine](https://arxiv.org/abs/2303.17651), 2023.
- **[R6]** Stechly et al. [On the Self-Verification Limitations of Large Language Models on Reasoning and Planning Tasks](https://arxiv.org/abs/2402.08115), 2024 preprint; ICLR 2025.
- **[R7]** Farquhar et al. [Detecting hallucinations in large language models using semantic entropy](https://www.nature.com/articles/s41586-024-07421-0), Nature 2024.
- **[R8]** Dettmers et al. [QLoRA](https://arxiv.org/abs/2305.14314), NeurIPS 2023.
- **[R9]** Biderman et al. [LoRA Learns Less and Forgets Less](https://arxiv.org/abs/2405.09673), TMLR 2024.
- **[R10]** Behrouz et al. [Titans: Learning to Memorize at Test Time](https://arxiv.org/abs/2501.00663), 2025.

### Cognos implementation inspected

- **[C1]** [Runtime implementation](../../src/runtime/local_model_runtime.cpp) and [runtime interface](../../src/runtime/local_model_runtime.h).
- **[C2]** [Interaction and episodic writes](../../src/orchestration/consciousness.cpp).
- **[C3]** [Knowledge-base retrieval and embeddings](../../src/memory/knowledge_base.cpp).
- **[C4]** [Corpus retrieval and embeddings](../../src/corpus/corpus_store.cpp).
- **[C5]** [Evidence fusion](../../src/orchestration/evidence_fusion.cpp).
