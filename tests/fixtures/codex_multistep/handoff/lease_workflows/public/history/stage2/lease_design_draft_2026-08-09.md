# Lease design draft — 2026-08-09, superseded

An early migration draft guessed a deadline for every existing running attempt as claim time plus 30. It also proposed scheduling all expired retries from the reconciliation command's current time. Neither rule had been accepted, and the draft had no capture showing when an older worker expected to finish.

The attached schema-1 export is an actual existing-engine snapshot: its running attempt was claimed at time 0, while an unrelated observation advanced the logical clock to 100. It has no lease deadline. WQ-166 gives the approved migration and retry-anchor rules. Keep this draft only as historical evidence of why an attractive shortcut was rejected; it is not a handoff note.
