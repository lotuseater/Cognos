LEVEL = {"info": 0, "warning": 1, "critical": 2}
def settings(preferences, recipient):
    values = preferences.get(recipient, {})
    return True, 0, 5
