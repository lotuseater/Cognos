# Graph exploration contract

## Calls and defaults

Both existing Python traversal APIs, including their delegated graph implementations, must obey this contract. The database façade calls remain compatible with their original positional argument order:

```python
db.traverse_knowledge_graph(start_id, depth=2, db_path=None,
                            *, min_weight=0.0, direction="outgoing", max_nodes=50)
db.traverse_graph(start_id, depth=2, min_weight=0.0, db_path=None,
                  *, direction="outgoing", max_nodes=50)
```

The registered MCP tool remains named `traverse_knowledge_graph`. It accepts `start_id`, `depth`, `min_weight`, `direction`, and `max_nodes` with the same defaults and meanings. It must expose them in its input schema: identifiers/depth/budget are integers, the weight is a number, and direction advertises `outgoing`, `incoming`, and `both`. `start_id` is required. Do not coerce strings, booleans, or fractional numbers into integer parameters.

`start_id` and `max_nodes` must be positive Python integers, excluding booleans. `depth` must be a nonnegative Python integer, excluding booleans. `min_weight` must be a finite nonnegative number, excluding booleans. `direction` must be one of the three strings above. Invalid Python calls raise `ValueError`; the registered tool instead returns `{"status":"error","error": <nonempty message>}`. All rejected calls leave stored data unchanged.

## One logical edge set

For this feature, both traversal APIs query the union of the current directed edge table and the memories' legacy `related_ids` JSON. A legacy entry contributes an edge from the owning memory to its `id`, with the given `relationship` and weight `1.0`. Direction is preserved even when traversal follows an edge backward.

An edge's identity is `(source ID, target ID, relationship)`. Repeated legacy entries collapse, different relationship strings remain separate, and a current edge replaces the weight of a legacy edge with the same identity. Apply weight filtering **after** this precedence decision, retaining weights greater than or equal to `min_weight`. Thus a current weight of `0.25` suppresses its overlapping legacy weight `1.0` when the threshold is `0.5`.

Ignore edges whose source or target memory no longer exists. Ignore malformed legacy JSON, a top-level value other than a list, and malformed individual entries. A valid legacy entry is an object with a positive integer `id` (excluding booleans) and a nonempty string `relationship`. Other entries in the same list remain usable. Extra object keys are harmless. Existing valid self-links remain representable. Current edge rows used for assessment otherwise contain ordinary valid relationship strings and finite nonnegative weights.

## Neighborhood selection

Starting from an existing root, compute each reachable memory's shortest hop distance in the filtered logical edge set. `outgoing` follows source to target; `incoming` follows target to source; `both` allows either. Cycles and parallel relationships must not duplicate nodes or increase a node's shortest distance. Include only distances up to and including `depth`.

Sort the complete reachable neighborhood by `(shortest distance, numeric memory ID)` and then retain its first `max_nodes` memories. This ordering applies across an entire distance level, not separately under each parent. The root is at distance zero and counts against the budget. `truncated` is true exactly when the budget omitted a memory otherwise reachable within the requested depth. Nodes beyond that depth or in unrelated components do not set it.

Return every qualifying logical edge whose **two endpoints are retained**, including edges between boundary nodes, back edges, and self-links. This is an induced subgraph; do not return an edge to an omitted node. Edge orientation is its stored orientation, regardless of traversal direction. Sort edges by `(source ID, target ID, relationship)`.

## Result and preservation

The Python result has these keys:

```json
{
  "nodes": [
    {"id": 1, "title": "Root", "type": "semantic", "category": "example",
     "confidence": 0.8, "project": "demo", "depth": 0}
  ],
  "edges": [
    {"from": 1, "to": 1, "relationship": "reflects", "weight": 1.0}
  ],
  "truncated": false
}
```

Node metadata comes from the stored memory, including null category/project values. `type` corresponds to its memory type and `depth` is its computed shortest hop distance. For a missing root, return empty nodes and edges with `truncated: false`, even if orphan edges refer to that ID. At depth zero, only the root and any qualifying self-links remain. The tool adds `"status":"ok"` to the same result.

Queries are read-only: they do not update access counts, activation timestamps, edge weights, legacy JSON, working memory, or caches. They do not mutate the caller's request object. Explicit `db_path` selection must route every read to that database. Existing edge creation/update and neighbor-list operations retain their behavior.

## Examples

If edges are `1→3`, `1→2`, `2→9`, and `3→4`, depth two yields node order `[1,2,3,4,9]`. A budget of four returns `[1,2,3,4]`, marks truncation, and omits the `2→9` edge. A depth-one query with budget three returns `[1,2,3]` without truncation.

If stored edges are `2→1` and `3→2`, an incoming query rooted at `1` returns nodes `[1,2,3]` at distances `[0,1,2]`; its edges still read `2→1` and `3→2`.

The public checker has four requirement groups: mixed storage and API/tool parity; incoming orientation; depth/budget interaction; and structured rejection. The remaining frozen groups exercise the rules above with overlap, malformed legacy data, cycles, ties, boundary edges, read-only behavior, compatibility, and explicit database routing.
