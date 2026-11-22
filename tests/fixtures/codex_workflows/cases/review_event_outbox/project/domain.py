def valid_post(event_id, account, amount):
    return bool(event_id) and bool(account) and isinstance(amount,(int,float))
