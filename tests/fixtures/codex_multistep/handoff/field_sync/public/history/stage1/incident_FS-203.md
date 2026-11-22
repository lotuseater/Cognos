# FS-203 support capture — 2026-09-09

The JSONL file beside this note is an unedited local request/response replay of the shipped starter implementation. Odd-numbered request/response pairs share an index; the last line is the state exported after all four requests. The operator switched between north and south on the same tablet and then retried an optimistic edit with a stale version.

Observations recorded at capture time: a field disappeared after a patch; the south request was refused even though south had no records; after a final request returned an error, export contained an unexpected second north record. The exact state and errors in the raw capture are stronger evidence than the earlier triage hypothesis. No conclusion about the intended contract can be inferred solely from the buggy responses; use FS-218.
