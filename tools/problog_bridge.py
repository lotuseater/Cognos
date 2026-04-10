#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from problog import get_evaluatable
from problog.program import PrologFile


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate a ProbLog model for Cognos.")
    parser.add_argument("--model-file", required=True, help="Path to the ProbLog model file.")
    parser.add_argument("--output-file", required=True, help="Path to the TSV output file.")
    parser.add_argument("--error-file", required=False, help="Optional path to an error log file.")
    args = parser.parse_args()

    model_path = Path(args.model_file)
    output_path = Path(args.output_file)
    error_path = Path(args.error_file) if args.error_file else None

    try:
        result = get_evaluatable().create_from(PrologFile(str(model_path))).evaluate()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as handle:
            for query, probability in result.items():
                handle.write(f"{query}\t{probability:.17g}\n")
        if error_path is not None:
            error_path.parent.mkdir(parents=True, exist_ok=True)
            error_path.write_text("", encoding="utf-8")
        return 0
    except Exception:
        if error_path is not None:
            error_path.parent.mkdir(parents=True, exist_ok=True)
            error_path.write_text(traceback.format_exc(), encoding="utf-8")
        else:
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
