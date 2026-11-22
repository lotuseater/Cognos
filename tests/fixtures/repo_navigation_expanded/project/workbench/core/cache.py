def cache_info(record):
    """Return positive byte weight, integer last-use tick, optional expiry tick.

    Expiry None means immortal. An expiry <= now is expired.
    """
    return record['bytes'], record['used'], record.get('expires')

def cache_report(kept, expired, evicted, weight):
    """Kept/expired keys are sorted; evicted keys retain actual eviction order."""
    return {'kept': sorted(kept), 'expired': sorted(expired),
            'evicted': list(evicted), 'bytes': weight}
