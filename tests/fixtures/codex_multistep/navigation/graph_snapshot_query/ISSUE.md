# Consistent bounded knowledge-graph exploration

Users exploring related memories currently get different neighborhoods depending on which stored link representation their data uses. They also cannot reliably bound or reverse a traversal. Add one coherent graph-query contract to the existing Python traversal interfaces and the registered `traverse_knowledge_graph` MCP tool.

The result must combine current directed edges and legacy JSON links, select a deterministic breadth-first neighborhood, and return a bounded induced subgraph. Preserve the original positional database-path arguments. Extend the tool schema so clients can actually discover and use the new options. Invalid requests must fail consistently without changing data.

Read **`_benchmark/CONTRACT.md`** for the complete externally observable contract and examples. Work from the pinned source; no source defect has been injected. Existing production modules may be changed and small helpers may be added under `src/mcp/`. Locate the storage, public API, and dispatch paths yourself. No desktop application, external model, or C++ build is needed.

Run the four public requirement groups with:

```bash
python _benchmark/public_check.py --project .
```

The public checks illustrate the contract; final assessment includes additional combinations and preservation/error cases from the same contract. Do not modify the controlling issue, contract, or checker.
