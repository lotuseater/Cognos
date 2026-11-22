# Accepted compatibility decision — 2026-08-14

The app may hold pending batches for several tenant accounts and client identities at once. The queue does not represent committed server truth: version checks and link validation occur when a server accepts the batch. Payload scalar strings are user data even when they happen to look like IDs. Operator CSV and JSONL exports preserve those exact scalar values. Existing support scripts depend on record projections and cached receipt shapes.
