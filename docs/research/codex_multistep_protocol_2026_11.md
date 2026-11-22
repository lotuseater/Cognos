# Harder multistep Codex study: pre-inference protocol

## User direction and measurement decision

The user requested another bounded attempt to recover input-token usage and authorized a fallback to output tokens and time if recovery fails, with more complex multistep tasks. The additional read-only investigation found a documented thread-usage route but could not initialize its server. Actual input, output and reasoning counters remain unavailable. Its evidence is in `docs/evals/codex_multistep_2026_11/native_usage_followup.json`.

This new study uses **recorded authored-output tokens** as its primary output metric. They are exact `tiktoken==0.12.0` / `o200k_base` counts of the canonical JSON request payloads authored by the solver: commands, emitted code, diagnostic scripts, notes, ledgers and complete final reports. All start, note and finish payloads count. Top-level external tool responses are excluded. Subprocess stdout and tool results are not model output. Saved final source files are not counted again after their creation text has already been counted. The raw payload and exact counted canonical text are retained.

This is a transparent visible-output measure, **not native model output usage or billing tokens**. It excludes hidden reasoning, unexposed prompts/context, host JavaScript/CLI transport wrappers and a fixed final acknowledgment outside the recorder. Native fields remain null. No input-efficiency claim will be inferred from the output count. All substantive work after bootstrap must use the recorder, including ledger/note writes, failed requests and retries. Any outside-recorder work is disclosed as a measurement gap, not retroactively fabricated.

Task time runs from the recorder's start to its finish and includes inference between operations, commands, navigation and verification. Operation time is separate. Agent bootstrap, orchestration gaps, shared-host contention and user interruptions are reported separately or qualified. The sum of parallel stage times is agent work time, not end-to-end wall time. A known interruption is recorded without restarting the task clock invisibly.

## Why the tasks change

The earlier six-task navigation and 24-scenario workflow studies reached a ceiling on frozen correctness checks. Their submitted candidates and scores remain unchanged. The new tasks involve larger source surfaces, coupled behavior, real dispatch/integration paths and sequential handoff. They do not reuse the post-hoc traceback counterexample as a new unseen task. They are deliberately authored engineering cases, not a standard benchmark or proof of training-data novelty.

Four scenarios are planned, each with **two fresh-context repetitions per condition**. Repetitions are not claimed to use independent random seeds, because provider sampling controls are not exposed. Conditions inherit the same available solver configuration with no model override. Fresh contexts never see other candidates, reference patches, private checks or outcomes. No fixture author solves its own task.

## Navigation comparison

Two new feature requests start from the unchanged, pinned WizardErasmus source closure at commit `4f2b4faeaa085115d14df3af8c99ef6cd44ad957`. One coordinates deterministic bounded graph exploration across persistence, façade and dispatch. The other adds atomic working-memory batch reconciliation across the same layers. Each requires multiple existing modules and interacting contracts. The public request describes observable behavior/API requirements without giving an exact edit-file list. Broad production scope is supplied without revealing reference targets.

Four conditions each solve both tasks twice, yielding **16 final navigation outcomes**:

1. Ordinary capable Codex: source search, reads, edits, execution and self-authored tests.
2. Actual connected Graphify plus the same ordinary tools.
3. Actual local Serena/Pyright plus the same ordinary tools.
4. Explicit requirements/evidence workflow plus the same ordinary tools.

Graphify and Serena must each be used for at least one genuine navigation action; additional use is the solver's choice. These calls count toward the same operation/time budget. The structured arm records the active contract, competing uncertainty where applicable, the evidence used for decisions and check-to-source identity. It does not receive an oracle plan or stronger tests. No condition is forbidden from ordinary sound engineering practices.

Graphify responses must retain their indexed commit. An answer from the pinned initial commit is evidence about initial source. Changed files must be read from the candidate when freshness matters. The recorder filters query results to nodes inside the same public source closure available to every arm. Unfiltered provider responses are retained for controller audit only and are not shown to the solver. Unknown response formats, wrong commits/repositories and partial responses are disclosed and require ordinary source fallback. Serena runs against that trial's public source copy in isolated state; its setup and query work within the task is charged. Full upstream clones are not vendored into the deliverable.

Each navigation run gets **40 substantive operations, 600 seconds and four controlling public-check invocations**. The ordinary comparison is not weakened to a one-shot prompt. Source reads, edits, helpers, ledgers and diagnostics all count. Graphify uses its actual `query_graph` interface in this comparison, with a maximum 12,000-token requested context budget and eight seeds per call; this does not benchmark every Graphify operation. Larger task difficulty is not introduced by giving one arm less information or a smaller budget.

