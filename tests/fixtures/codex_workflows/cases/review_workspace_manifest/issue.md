# Build a deterministic bounded workspace manifest

Repair manifest normalization and selection across the domain and service modules. Inputs are simulated file metadata; the program must not read those paths from disk.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** Input has files (records with path,size,optional kind), optional suffixes (default [.py,.json]) and max_bytes (default100). Normalize file paths by replacing backslashes with slashes and removing empty/dot components. Output files contains canonical names, with bytes equal to their total size.

**R2.** Only paths ending with one of the supplied suffix strings are candidates; matching is case-sensitive. Unsupported suffixes are silently skipped, not rejected.

**R3.** Choose candidates in lexical canonical-path order under the aggregate max_bytes budget, including equality. A candidate that does not fit is listed in omitted; continue trying later candidates. Output files and omitted retain that sorted traversal order. Budget is a nonnegative integer.

**R4.** Reject absolute paths, any colon, any .. component (even if lexical normalization would stay inside root), empty/non-string paths, and paths becoming empty. Rejected entries are [original_input_index,path] with literal reason path.

**R5.** Canonical duplicates with equal sizes count once and use their first record; their bytes must not be charged twice.

**R6.** A later canonical duplicate with a different size adds [index,conflict] to rejected and does not overwrite the first size.

**R7.** Size must have exact integer type and be nonnegative; booleans, floats and missing size are rejected as size. Non-dictionary input records are rejected as record. Rejection order follows input order.

**R8.** kind defaults to file. dir records are silently skipped before path/size validation. symlink records are rejected as symlink, and any other kind as kind.

**R9.** Selection is independent of input order for distinct valid file paths, because sorting precedes aggregate budgeting. Preserve case distinctions between names.

**R10.** Zero-byte files are valid, can fit a zero budget and still appear in files. Oversized earlier candidates must not prevent later zero-byte/small candidates from being selected.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.

The initial candidate will be written by a fresh Codex author after freeze; no solved draft is provided here. Both review branches begin from the same authored bytes.
