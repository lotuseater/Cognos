def job_info(job):
    """Return (identifier, prerequisite set, positive slot cost, integer priority).

    Source records use id/needs/cost/rank. Jobs have unique identifiers.
    """
    return job['id'], set(job['needs']), job['cost'], job['rank']

def ready_row(job):
    """A reservation row contains a job identifier and its slot count."""
    return {'job': job['id'], 'slots': job['cost']}
