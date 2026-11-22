def upload_info(record):
    """Return filename and nonnegative integer byte size; records are valid."""
    return record['filename'], record['size']

def upload_item(record):
    name, size = upload_info(record)
    return (name, size)

def upload_report(batches, rejected):
    """Batches contain public file tuples plus bytes; rejected files preserve order."""
    return {'batches': [{'files': [upload_item(item) for item in batch],
                         'bytes': sum(upload_info(item)[1] for item in batch)} for batch in batches],
            'rejected': [upload_item(item) for item in rejected]}
