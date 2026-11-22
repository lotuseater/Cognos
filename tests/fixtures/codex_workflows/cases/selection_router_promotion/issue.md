# Repair route matching and method dispatch from competing partial candidates

Fix path compilation and request dispatch together. Candidate branches and their executed public receipts are workflow evidence, not complete solutions or hidden correctness labels.

This is newly authored, repository-style benchmark code inspired by reviewed engineering ideas. It is not an upstream bug report or an execution of the source application.

## Contract

**R1.** Input contains route dictionaries(method,path,handler) and request dictionaries(method,path). Support literal path segments and named single-segment parameters {name}. Successful responses are {status:200,handler,params}; unmatched paths return {status:404}. Return {error:null,responses:[...]} normally.

**R2.** Among routes matching both path and method, prefer more literal segments, then fewer wildcard segments, then fewer parameter segments. Exact ties use registration order. Parameter names bind exactly one nonempty segment.

**R3.** Methods compare case-insensitively. HEAD uses an explicit matching HEAD route when present; otherwise falls back to matching GET routes. Its successful response shape is unchanged.

**R4.** Routes match full segment sequences, never mere string/segment prefixes. A route /a does not match /a/b or /ab.

**R5.** For request matching only, discard the query suffix starting at ?. Ignore repeated and trailing slashes on patterns and requests; / is the empty segment sequence.

**R6.** Final named wildcard *name matches zero or more remaining segments joined by /. It may occur only at the end. A parameter route outranks an otherwise-equivalent wildcard route.

**R7.** If a path matches routes but no eligible method, return status405 and a sorted unique allow list. GET implies HEAD in that list. Path matches for other methods must not suppress an eligible less-specific route.

**R8.** Route method must be a nonempty string and handler a string. Parameter/wildcard names follow [A-Za-z_][A-Za-z0-9_]* and cannot repeat in one route; malformed brace/star syntax is invalid. Any invalid route makes the entire input {error:invalid_routes,responses:[]} before requests are handled.

**R9.** Rank only within the eligible method set. A literal GET route and parameter POST route can both match one request path; POST must select its eligible parameter route rather than return405.

**R10.** Request method must be a nonempty string and path an absolute slash-starting string without dot or dot-dot segments. Invalid requests return status400 and later requests continue. Invalid pattern paths likewise invalidate routes. Percent decoding is outside scope.

## Editing and verification

Preserve the CLI interface and JSON/line output shapes. You may edit the supplied production files and add local production helpers; do not modify controlling checks or workflow assets. The project uses only the Python standard library. No network, package installation, live service or model is needed. Run the provided public checker with python public_check.py --project project (or the controller-supplied equivalent paths). Three public requirement groups and seven private groups use this same contract. The private groups are unavailable during the trial. Workflow assets, when present, are shared evidence; their execution receipts describe only the exact bytes/checks recorded, not overall correctness.
