def render(state, counts):
    return {"items": [dict(sku=sku, **state[sku]) for sku in state],
            "changes": dict(counts)}
