"""Portable CSV exports for operators who do not consume the journal API.

Every cell that can contain a user value is JSON encoded. This avoids
silently converting a string such as ``001`` into a number or confusing
the literal string ``null`` with a missing field. The reader validates an
entire document before returning any rows to its caller.
"""
import csv
import io
import json

from .codec import clone, fields, integer, references, server_id
from .errors import SyncError, require


COLUMNS = ("id", "version", "deleted", "fields", "links")


def validate_record(record):
    require(isinstance(record, dict) and set(record) == set(COLUMNS),
            "EXPORT", "export row has an unexpected shape")
    require(server_id(record["id"]), "EXPORT", "export row needs a server id")
    integer(record["version"], "version", 1)
    require(type(record["deleted"]) is bool, "EXPORT", "deleted must be a boolean")
    fields(record["fields"])
    references(record["links"])
    require(all(server_id(link) for link in record["links"]), "EXPORT", "unresolved export link")
    return clone(record)


def encode_cell(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def decode_cell(value):
    try:
        return json.loads(value)
    except (TypeError, ValueError) as exc:
        raise SyncError("EXPORT", "export cell is not JSON") from exc


def to_csv(records):
    rows = [validate_record(record) for record in records]
    ids = [record["id"] for record in rows]
    require(len(ids) == len(set(ids)), "EXPORT", "duplicate exported identity")
    destination = io.StringIO(newline="")
    writer = csv.DictWriter(destination, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for record in rows:
        writer.writerow({column: encode_cell(record[column]) for column in COLUMNS})
    return destination.getvalue()


def from_csv(document):
    require(isinstance(document, str), "EXPORT", "CSV document must be text")
    reader = csv.DictReader(io.StringIO(document, newline=""))
    require(tuple(reader.fieldnames or ()) == COLUMNS, "EXPORT", "unexpected CSV columns")
    records = []
    seen = set()
    for row in reader:
        require(set(row) == set(COLUMNS) and all(value is not None for value in row.values()),
                "EXPORT", "malformed CSV row")
        record = validate_record({column: decode_cell(row[column]) for column in COLUMNS})
        require(record["id"] not in seen, "EXPORT", "duplicate exported identity")
        seen.add(record["id"])
        records.append(record)
    return records


def to_json_lines(records):
    rows = [validate_record(record) for record in records]
    seen = set()
    for row in rows:
        require(row["id"] not in seen, "EXPORT", "duplicate exported identity")
        seen.add(row["id"])
    return "".join(encode_cell(row) + "\n" for row in rows)


def from_json_lines(document):
    require(isinstance(document, str), "EXPORT", "JSONL document must be text")
    rows = []
    seen = set()
    for number, line in enumerate(document.splitlines(), 1):
        if not line.strip():
            continue
        row = validate_record(decode_cell(line))
        require(row["id"] not in seen, "EXPORT", "duplicate exported identity",
                {"line": number})
        seen.add(row["id"])
        rows.append(row)
    return rows
