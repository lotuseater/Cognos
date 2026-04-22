#!/usr/bin/env python3
"""
Build an instruction-tuning dataset for Cognos's local model workflows.

This tool consumes the grounded corpus store and optional mission traces, then emits
chat-format JSONL records suitable for MLX LoRA/QLoRA fine-tuning.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


SYSTEM_PROMPT = (
    "You are Cognos, a local-first neuro-symbolic assistant. "
    "Stay grounded in the supplied evidence, mention provenance, and do not overstate confidence."
)


@dataclass(frozen=True)
class CorpusDocument:
    source_id: str
    title: str
    author: str
    topic: str
    language: str


@dataclass(frozen=True)
class CorpusChunk:
    source_id: str
    chunk_index: int
    content: str


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def default_storage_root() -> Path:
    return (repo_root() / ".." / "Cognos_Storage").resolve()


def default_corpus_db() -> Path:
    return default_storage_root() / "data" / "corpus.sqlite"


def default_audit_report() -> Path:
    return default_storage_root() / "data" / "corpus_truth_report.json"


def default_command_catalog() -> Path:
    return repo_root() / "docs" / "command_catalog.jsonl"


def default_output() -> Path:
    return default_storage_root() / "data" / "training_data_sft.jsonl"


def default_split_dir() -> Path:
    return default_storage_root() / "data" / "sft_dataset"


def default_mission_traces() -> Path:
    return default_storage_root() / "data" / "mission_traces.jsonl"


def clean_excerpt(text: str, max_chars: int) -> str:
    compact = " ".join(text.split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3].rstrip() + "..."


def strip_source_banner(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return ""

    lines = normalized.split("\n")
    if lines and lines[0].strip().startswith("[Source:"):
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines = lines[1:]

    body = "\n".join(lines).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body


def remove_light_boilerplate(text: str) -> str:
    if not text:
        return ""
    filtered: List[str] = []
    for line in text.splitlines():
        compact = " ".join(line.split())
        lowered = compact.lower()
        if not compact:
            filtered.append("")
            continue
        if lowered.startswith("www.") or lowered.startswith("http://") or lowered.startswith("https://"):
            continue
        if "all rights reserved" in lowered:
            continue
        if lowered.startswith("printed in the united states"):
            continue
        filtered.append(compact)
    return "\n".join(filtered).strip()


def cleaned_chunk_body(text: str) -> str:
    return remove_light_boilerplate(strip_source_banner(text))


def summarize_excerpt(text: str, max_chars: int = 360) -> str:
    compact = clean_excerpt(text, max_chars * 2)
    sentences = [segment.strip() for segment in re.split(r"[.!?]\s+", compact) if segment.strip()]
    selected = []
    for segment in sentences:
        lowered = segment.lower()
        if len(segment.split()) < 6:
            continue
        if "copyright" in lowered or "all rights reserved" in lowered:
            continue
        selected.append(segment)
        if len(selected) >= 2:
            break
    if not selected:
        words = compact.split()
        selected = [" ".join(words[: min(len(words), 45)]).strip()]
    summary = ". ".join(selected).strip()
    if summary and not summary.endswith("."):
        summary += "."
    return summary[:max_chars].strip()


def source_label(document: CorpusDocument) -> str:
    pieces = []
    if document.title:
        pieces.append(document.title)
    if document.author:
        pieces.append(f"by {document.author}")
    label = " ".join(pieces).strip()
    return label or document.source_id or "the source"


def make_record(user: str, assistant: str, metadata: Dict[str, object]) -> Dict[str, object]:
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
        ],
        "metadata": metadata,
    }


def limit_records(records: Sequence[Dict[str, object]], cap: int) -> List[Dict[str, object]]:
    if cap <= 0:
        return list(records)
    return list(records[:cap])


def scaled_cap(count: int, multiplier: float) -> int:
    return max(0, int(round(count * multiplier)))


def synthetic_records() -> List[Dict[str, object]]:
    return [
        make_record(
            "Question: What can you conclude when no supporting evidence was retrieved?",
            "I should not overstate this. I do not have enough grounded evidence to answer confidently yet.",
            {"kind": "abstention"},
        ),
        make_record(
            "Evidence A: The source says the experiment succeeded.\n"
            "Evidence B: A later note says the same experiment failed.\n"
            "Answer cautiously and mention the conflict.",
            "The evidence is conflicting: one source says the experiment succeeded, while a later note says it failed. "
            "I should present that contradiction explicitly rather than claim certainty.",
            {"kind": "contradiction"},
        ),
        make_record(
            "Evidence: A fragmentary excerpt mentions a river estuary but gives little context.\n"
            "Draft: An estuary is definitely the only place where a river meets the sea.\n"
            "Revise the draft to be grounded and appropriately cautious.",
            "Based on the fragment, the passage appears to describe an estuary as a place where river water meets the sea, "
            "but the excerpt is too limited to justify stronger claims.",
            {"kind": "analytic_revision"},
        ),
        make_record(
            "Answer using only the evidence and cite the source title.",
            "According to the supplied source, the answer should stay tied to the excerpt and explicitly name the source title.",
            {"kind": "provenance"},
        ),
    ]


def audited_source_ids(path: Path) -> Optional[set[str]]:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None

    allowed: set[str] = set()
    for item in payload.get("sources", []):
        if item.get("present_in_corpus") and item.get("searchable") and not item.get("placeholder_only") and not item.get("duplicate_only"):
            source_id = item.get("source_id")
            if source_id:
                allowed.add(str(source_id))
    return allowed if allowed else None


def command_catalog_records(path: Path) -> List[Dict[str, object]]:
    if not path.exists():
        return []
    records: List[Dict[str, object]] = []
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue

            command = str(payload.get("command", "")).strip()
            summary = str(payload.get("summary", "")).strip()
            details = str(payload.get("details", "")).strip()
            usage = str(payload.get("usage", "")).strip()
            prompts = [segment.strip() for segment in str(payload.get("prompts", "")).split("|") if segment.strip()]
            if not command or not summary:
                continue

            answer = f"Use `{command}` to {summary}"
            if usage:
                answer += f" Run `{usage}`."
            if details:
                answer += f" {details}"

            for prompt in prompts or [f"How do I use {command}?"]:
                records.append(
                    make_record(
                        prompt,
                        answer,
                        {
                            "kind": "command_help",
                            "command": command,
                        },
                    )
                )
    return records


def corpus_records(conn: sqlite3.Connection,
                   chunks_per_document: int,
                   excerpt_chars: int,
                   allowed_source_ids: Optional[set[str]] = None) -> List[Dict[str, object]]:
    query = """
        SELECT d.source_id, d.title, d.author, d.topic, d.language,
               c.chunk_index, c.content
        FROM documents d
        JOIN chunks c ON c.source_id = d.source_id
        ORDER BY d.source_id, c.chunk_index
    """
    rows = conn.execute(query).fetchall()

    per_doc_counts: Dict[str, int] = {}
    records: List[Dict[str, object]] = []
    for source_id, title, author, topic, language, chunk_index, content in rows:
        if allowed_source_ids is not None and source_id not in allowed_source_ids:
            continue
        count = per_doc_counts.get(source_id, 0)
        if count >= chunks_per_document:
            continue
        per_doc_counts[source_id] = count + 1

        document = CorpusDocument(
            source_id=source_id,
            title=title or "",
            author=author or "",
            topic=topic or "",
            language=language or "",
        )
        chunk = CorpusChunk(source_id=source_id, chunk_index=chunk_index, content=content or "")
        body = cleaned_chunk_body(chunk.content)
        if len(body.split()) < 40:
            continue
        excerpt = clean_excerpt(body, excerpt_chars)
        summary = summarize_excerpt(body)
        label = source_label(document)
        topic_label = document.topic or "the passage"
        provenance = f"{label}"
        if document.topic:
            provenance += f" [{document.topic}]"

        records.append(
            make_record(
                f"Using only this excerpt from {provenance}, what does it say about {topic_label}?\n\nExcerpt:\n{excerpt}",
                f"According to {label}, {summary}\n[source] {label}",
                {
                    "kind": "corpus_summary",
                    "source_id": document.source_id,
                    "chunk_index": chunk.chunk_index,
                    "topic": document.topic,
                    "language": document.language,
                },
            )
        )
        records.append(
            make_record(
                f"Answer cautiously and mention the source. What can be grounded from this excerpt from {provenance}?\n\nExcerpt:\n{excerpt}",
                f"Grounded only in {label}, the excerpt indicates: {summary}\n"
                f"If more detail is needed, I should retrieve more evidence rather than guess.\n[source] {label}",
                {
                    "kind": "grounded_answer",
                    "source_id": document.source_id,
                    "chunk_index": chunk.chunk_index,
                    "topic": document.topic,
                },
            )
        )
    return records


def mission_trace_records(path: Path) -> List[Dict[str, object]]:
    if not path.exists():
        return []

    records: List[Dict[str, object]] = []
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue

            objective = payload.get("objective") or payload.get("prompt")
            response = payload.get("visible_response") or payload.get("response")
            recommendation = payload.get("final_recommendation", "")
            rationale_summary = payload.get("rationale_summary", "")
            sensor_readings = payload.get("sensor_readings") or []
            draft = payload.get("draft_response", "")
            critique = payload.get("analytic_critique", "")
            review_status = payload.get("review_status", "")
            top_suggested_fix = payload.get("top_suggested_fix", "")
            repair_decision = payload.get("repair_decision", "")
            phase = payload.get("phase", "")
            if not objective or not response:
                continue

            records.append(
                make_record(
                    objective,
                    response,
                    {
                        "kind": "mission_trace",
                        "recommendation": recommendation,
                    },
                )
            )

            if sensor_readings:
                sensor_lines = []
                for reading in sensor_readings[:6]:
                    sensor_lines.append(
                        f"- {reading.get('channel', 'sensor')} -> {reading.get('hypothesis', 'grounded_answer')} = "
                        f"{reading.get('value', 0.0)} ({reading.get('rationale', '')})"
                    )
                records.append(
                    make_record(
                        "Explain why Cognos allowed or blocked this answer based on the fusion sensors.\n"
                        f"Objective: {objective}\n"
                        f"Recommendation: {recommendation}\n"
                        "Sensor readings:\n" + "\n".join(sensor_lines),
                        (
                            "The answer policy should follow the fusion evidence. "
                            + (rationale_summary or "Use the strongest grounded sensors, mention conflicts, and do not overstate certainty.")
                        ),
                        {
                            "kind": "fusion_trace",
                            "recommendation": recommendation,
                        },
                    )
                )

            if draft and critique and response:
                records.append(
                    make_record(
                        "Revise this Cognos mission draft using the analytic critique.\n"
                        f"Objective: {objective}\n"
                        f"Draft:\n{draft}\n\n"
                        f"Critique:\n{critique}",
                        response,
                        {
                            "kind": "mission_revision",
                            "review_status": review_status,
                            "repair_decision": repair_decision,
                            "phase": phase,
                        },
                    )
                )

            if draft and (critique or top_suggested_fix or review_status):
                policy_parts = []
                if review_status:
                    policy_parts.append(f"Review status: {review_status}")
                if top_suggested_fix:
                    policy_parts.append(f"Top suggested fix: {top_suggested_fix}")
                if phase:
                    policy_parts.append(f"Phase: {phase}")
                if recommendation:
                    policy_parts.append(f"Fusion recommendation: {recommendation}")
                policy_prompt = (
                    "Decide Cognos's next action for this mission state.\n"
                    f"Objective: {objective}\n"
                    f"Draft:\n{draft}\n\n"
                    + "\n".join(policy_parts)
                )
                policy_answer = (
                    f"Choose `{repair_decision or 'keep'}`. "
                    + (rationale_summary or "Prefer revise when critique identifies grounded gaps, and abstain when evidence stays too weak.")
                )
                records.append(
                    make_record(
                        policy_prompt,
                        policy_answer,
                        {
                            "kind": "mission_policy",
                            "review_status": review_status,
                            "repair_decision": repair_decision,
                            "phase": phase,
                        },
                    )
                )

            if top_suggested_fix:
                records.append(
                    make_record(
                        "Produce the smallest repair instruction for this Cognos mission.\n"
                        f"Objective: {objective}\n"
                        f"Review status: {review_status or 'unknown'}\n"
                        f"Critique:\n{critique or '(none)'}",
                        top_suggested_fix,
                        {
                            "kind": "mission_repair",
                            "review_status": review_status,
                            "repair_decision": repair_decision,
                            "phase": phase,
                        },
                    )
                )
    return records


def apply_family_controls(records: Sequence[Dict[str, object]], args: argparse.Namespace) -> List[Dict[str, object]]:
    grouped: Dict[str, List[Dict[str, object]]] = {}
    passthrough: List[Dict[str, object]] = []
    for record in records:
        kind = str(record.get("metadata", {}).get("kind", ""))
        if kind:
            grouped.setdefault(kind, []).append(record)
        else:
            passthrough.append(record)

    controls = {
        "corpus_summary": (args.cap_corpus_summary, args.multiplier_corpus_summary),
        "grounded_answer": (args.cap_grounded_answer, args.multiplier_grounded_answer),
        "mission_trace": (args.cap_mission_trace, args.multiplier_mission_trace),
        "mission_revision": (args.cap_mission_revision, args.multiplier_mission_revision),
        "mission_policy": (args.cap_mission_policy, args.multiplier_mission_policy),
        "mission_repair": (args.cap_mission_repair, args.multiplier_mission_repair),
        "command_help": (args.cap_command_help, args.multiplier_command_help),
        "abstention": (args.cap_synthetic_caution, args.multiplier_synthetic_caution),
        "contradiction": (args.cap_synthetic_caution, args.multiplier_synthetic_caution),
        "analytic_revision": (args.cap_synthetic_caution, args.multiplier_synthetic_caution),
        "provenance": (args.cap_synthetic_caution, args.multiplier_synthetic_caution),
    }

    controlled: List[Dict[str, object]] = []
    for kind, entries in grouped.items():
        cap, multiplier = controls.get(kind, (0, 1.0))
        scaled = limit_records(entries, scaled_cap(len(entries), multiplier))
        if cap > 0:
            scaled = limit_records(scaled, cap)
        controlled.extend(scaled)
    controlled.extend(passthrough)
    return controlled


def dedupe_records(records: Sequence[Dict[str, object]]) -> List[Dict[str, object]]:
    seen = set()
    deduped = []
    for record in records:
        digest = hashlib.sha1(
            json.dumps(record["messages"], sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        deduped.append(record)
    return deduped


def write_jsonl(path: Path, records: Iterable[Dict[str, object]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def split_records(records: Sequence[Dict[str, object]]) -> Tuple[List[Dict[str, object]], List[Dict[str, object]], List[Dict[str, object]]]:
    train: List[Dict[str, object]] = []
    valid: List[Dict[str, object]] = []
    test: List[Dict[str, object]] = []
    for record in records:
        digest = hashlib.sha1(
            json.dumps(record["messages"], sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        bucket = int(digest[:2], 16) % 20
        if bucket == 0:
            test.append(record)
        elif bucket in {1, 2}:
            valid.append(record)
        else:
            train.append(record)
    return train, valid, test


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a chat-format SFT dataset from Cognos corpus storage.")
    parser.add_argument("--corpus-db", type=Path, default=default_corpus_db(), help="Path to corpus.sqlite")
    parser.add_argument("--audit-report", type=Path, default=default_audit_report(), help="Optional corpus truth report JSON")
    parser.add_argument("--command-catalog", type=Path, default=default_command_catalog(), help="Command catalog JSONL path")
    parser.add_argument("--mission-traces", type=Path, default=default_mission_traces(), help="Optional mission trace JSONL")
    parser.add_argument("--output", type=Path, default=default_output(), help="Combined output JSONL path")
    parser.add_argument("--split-dir", type=Path, default=default_split_dir(), help="Directory for train/valid/test JSONL files")
    parser.add_argument("--chunks-per-document", type=int, default=30, help="Maximum chunks per source document")
    parser.add_argument("--excerpt-chars", type=int, default=900, help="Maximum excerpt size included in prompts")
    parser.add_argument("--skip-mission-traces", action="store_true", help="Do not include mission trace records")
    parser.add_argument("--cap-corpus-summary", type=int, default=0, help="Optional cap for corpus_summary records")
    parser.add_argument("--cap-grounded-answer", type=int, default=0, help="Optional cap for grounded_answer records")
    parser.add_argument("--cap-mission-trace", type=int, default=0, help="Optional cap for mission_trace records")
    parser.add_argument("--cap-mission-revision", type=int, default=0, help="Optional cap for mission_revision records")
    parser.add_argument("--cap-mission-policy", type=int, default=0, help="Optional cap for mission_policy records")
    parser.add_argument("--cap-mission-repair", type=int, default=0, help="Optional cap for mission_repair records")
    parser.add_argument("--cap-command-help", type=int, default=0, help="Optional cap for command_help records")
    parser.add_argument("--cap-synthetic-caution", type=int, default=0, help="Optional cap for abstention/contradiction/analytic_revision/provenance records")
    parser.add_argument("--multiplier-corpus-summary", type=float, default=1.0, help="Multiplier for corpus_summary records before caps")
    parser.add_argument("--multiplier-grounded-answer", type=float, default=1.0, help="Multiplier for grounded_answer records before caps")
    parser.add_argument("--multiplier-mission-trace", type=float, default=1.0, help="Multiplier for mission_trace records before caps")
    parser.add_argument("--multiplier-mission-revision", type=float, default=1.0, help="Multiplier for mission_revision records before caps")
    parser.add_argument("--multiplier-mission-policy", type=float, default=1.0, help="Multiplier for mission_policy records before caps")
    parser.add_argument("--multiplier-mission-repair", type=float, default=1.0, help="Multiplier for mission_repair records before caps")
    parser.add_argument("--multiplier-command-help", type=float, default=1.0, help="Multiplier for command_help records before caps")
    parser.add_argument("--multiplier-synthetic-caution", type=float, default=1.0, help="Multiplier for abstention/contradiction/analytic_revision/provenance records before caps")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    corpus_db = args.corpus_db.expanduser().resolve()
    if not corpus_db.exists():
        raise SystemExit(f"Corpus database not found: {corpus_db}")

    conn = sqlite3.connect(str(corpus_db))
    try:
        records = corpus_records(
            conn,
            args.chunks_per_document,
            args.excerpt_chars,
            audited_source_ids(args.audit_report.expanduser().resolve()),
        )
    finally:
        conn.close()

    records.extend(command_catalog_records(args.command_catalog.expanduser().resolve()))
    records.extend(synthetic_records())
    if not args.skip_mission_traces:
        records.extend(mission_trace_records(args.mission_traces.expanduser().resolve()))
    records = apply_family_controls(records, args)
    records = dedupe_records(records)

    output = args.output.expanduser().resolve()
    split_dir = args.split_dir.expanduser().resolve()
    train, valid, test = split_records(records)

    total = write_jsonl(output, records)
    split_dir.mkdir(parents=True, exist_ok=True)
    train_count = write_jsonl(split_dir / "train.jsonl", train)
    valid_count = write_jsonl(split_dir / "valid.jsonl", valid)
    test_count = write_jsonl(split_dir / "test.jsonl", test)

    print(f"Combined records: {total}")
    print(f"Train records:    {train_count}")
    print(f"Valid records:    {valid_count}")
    print(f"Test records:     {test_count}")
    print(f"Output JSONL:     {output}")
    print(f"Split directory:  {split_dir}")
    return 0 if total > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
