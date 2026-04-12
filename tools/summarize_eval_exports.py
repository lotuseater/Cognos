#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple


RECORD_HEADER = re.compile(r"^(\d+)\. \[(.+?)\] (PASS|FAIL)(?: (abstained)| \[(abstained)\])?$")


@dataclass
class EvalRecord:
    index: int
    category: str
    status: str
    abstained: bool
    question: str
    answer: str
    expected: str


@dataclass
class EvalExport:
    mode: str
    total: int
    records: List[EvalRecord]


def parse_export(path: Path) -> EvalExport:
    lines = path.read_text(encoding="utf-8").splitlines()
    mode = ""
    total = 0
    records: List[EvalRecord] = []
    current: Dict[str, object] | None = None

    def finalize_current() -> None:
        nonlocal current
        if not current:
            return
        records.append(
            EvalRecord(
                index=int(current["index"]),
                category=str(current["category"]),
                status=str(current["status"]),
                abstained=bool(current["abstained"]),
                question=str(current.get("question", "")).strip(),
                answer=str(current.get("answer", "")).strip(),
                expected=str(current.get("expected", "")).strip(),
            )
        )
        current = None

    answer_lines: List[str] = []
    for line in lines:
        if line.startswith("mode: "):
            mode = line.split(": ", 1)[1].strip()
            continue
        if line.startswith("total: "):
            total = int(line.split(": ", 1)[1].strip())
            continue
        match = RECORD_HEADER.match(line)
        if match:
            finalize_current()
            index, category, status, abstained_plain, abstained_bracketed = match.groups()
            current = {
                "index": int(index),
                "category": category,
                "status": status,
                "abstained": (abstained_plain == "abstained") or (abstained_bracketed == "abstained"),
            }
            answer_lines = []
            continue
        if current is None:
            continue
        if line.startswith("Q: "):
            current["question"] = line[3:]
            continue
        if line.startswith("A: "):
            answer_lines = [line[3:]]
            current["answer"] = ""
            continue
        if line.startswith("Expected: "):
            current["answer"] = "\n".join(answer_lines).strip()
            current["expected"] = line[len("Expected: ") :]
            continue
        if answer_lines is not None:
            answer_lines.append(line)

    finalize_current()
    return EvalExport(mode=mode, total=total, records=records)


def category_stats(export: EvalExport) -> Dict[str, Dict[str, int]]:
    stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "pass": 0, "fail": 0, "abstained": 0})
    for record in export.records:
        stats[record.category]["total"] += 1
        stats[record.category][record.status.lower()] += 1
        if record.abstained:
            stats[record.category]["abstained"] += 1
    return dict(sorted(stats.items()))


def overall_stats(export: EvalExport) -> Dict[str, int]:
    return {
        "total": len(export.records),
        "pass": sum(1 for record in export.records if record.status == "PASS"),
        "fail": sum(1 for record in export.records if record.status == "FAIL"),
        "abstained": sum(1 for record in export.records if record.abstained),
    }


def align_by_index(exports: Iterable[Tuple[str, EvalExport]]) -> List[Dict[str, object]]:
    exports = list(exports)
    if not exports:
        return []
    first_records = exports[0][1].records
    aligned: List[Dict[str, object]] = []
    for idx, base_record in enumerate(first_records):
        row: Dict[str, object] = {
            "index": base_record.index,
            "category": base_record.category,
            "question": base_record.question,
            "expected": base_record.expected,
        }
        for label, export in exports:
            record = export.records[idx]
            row[label] = record
        aligned.append(row)
    return aligned


