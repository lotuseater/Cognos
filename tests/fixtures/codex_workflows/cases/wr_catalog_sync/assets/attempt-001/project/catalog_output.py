def render(state, counts):
    return {"items": [dict(sku=sku, **state[sku]) for sku in sorted(state)],
            "changes": dict(counts)}
