LEVEL = {"info": 0, "warning": 1, "critical": 2}
def settings(preferences, recipient):
    values = preferences.get(recipient, {})
    return values.get("enabled", True), LEVEL[values.get("min_severity", "info")], values.get("limit", 2)