def trim_answer(text: str, limit: int = 180) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def build_report(exports: List[Tuple[str, EvalExport]]) -> str:
    aligned = align_by_index(exports)
    labels = [label for label, _ in exports]
    summaries = {label: overall_stats(export) for label, export in exports}
    category_summaries = {label: category_stats(export) for label, export in exports}

    lines: List[str] = []
    lines.append("# LLM vs Non-LLM Evaluation Report")
    lines.append("")
    lines.append("## Overview")
    lines.append("")
    lines.append("- Modes compared: " + ", ".join(f"`{label}`" for label in labels))
    lines.append(f"- Eval cases: `{summaries[labels[0]]['total']}`")
    lines.append("- Generated from `eval-export` artifacts.")
    lines.append("")
    lines.append("## Overall Results")
    lines.append("")
    lines.append("| Mode | Pass | Fail | Abstained |")
    lines.append("| --- | ---: | ---: | ---: |")
    for label in labels:
        summary = summaries[label]
        lines.append(f"| `{label}` | {summary['pass']} | {summary['fail']} | {summary['abstained']} |")
    lines.append("")
    lines.append("## Category Breakdown")
    lines.append("")
    lines.append("| Category | " + " | ".join(f"{label} pass" for label in labels) + " |")
    lines.append("| --- | " + " | ".join("---:" for _ in labels) + " |")
    all_categories = sorted({record["category"] for record in aligned})
    for category in all_categories:
        parts = [category]
        for label in labels:
            stats = category_summaries[label][category]
            parts.append(f"{stats['pass']}/{stats['total']}")
        lines.append("| " + " | ".join(parts) + " |")
    lines.append("")

    lines.append("## Notable Differences")
    lines.append("")
    native_better = [
        row for row in aligned
        if row[labels[0]].status == "PASS" and any(row[label].status == "FAIL" for label in labels[1:])
    ]
    local_better = [
        row for row in aligned
        if row[labels[1]].status == "PASS" and row[labels[0]].status == "FAIL"
    ] if len(labels) > 1 else []
    hybrid_rescues = [
        row for row in aligned
        if len(labels) > 2
        and row[labels[2]].status == "PASS"
        and any(row[label].status == "FAIL" for label in labels[:2])
    ]
    all_fail = [
        row for row in aligned
        if all(row[label].status == "FAIL" for label in labels)
    ]

    def add_examples(title: str, rows: List[Dict[str, object]], preferred_label: str | None = None) -> None:
        lines.append(f"### {title}")
        lines.append("")
        if not rows:
            lines.append("- None in this run.")
            lines.append("")
            return
        for row in rows[:6]:
            lines.append(f"- `{row['question']}`")
            if preferred_label:
                record: EvalRecord = row[preferred_label]  # type: ignore[index]
                lines.append(f"  {preferred_label}: {trim_answer(record.answer)}")
            else:
                answers = []
                for label in labels:
                    record: EvalRecord = row[label]  # type: ignore[index]
                    answers.append(f"{label}={record.status}")
                lines.append("  " + ", ".join(answers))
        lines.append("")

    add_examples("Where native memory wins", native_better, labels[0])
    if len(labels) > 1:
        add_examples("Where the local model wins", local_better, labels[1])
    if len(labels) > 2:
        add_examples("Where hybrid rescues a miss", hybrid_rescues, labels[2])
    add_examples("Where all modes still fail", all_fail)

    lines.append("## Observations")
    lines.append("")
    lines.append("- Native memory is strongest when the answer is already present in curated graph memory or seeded reliable knowledge.")
    lines.append("- The local model is strongest on broader explanatory language and grounded book questions when retrieval surfaces the right context.")
    lines.append("- Hybrid behavior is most valuable when graph memory, corpus retrieval, and local-model synthesis each contribute different pieces of evidence.")
    lines.append("- Persistent misses usually point to routing, retrieval selection, or missing explicit self-knowledge rather than raw language fluency alone.")
    lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize Cognos eval-export artifacts into markdown.")
    parser.add_argument("--native", type=Path, required=True, help="Path to the native-only eval export")
    parser.add_argument("--local", type=Path, required=True, help="Path to the local-model-only eval export")
    parser.add_argument("--hybrid", type=Path, required=True, help="Path to the hybrid eval export")
    parser.add_argument("--output", type=Path, required=True, help="Where to write the markdown report")
    args = parser.parse_args()

    exports = [
        ("native-only", parse_export(args.native)),
        ("local-model-only", parse_export(args.local)),
        ("hybrid", parse_export(args.hybrid)),
    ]
    report = build_report(exports)
    args.output.write_text(report + "\n", encoding="utf-8")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
