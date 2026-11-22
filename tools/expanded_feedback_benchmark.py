#!/usr/bin/env python3
"""Fresh 16-task matched-model coding experiment.

Run the same frozen fixture and protocol separately for each model. The four
policies are initial512, one conditional generic self-review repair512, one
conditional public-diagnostic repair512, and direct1024. Both repair policies
share the same initial answer and use identical public-pass gating. Hidden
checks never enter a prompt or a selection decision. Candidate framing is fixed
to a Python code fence; the runtime must preserve literal backslashes.

Example:
  python tools/expanded_feedback_benchmark.py --validate-fixtures
  python tools/expanded_feedback_benchmark.py --binary /absolute/cognos_coding_benchmark \
      --model /absolute/model.gguf --llama-cli /absolute/seeded-cli \
      --output /absolute/new-model-results

The runtime provides output ceilings, not measured generation-token usage.
All model calls are serial. Coordinate separate model runs at the host level.
"""

from pathlib import Path

import repo_feedback_benchmark as controller


if __name__ == "__main__":
    raise SystemExit(controller.main(
        default_tasks=Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "expanded_feedback_tasks.json",
        expected_task_count=16,
        default_candidate_envelope="code-fence",
        candidate_envelope_choices=("code-fence",),
        protocol_label="fresh expanded 16-task suite; matched-model comparison; protocol frozen before either model's inference",
        entrypoint=Path(__file__),
        description=__doc__,
    ))