## Sequential handoff comparison

Two new repository-style systems exercise combined ideas from Cognos, the probabilistic tracker, WizardErasmus, Codex task memory and SlavaTask. One is an offline record synchronization service; the other is a durable job scheduler with leases. Each has multi-module state, ordering, compatibility, validation and atomicity requirements.

Each task/repetition follows this actual generated-work sequence:

1. A fresh author performs the stage-one request, using **30 operations / 480 seconds / four public checks**, then freezes its actual candidate and report. The author sees no stage-two request or checker. Private assessment is deferred.
2. That exact stage-one snapshot is attached to two fresh note-producer contexts. They see the same past request, public history, source and executed evidence. One produces a generic handoff; the other uses an explicit active-request, constraints, progress, source-identity and uncertainty structure. Each gets **three reads plus one note write, 120 seconds and 1,800 characters**. Notes are model-generated, not author-written reference answers. The upcoming stage-two requirements remain withheld.
3. Two fresh stage-two solvers receive identical frozen stage-one source, the corresponding produced note, the newly revealed stage-two request and the same full prior public history. Each has **40 operations / 600 seconds / four public checks**. Full prior public contracts, executed visible stage-one trace and source remain available in both arms. Ordinary continuation uses normal engineering tools; the structured workflow additionally makes contract preservation, evidence identity, stale/derived evidence and source-bound verification explicit.
4. Both final candidates are frozen before private grading. A failed or partial stage-one draft still proceeds as the shared actual starting point; it is not replaced with a reference implementation.

Two tasks × two repetitions × two final policies yield **eight final handoff outcomes**. Four shared stage-one drafts and eight actual note producers are ancillary measured stages. Together with navigation, the study plans **24 final outcomes and 36 physical stages**.

For policy comparison, each handoff final policy is charged its shared stage-one author, its own note producer and its own stage-two solver. Physical totals count the shared author once. A whole pipeline's budgets and output/time are distinct from its final-stage budget. The bundle does not isolate the causal contribution of each source repository's individual idea.

## Fixture validity and freeze

Before any solver run, each public request is mapped to named private requirement groups. Reference implementations must pass all groups; unchanged source must demonstrate meaningful missing behavior; plausible semantic mutants must be detected. Public checks exercise real candidate code. The private checks test declared requirements and interactions, not style or unannounced behavior. An independent review checks the contract/checker relationship before the freeze.

Controller-only private checkers, references and validation records never enter public trial roots. Stage-two instructions/checkers are not included in stage-one or note-producer roots. Each public root receives immutable input hashes, initial Git identity, explicit allowed production scope and exact controlling-check argv. The recorder and public fixture hashes are frozen before inference. No contract or checker changes to fit an observed candidate are allowed. Corrections required by a genuine fixture defect invalidate the affected comparison and must be explicitly versioned and repeated.

The controller independently compares recorder-start source and protected-input identities against the prepared file manifest, and verifies the fixture freeze before attaching a handoff. Final project membership also rejects undeclared new files and symlinks outside the permitted scratch area. Serena may normalize its project configuration, but its Python language, read-only mode and excluded benchmark/Git paths must remain. A missing handoff artifact is a recorded failed stage; it must never be silently replaced with a reference note or removed from the planned denominator.

No model-solver calibration is used on these four tasks. Reference implementation work and mutation checks establish fixture semantics, not task difficulty for Codex. If this study also reaches a ceiling, that result will be reported rather than changing the score or shrinking budgets after observing success.

## Scoring and analysis

Primary quality is complete-task success with source integrity, accompanied by **named requirement-group coverage**, compatibility/preservation groups, atomicity/failure behavior, and stage-one requirements retained after handoff. Show partial results; never hide a timeout, invalid patch or unavailable tool from the scheduled denominator. Keep source integrity, budget compliance and functional correctness as separate fields. Passing a public check does not prove private correctness.

The two repetitions provide within-case variability. Report every run, paired condition-minus-baseline differences in output tokens and time, medians/ranges, and any repeated failure pattern. There are only two distinct scenarios in each family; repetitions and related requirement groups are not independent new task families. Do not make a broad significance claim or misleading confidence interval from this small clustered design.

Secondary operational measures include time to first successful public check, check attempts, failed operations, tool failures/truncation, changed-file scope and required verification. Shorter patches or fewer tests are not automatically higher quality. Evaluation/audit work is separate from solver costs.

Freeze all 24 final candidates before private grading. Retain all ancillary source/note attachments and exact producer identities. The final report must state whether any added mechanism achieved a quality improvement, a visible-output reduction, a time reduction, or only additional process artifacts. Mixed results and negative findings are retained.
