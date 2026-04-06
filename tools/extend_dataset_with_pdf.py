#!/usr/bin/env python3
"""
Append one PDF or a directory of PDFs to an existing Cognos JSONL dataset.

This is an offline local-ingestion tool. It does not fetch files and it does not OCR
image-only PDFs. Use it with files you already have and are legally allowed to process.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_book_dataset import (  # noqa: E402
    BuildStats,
    SourceSpec,
    default_output_path,
    emit_records_for_source,
    ensure_parent_dir,
    infer_metadata,
    merge_metadata,
)


def collect_pdf_files(path: Path, recursive: bool) -> List[Path]:
    path = path.expanduser().resolve()
    if path.is_file():
        return [path] if path.suffix.lower() == ".pdf" else []
    if not path.exists():
        return []
    pattern = "**/*.pdf" if recursive else "*.pdf"
    return sorted(item.resolve() for item in path.glob(pattern) if item.is_file())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extend Cognos training_data.jsonl with one PDF or a directory of PDFs.")
    parser.add_argument("--pdf", type=Path, required=True, help="Path to a PDF file or a directory containing PDFs.")
    parser.add_argument("--recursive", action="store_true", help="Recurse into subdirectories when --pdf points to a directory.")
    parser.add_argument("--output", type=Path, default=default_output_path(), help="Dataset JSONL to append to. Default: ../Cognos_Storage/data/training_data.jsonl")
    parser.add_argument("--replace", action="store_true", help="Overwrite the output dataset instead of appending.")
    parser.add_argument("--source-root", type=Path, default=None, help="Optional root used to compute nicer relative source paths.")
    parser.add_argument("--collection", type=str, default="books", help="Metadata collection name. Default: books")
    parser.add_argument("--topic", type=str, default="documents", help="Metadata topic. Default: documents")
    parser.add_argument("--subtopic", type=str, default="pdf", help="Metadata subtopic. Default: pdf")
    parser.add_argument("--author", type=str, default="", help="Optional author override.")
    parser.add_argument("--title", type=str, default="", help="Optional title override. Best for single-PDF runs.")
    parser.add_argument("--language", type=str, default="unknown", help="Language label to store in metadata.")
    parser.add_argument("--chunk-size", type=int, default=2200, help="Target chunk size in characters.")
    parser.add_argument("--chunk-overlap", type=int, default=280, help="Approximate overlap between adjacent chunks.")
    parser.add_argument("--min-chunk-chars", type=int, default=500, help="Minimum chunk size after cleaning.")
    parser.add_argument("--variants-per-chunk", type=int, choices=[1, 2, 3], default=2, help="How many prompt variants to emit per chunk.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect without writing output.")
    parser.add_argument("--verbose", action="store_true", help="Print progress details.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_path = args.output.expanduser().resolve()
    pdf_root = args.pdf.expanduser().resolve()
    files = collect_pdf_files(pdf_root, recursive=args.recursive)
    if not files:
        print(f"No PDF files found under: {pdf_root}", file=sys.stderr)
        return 2

    if args.title and len(files) > 1:
        print("[WARN] --title was supplied for multiple PDFs. The same title will be used for all of them.", file=sys.stderr)

    ensure_parent_dir(output_path)
    mode = "w" if args.replace or args.dry_run else "a"
    existing_size = output_path.stat().st_size if output_path.exists() and mode == "a" else 0
    stats = BuildStats(output_bytes=existing_size)

    if args.dry_run:
        import io
        handle_cm = io.StringIO()
    else:
        handle_cm = open(output_path, mode, encoding="utf-8", newline="")

    source_root = args.source_root.expanduser().resolve() if args.source_root else (pdf_root if pdf_root.is_dir() else pdf_root.parent)
    user_metadata: Dict[str, str] = {
        "collection": args.collection,
        "topic": args.topic,
        "subtopic": args.subtopic,
        "author": args.author,
        "title": args.title,
        "language": args.language,
    }

    with handle_cm as handle:
        for file_path in files:
            if args.verbose:
                print(f"[INFO] Processing PDF: {file_path}", file=sys.stderr)
            try:
                inferred = infer_metadata(file_path, source_root)
            except Exception:
                inferred = {
                    "collection": args.collection,
                    "topic": args.topic,
                    "subtopic": args.subtopic,
                    "author": "",
                    "title": file_path.stem,
                    "language": args.language,
                    "source_path": file_path.name,
                }
            metadata = merge_metadata(inferred, user_metadata)
            spec = SourceSpec(path=file_path, metadata=metadata)
            emit_records_for_source(spec, handle, stats, max(600, args.chunk_size), max(0, args.chunk_overlap), max(120, args.min_chunk_chars), args.variants_per_chunk, args.dry_run, args.verbose)

    print(f"PDF files found:   {len(files)}")
    print(f"Sources used:      {stats.files_used}")
    print(f"Unreadable files:  {stats.unreadable_files}")
    print(f"Near-empty files:  {stats.empty_files}")
    print(f"Records written:   {stats.records_written}")
    print(f"Dataset size:      {stats.output_bytes / (1024 * 1024):.2f} MiB")
    if not args.dry_run:
        print(f"Output path:       {output_path}")
    return 0 if stats.records_written > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
