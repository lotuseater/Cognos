# Real-source Codex agent task fixture

This fixture compares solver behavior on six new requirements in existing WizardErasmus Python hooks/utilities. It does not inject or revert defects. The source is pinned to repository commit **4f2b4faeaa085115d14df3af8c99ef6cd44ad957**, matching the Graphify index before solver launch.

## Separation and preparation

- Source snapshot: a partial checkout of 40 exact files, 1,047,290 bytes. Every file is checked against its pinned Git blob ID, byte length and SHA-256 in source_manifest.json.
- Solver inputs: one public issue (TASK.md and its _benchmark copy), one standalone two-group public checker, source identity and the same 40 starting source files.
- Author-only material: private/ contains ten additional assessment groups per task, reference patches, their builder and validation receipts. It must never be copied into a solver workspace or read by a solver.
- No WizardErasmus LICENSE/COPYING/NOTICE filename was found in the pinned recursive tree. Repository access is authorized; an open-source license is not inferred. Full source is retained in scratch rather than vendored into Cognos.
- Upstream AGENTS.md, CLAUDE.md and navigation docs are preserved. Upstream conftest.py assumes Windows; portable standalone checks intentionally do not load it or modify it.

After freeze, create all four conditions and six task copies:

    python tests/fixtures/codex_agent_tasks/prepare_trials.py \
      --output-root /workspace/scratch/38482ff9089b/cognos-codex-agent-trials

An optional --source selects another byte-identical snapshot. The command refuses to replace an existing trial, verifies source identities and exact public-only file membership, initializes a local Git snapshot, and writes preparation_receipt.json. It never copies private tests, references or grader code. Individual --condition and --task selections are supported.

Within a trial directory, the solver runs:

    python _benchmark/public_check.py --project .

After all submitted patches have been frozen, the controller runs:

    python tools/codex_agent_grader.py \
      --project /absolute/path/to/trial --task TASK_ID --result /absolute/path/to/result.json

Primary grading is whole-task success over all twelve method-level groups: two public plus ten hidden. Subtest failures stay within their parent method's group. Assertion counts are not separate trials. The grader imports the actual source modules, including the real MCP server and fetched import closure; it does not extract a synthetic parser via AST. No live MCP server, external model, production database, Windows desktop or C++ build is required.

## Reproducing the source

materialize_source.py can verify/copy the listed files from an authorized local checkout:

    python tests/fixtures/codex_agent_tasks/materialize_source.py \
      --from-checkout /path/to/authorized/WizardErasmus \
      --destination /path/to/new/snapshot

For a public repository only, --public-https fetches each pinned raw URL and performs the same checks. It stops on an access error rather than trying authentication or bypasses. With connected GitHub access, fetch every manifest path using repository_full_name=lotuseater/WizardErasmus, ref=4f2b4faeaa085115d14df3af8c99ef6cd44ad957 and the file path; preserve exact UTF-8 bytes and verify the manifest. No current-branch lookup is needed.

All four conditions may fetch remaining source from that pinned revision. The snapshot is deliberately partial, so Graphify can expose relationships outside the local closure. This is disclosed rather than treated as an identical-index guarantee. After edits, source in the working copy is authoritative: the original Graphify index is stale for changed files.

## Controller-owned protocol

The protocol is docs/research/codex_agent_protocol_2026_11.md in the Cognos repository.

Condition names used by preparation are baseline, graphify, serena and contracts. Each task permits twenty substantive tool operations, six minutes of active time and at most three public-check runs. Fresh solver contexts, condition rotations, actual Graphify/Serena calls, operation receipts and final patch isolation are enforced and recorded by the controller. The contract/receipt condition adds an explicit compact requirements ledger and final hash-bound public-check receipt; ordinary agents already have test access.

The shared filesystem is an instruction-enforced isolation boundary rather than an adversarial security sandbox. Solver worklogs and allowed-file/source-integrity checks must be audited. No broad Codex, plugin or local-Qwen performance conclusion follows from six hand-authored tasks.
