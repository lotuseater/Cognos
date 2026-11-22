# Repair tenant-aware TTL/LRU cache behavior

Complete the cache's validation and state-transition behavior using the shared candidate artifacts as optional evidence. The application is an ordinary in-memory cache; experimental candidate selection remains outside its code.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** The JSON API accepts an initially valid capacity (exact integer in [0,1000000], default2) and ops. put,tenant,key,value,ttl,now returns STORED; get,tenant,key,now returns {hit:true,value:...} or {hit:false}. A value expires when now>=insert_time+ttl, including equality.

**R2.** Tenant identity is stripped and lowercased; key is an exact nonempty string and is not stripped/case-folded. Cache identity is the pair, so different tenants never share values.

**R3.** Evict the least recently used entry when capacity is exceeded. Successful gets and puts make their entry most recently used; misses do not. keys,now returns [tenant,key] pairs in LRU-to-MRU order.

**R4.** Overwriting an existing identity replaces value/expiry and moves it to MRU without consuming an extra slot. The new TTL starts at that put's now.

**R5.** TTL zero removes an existing identity and stores nothing, while returning STORED. It cannot occupy capacity or survive into a later lookup.

**R6.** Null JSON values are valid cached values and must be distinguishable from a miss.

**R7.** resize,capacity,now purges expired entries, changes capacity, evicts oldest entries until within the limit, and returns RESIZED. delete,tenant,key returns DELETED or MISSING and does not affect other entries.

**R8.** Capacity, TTL and times must have exact integer type in [0,1000000]; booleans, floats, strings and negatives are invalid. Tenant must be a nonempty-after-strip string and key a nonempty string. Invalid operations return INVALID before purging/mutating state. Unknown/malformed operations also return INVALID.

**R9.** Before every valid time-bearing operation, purge all expired entries; expired entries must not force eviction of still-live entries. Supplied time values in a scenario are nondecreasing; no real clock is used.

**R10.** Capacity zero is valid: puts are acknowledged but retain nothing, gets miss and keys is empty. Later resizing upward permits storage again.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.
