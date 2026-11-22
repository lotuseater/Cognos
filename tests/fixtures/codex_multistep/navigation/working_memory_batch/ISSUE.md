# Atomic working-memory reconciliation

A session needs to reconcile several working-memory changes as one operation. Calling the existing single-item operations repeatedly can expose partial updates, evict an item before a later removal makes room, and confuse keyed infrastructure entries with ordinary context.

Add an atomic Python batch API and a registered `working_memory_batch` MCP tool. Integrate them with the existing load/set/read behavior so exact key identity, stable IDs, deterministic retention, and the seven ordinary-item capacity agree across the feature. Successful batches must invalidate the existing memory-read cache once, after commit; rejected and rolled-back batches must not invalidate it.

Read **`_benchmark/CONTRACT.md`** for the complete operation, response, preservation, and failure contract. Work from the unchanged pinned source. Production code may be changed and small helpers may be added under `src/mcp/`; locate the existing persistence, façade, and tool-dispatch paths yourself. No desktop application, external model, or C++ build is needed.

Run the four public requirement groups with:

```bash
python _benchmark/public_check.py --project .
```

The public checks illustrate the contract; final assessment covers further documented combinations, compatibility, and rollback cases. Do not modify the controlling issue, contract, or checker.
