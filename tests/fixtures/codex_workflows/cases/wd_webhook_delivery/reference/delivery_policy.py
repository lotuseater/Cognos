def classify(code):
    if 200 <= code < 300:
        return "delivered"
    if code == 429 or 500 <= code < 600:
        return "retry"
    return "failed"
