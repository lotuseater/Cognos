def normalize(record):
    if not isinstance(record,dict):return None,"record"
    if record.get("kind")=="dir":return None,None
    return (record.get("path",""),record.get("size",0)),None
