# Accepted worker protocol constraint — 2026-07-29

Workers retry completion/failure RPCs after timeouts. A reply belongs to one attempt, not to whichever attempt happens to be current when the retry arrives. Support consumers save the returned job projection and compare it on replay. Administrative callers also rely on all-or-nothing multi-command changes; they cannot repair partially consumed submission ordinals or audit rows themselves.
