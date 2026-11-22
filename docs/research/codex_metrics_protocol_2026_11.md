# Instrumented Codex repetition and broader-study metrics

The user requested token, timing and quality measurements, and explicitly asked
to repeat prior Codex/7B experiments when those data were missing. This protocol
adds an instrumented repeat of all24 Wizard task/condition outcomes. The original
results remain intact. Fresh solvers receive the same pinned source, requirements,
public checks, condition rotations and tools. The controller knows the previous
assessment but solvers do not receive previous solutions or private results.

## What can be measured

| Metric | Measurement and scope |
|---|---|
| Complete task and requirement coverage | Frozen private/public executable checks; all scheduled attempts retained |
| Previously passing groups retained | Explicit original-source comparison, separate from semantic new/regression labels |
| Task wall time | Recorder start to frozen submission, including model/tool waits during the task |
| Tool time | Per recorded command/query elapsed time; external query timestamps retained |
| Time to public pass | First recorded passing public-check timestamp when determinable |
| Tool operations/checks/failures | Append-only recorder journal, with failed/rejected operations retained |
| Tool-result context volume | Exact returned text, counted once with pinned `o200k_base`; not repeated model-context processing |
| Observable request text | Serialized task-tool commands/query arguments, counted with the same encoding; received remote output excluded |
| Patch size | Changed files, additions/deletions, final diff text and new-helper text tokens; descriptive, not a quality score |
| Exact Codex model usage | Unavailable from the functioning agent interface; input/output/reasoning/cache usage fields remain null |
| Qwen actual usage | Separate instrumented runtime records actual processed prompt and generated-token counters, including reported control/terminal tokens |

The installed Codex CLI was tested with JSON events and read-only task execution.
Initialization failed with a read-only-filesystem error, including after using
the documented writable log/SQLite state locations. No authentication bypass,
permission weakening or substitute billing count was used. The working Codex
agent interface does not expose provider usage. Repetition cannot make that
unavailable field measurable; the recorded text-volume metrics have a narrower,
explicitly labelled scope.

The text encoding is `tiktoken0.12.0/o200k_base`, mergeable-rank SHA-256
`6b1b104fbdf5ea90370ff838e90173c0c01774c47a5ef98c470fb7375d65f386`.
It is not asserted to be the inherited Codex model's exact tokenizer. Internal
reasoning, system/tool definitions, wrapper framing, cached input and repeated
conversation processing are not included. Do not label these proxies as total
tokens spent or use them to calculate a dollar bill.

## Recorder and repeat controls

Every substantive coding operation goes through `tools/codex_observed_tool.py`.
It preserves request text, raw stdout/stderr, exact text returned to the solver,
UTC/monotonic timestamps, exit status, truncation flags and a hash-chained journal.
Actual Graphify calls are recorded with their unchanged request/response and
measured external elapsed time; actual Serena is executed through the recorder.
Temporary state and controlling inputs are separate from submitted source.

The instrumented budget is twenty recorded substantive operations, six minutes
from task start, and at most three controlling public-check calls. Each recorded
invocation is the unit; batching recorder calls does not merge their count.
This centralized count is separate from the original self-reported logical-action
count, so the two columns should not be treated as exactly the same unit.
Task start/finish records are administrative. Common instruction/config loading
and initial tool discovery are disclosed setup outside this task counter.

Each returned tool text has a24,000-character display ceiling, with truncation
marked and complete raw output retained for another measured read. The original
study did not centrally impose this cap; this is an instrumentation-controlled
repeat, not a claim of identical full prompts or model computation.

The recorder was preflighted without model inference: exact Unicode stdout
fidelity, marked truncation, failed-command retention, budget rejection, final
source hashes and journal chaining passed. All source and recorder inputs are
frozen before repeated solvers start. A host/user suspension is recorded as an
interruption. Do not silently subtract guessed pause time from a speed comparison.

## Quality reporting

Do not collapse quality and cost into one arbitrary weighted score. Report:

1. Complete-task success and each explicit requirement group.
2. Preservation of previously passing behavior and any new regressions.
3. Submitted source scope, API compatibility and changed-file/line counts.
4. Verification evidence: public checks, additional diagnostics, failed attempts
   and binding of final checks to the exact submitted source.
5. Independent patch-review findings, with concrete examples and severity.
   Code length, AST size or stylistic preference alone is not correctness.
6. Relevant workload timing or memory only when an explicit reproducible workload
   exists; functional-check elapsed time is not application throughput.

Where a reviewer uses ordinal assessments, apply anchored categories and retain
findings separately: no issue found, minor maintainability issue, substantive
maintainability/API risk, or a demonstrated behavioral defect. Mask condition
names when practical and disclose any reviewer exposure. These are judgments,
not calibrated probabilities or independent test cases.

For each method report total cost over the scheduled denominator and per complete
task when nonzero. Show median/range across tasks as descriptive statistics;
task heterogeneity and shared-host load limit latency conclusions. A method with
identical correctness but lower measured effort can be useful, but a cheaper
failed patch is not treated as an improvement. The broader24-scenario study uses
the same metric vocabulary and keeps mechanism-specific outcomes separate.
