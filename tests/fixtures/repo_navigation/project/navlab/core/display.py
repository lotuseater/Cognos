def render_event_label(name, score):
    """Human-facing score display, not a public machine result."""
    return f"{name}: {score} points"

def format_retry_delay(ticks):
    return f"{ticks / 10:.1f} seconds"

def describe_manifest_revision(major, minor):
    return f"revision {major}.{minor}"

def notification_badge(count):
    return "99+" if count > 99 else str(count)

def window_description(left, right):
    return f"window from {left} to {right} inclusive"

def measurement_units(sensor):
    return "count" if sensor.startswith("n_") else "unknown"

def diagnostic_summary(errors, warnings):
    return f"{errors} errors and {warnings} warnings"

def move_description(source, destination):
    return source + " -> " + destination
