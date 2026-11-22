# Scheduler triage — 2026-07-18, unverified

Before a local replay existed, the support team attributed the apparent reversed priority to an audit viewer sorting job IDs. The same draft treated a terminal dependency as sufficient to let children run, reasoning that cleanup needed to proceed after failures. It did not distinguish data jobs from cleanup jobs and did not examine the saved token receipt.

Status: superseded by the raw WQ-131 and WQ-137 captures and issue WQ-144. Do not implement this proposal. The raw captures are actual requests/results from the starter code, including its defects; only the approved issue defines desired behavior.
