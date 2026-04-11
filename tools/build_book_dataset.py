#!/usr/bin/env python3
"""
Build a Cognos JSONL dataset from a local library of books.

This tool is intentionally offline-first. It does not download books.
Use it only with public-domain texts or local copies you are legally allowed to process.

It prepares data for the native C++ trainer by producing JSONL records with at least:
- instruction
- output

Extra metadata fields are included as strings for future tooling.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

try:
    from bs4 import BeautifulSoup
except Exception:  # pragma: no cover
    BeautifulSoup = None

try:
    from pypdf import PdfReader
except Exception:  # pragma: no cover
    PdfReader = None

SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md", ".rst", ".html", ".htm"}
STOPWORDS = {
    "the", "and", "for", "that", "with", "from", "this", "there", "their", "have", "were", "which",
    "when", "what", "where", "while", "into", "about", "than", "then", "them", "they", "would", "could",
    "should", "been", "being", "does", "did", "done", "such", "very", "more", "most", "some", "many",
    "much", "also", "only", "each", "other", "another", "shall", "will", "upon", "under", "over",
    "between", "after", "before", "because", "through", "these", "those", "whose", "therefore",
    "та", "але", "або", "що", "для", "про", "при", "під", "над", "через", "після", "перед", "також",
    "лише", "який", "яка", "яке", "які", "бути", "було", "були", "це", "цей", "ця", "ці", "той", "такий",
    "того", "тому", "якщо", "коли", "тоді", "щоб", "вони", "вона", "воно", "його", "її", "їх", "свої",
    "как", "для", "это", "этот", "эта", "эти", "того", "когда", "если", "после", "перед", "через",
    "und", "der", "die", "das", "ein", "eine", "mit", "von", "ist", "sind", "nicht", "über", "auch",
    "que", "para", "con", "como", "pero", "una", "las", "los", "del", "por", "más", "este", "esta",
    "och", "det", "som", "att", "inte", "med", "för", "den", "ett", "että", "kun", "joka", "sekä",
    "ir", "kad", "yra", "bei", "uno",
}

DEFAULT_CHUNK_SIZE = 2200
DEFAULT_CHUNK_OVERLAP = 280
DEFAULT_MIN_CHUNK_CHARS = 500
DEFAULT_VARIANTS_PER_CHUNK = 2
DEFAULT_TARGET_SIZE_MB = 100


@dataclass(frozen=True)
class SourceSpec:
    path: Path
    metadata: Dict[str, str]


@dataclass(frozen=True)
class ChunkRecord:
    text: str
    page_start: int
    page_end: int


@dataclass(frozen=True)
class ExtractionResult:
    pages: List[str]
    extraction_method: str
    ocr_used: bool
    page_count: int


@dataclass
class BuildStats:
    files_seen: int = 0
    files_used: int = 0
    records_written: int = 0
    output_bytes: int = 0
    unreadable_files: int = 0
    empty_files: int = 0
    ocr_used_files: int = 0
    per_topic: Dict[str, int] = None
    coverage_entries: List[Dict[str, object]] = None

    def __post_init__(self) -> None:
        if self.per_topic is None:
            self.per_topic = defaultdict(int)
        if self.coverage_entries is None:
            self.coverage_entries = []


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def default_storage_root() -> Path:
    env = os.environ.get("COGNOS_STORAGE_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return (repo_root() / ".." / "Cognos_Storage").resolve()


def default_source_root() -> Path:
    return default_storage_root() / "source_books"


def default_output_path() -> Path:
    return default_storage_root() / "data" / "training_data.jsonl"


def default_coverage_report_path() -> Path:
    return default_storage_root() / "data" / "dataset_coverage.json"


def default_ocr_cache_dir() -> Path:
    return default_storage_root() / "data" / "ocr_cache"


def sanitize_spaces(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def normalize_source_id(source_id: str, source_path: str, title: str) -> str:
    value = (source_id or "").strip() or (source_path or "").strip() or (title or "").strip() or "dataset"
    cleaned = []
    for char in value:
        if char.isalnum() or char == "_":
            cleaned.append(char.lower())
        elif char.isspace() or char in "-/:":
            cleaned.append("_")
    return "".join(cleaned) or "unnamed_atom"


def strip_repeated_short_lines(text: str) -> str:
    def looks_like_header_or_footer(line: str) -> bool:
        stripped = line.strip()
        if not stripped:
            return False
        if len(stripped) > 60:
            return False
        if len(stripped.split()) > 8:
            return False
        if any(mark in stripped for mark in ".!?;:"):
            return False
        return True

    lines = text.splitlines()
    counter = Counter(line.strip() for line in lines if looks_like_header_or_footer(line))
    repeated = {line for line, count in counter.items() if count >= 6}
    if not repeated:
        return text
    return "\n".join(line for line in lines if line.strip() not in repeated)


def clean_text(text: str) -> str:
    return sanitize_spaces(strip_repeated_short_lines(text))


def extract_text_from_plaintext(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def extract_text_from_html(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if BeautifulSoup is None:
        return raw
    soup = BeautifulSoup(raw, "html.parser")
    return soup.get_text("\n")


def pdfinfo_page_count(path: Path) -> int:
    if shutil.which("pdfinfo") is None:
        return 0
    try:
        result = subprocess.run(
            ["pdfinfo", str(path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            encoding="utf-8",
            errors="ignore",
        )
    except OSError:
        return 0
    if result.returncode != 0:
        return 0
    match = re.search(r"^Pages:\s+(\d+)\s*$", result.stdout, flags=re.MULTILINE)
    return int(match.group(1)) if match else 0


def pdftotext_page(path: Path, page_number: int) -> str:
    if shutil.which("pdftotext") is None:
        return ""
    command = [
        "pdftotext", "-layout", "-f", str(page_number), "-l", str(page_number), str(path), "-"
    ]
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            encoding="utf-8",
            errors="ignore",
        )
    except OSError:
        return ""
    return result.stdout if result.returncode == 0 else ""


def weak_text_score(text: str) -> float:
    cleaned = clean_text(text)
    if not cleaned:
        return 1.0
    alpha_chars = sum(1 for ch in cleaned if ch.isalpha())
    if alpha_chars == 0:
        return 1.0
    alpha_ratio = alpha_chars / max(1, len(cleaned))
    if len(cleaned) >= 500 and alpha_ratio >= 0.45:
        return 0.0
    if len(cleaned) >= 220 and alpha_ratio >= 0.30:
        return 0.25
    if len(cleaned) >= 120 and alpha_ratio >= 0.20:
        return 0.55
    return 1.0


def extract_pdf_pages_with_pdftotext(path: Path, page_count: int) -> List[str]:
    if page_count <= 0 or shutil.which("pdftotext") is None:
        return []
    pages: List[str] = []
    for page_number in range(1, page_count + 1):
        pages.append(clean_text(pdftotext_page(path, page_number)))
    return pages


def extract_pdf_pages_with_pypdf(path: Path) -> List[str]:
    if PdfReader is None:
        return []
    reader = PdfReader(str(path))
    pages: List[str] = []
    for page in reader.pages:
        pages.append(clean_text(page.extract_text() or ""))
    return pages


def cached_ocr_path(path: Path, ocr_cache_dir: Path, force_ocr: bool = False) -> Path:
    digest = hashlib.sha256(str(path.resolve()).encode("utf-8") + str(path.stat().st_mtime_ns).encode("utf-8")).hexdigest()[:16]
    suffix = ".force_ocr.pdf" if force_ocr else ".ocr.pdf"
    return ocr_cache_dir / f"{path.stem}_{digest}{suffix}"


def maybe_run_ocr(path: Path, ocr_cache_dir: Optional[Path], verbose: bool, force_ocr: bool = False) -> Optional[Path]:
    if ocr_cache_dir is None or shutil.which("ocrmypdf") is None:
        return None
    ocr_cache_dir.mkdir(parents=True, exist_ok=True)
    output_pdf = cached_ocr_path(path, ocr_cache_dir, force_ocr=force_ocr)
    if output_pdf.exists() and output_pdf.stat().st_size > 0:
        return output_pdf
    command = [
        "ocrmypdf",
        "--force-ocr" if force_ocr else "--skip-text",
        "--quiet",
        str(path),
        str(output_pdf),
    ]
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            encoding="utf-8",
            errors="ignore",
        )
    except OSError:
        return None
    if result.returncode != 0:
        if verbose:
            print(f"[WARN] OCR failed for {path}: {result.stderr.strip()}", file=sys.stderr)
        return None
    return output_pdf if output_pdf.exists() else None


def extract_text_pages_from_pdf(path: Path, ocr_cache_dir: Optional[Path] = None, verbose: bool = False) -> ExtractionResult:
    page_count = pdfinfo_page_count(path)

    pages = extract_pdf_pages_with_pdftotext(path, page_count)
    extraction_method = "pdftotext"

    if not pages:
        pages = extract_pdf_pages_with_pypdf(path)
        extraction_method = "pypdf" if pages else "unreadable"
        page_count = max(page_count, len(pages))

    weak_pages = sum(1 for page in pages if weak_text_score(page) >= 0.75)
    needs_ocr = bool(pages) and weak_pages >= max(1, len(pages) // 2)
    if not pages or needs_ocr:
        ocr_pdf = maybe_run_ocr(path, ocr_cache_dir, verbose, force_ocr=False)
        if ocr_pdf is not None:
            ocr_page_count = pdfinfo_page_count(ocr_pdf) or page_count
            ocr_pages = extract_pdf_pages_with_pdftotext(ocr_pdf, ocr_page_count)
            if ocr_pages and sum(len(page) for page in ocr_pages) > sum(len(page) for page in pages):
                return ExtractionResult(
                    pages=ocr_pages,
                    extraction_method="ocrmypdf+pdftotext",
                    ocr_used=True,
                    page_count=max(page_count, ocr_page_count),
                )
        force_ocr_pdf = maybe_run_ocr(path, ocr_cache_dir, verbose, force_ocr=True)
        if force_ocr_pdf is not None:
            force_ocr_page_count = pdfinfo_page_count(force_ocr_pdf) or page_count
            force_ocr_pages = extract_pdf_pages_with_pdftotext(force_ocr_pdf, force_ocr_page_count)
            if force_ocr_pages and sum(len(page) for page in force_ocr_pages) > sum(len(page) for page in pages):
                return ExtractionResult(
                    pages=force_ocr_pages,
                    extraction_method="ocrmypdf(force)+pdftotext",
                    ocr_used=True,
                    page_count=max(page_count, force_ocr_page_count),
                )

    if not pages:
        raise RuntimeError("No PDF extraction backend produced text")
    return ExtractionResult(
        pages=pages,
        extraction_method=extraction_method,
        ocr_used=False,
        page_count=max(page_count, len(pages)),
    )


def extract_text_pages(path: Path, ocr_cache_dir: Optional[Path] = None, verbose: bool = False) -> ExtractionResult:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_text_pages_from_pdf(path, ocr_cache_dir=ocr_cache_dir, verbose=verbose)
    if suffix in {".txt", ".md", ".rst"}:
        return ExtractionResult(
            pages=[clean_text(extract_text_from_plaintext(path))],
            extraction_method="plaintext",
            ocr_used=False,
            page_count=1,
        )
    if suffix in {".html", ".htm"}:
        return ExtractionResult(
            pages=[clean_text(extract_text_from_html(path))],
            extraction_method="html",
            ocr_used=False,
            page_count=1,
        )
    raise ValueError(f"Unsupported file type: {path}")


def split_long_piece(text: str, target: int) -> List[str]:
    if len(text) <= target:
        return [text]
    sentences = re.split(r"(?<=[.!?…;:])\s+", text)
    if len(sentences) <= 1:
        return [text[i : i + target].strip() for i in range(0, len(text), target) if text[i : i + target].strip()]
    pieces: List[str] = []
    current: List[str] = []
    current_len = 0
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > target:
            if current:
                pieces.append(" ".join(current).strip())
                current = []
                current_len = 0
            pieces.extend(part.strip() for part in [sentence[i : i + target] for i in range(0, len(sentence), target)] if part.strip())
            continue
        projected = current_len + len(sentence) + (1 if current else 0)
        if current and projected > target:
            pieces.append(" ".join(current).strip())
            current = [sentence]
            current_len = len(sentence)
        else:
            current.append(sentence)
            current_len = projected
    if current:
        pieces.append(" ".join(current).strip())
    return [piece for piece in pieces if piece]


def page_pieces(pages: Sequence[str], target: int) -> List[Tuple[int, str]]:
    pieces: List[Tuple[int, str]] = []
    for page_number, page_text in enumerate(pages, start=1):
        cleaned = clean_text(page_text)
        if not cleaned:
            continue
        paragraphs = [segment.strip() for segment in re.split(r"\n\s*\n", cleaned) if segment.strip()]
        if not paragraphs:
            paragraphs = [cleaned]
        for paragraph in paragraphs:
            for piece in split_long_piece(paragraph, max(700, target)):
                if piece.strip():
                    pieces.append((page_number, piece.strip()))
    return pieces


def tail_with_word_boundary(text: str, max_chars: int) -> str:
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    tail = text[-max_chars:]
    first_space = tail.find(" ")
    if first_space != -1 and first_space < max_chars // 2:
        tail = tail[first_space + 1 :]
    return tail.strip()


def chunk_pages(pages: Sequence[str], chunk_size: int, overlap: int, min_chunk_chars: int) -> List[ChunkRecord]:
    pieces = page_pieces(pages, max(400, chunk_size - 200))
    chunks: List[ChunkRecord] = []
    current_parts: List[str] = []
    current_len = 0
    start_page: Optional[int] = None
    end_page: Optional[int] = None

    def add_chunk() -> None:
        nonlocal current_parts, current_len, start_page, end_page
        if not current_parts or start_page is None or end_page is None:
            return
        chunk_text = "\n\n".join(current_parts).strip()
        if len(chunk_text) >= min_chunk_chars:
            chunks.append(ChunkRecord(text=chunk_text, page_start=start_page, page_end=end_page))
        current_parts = []
        current_len = 0
        start_page = None
        end_page = None

    for page_number, piece in pieces:
        projected = current_len + len(piece) + (2 if current_parts else 0)
        if current_parts and projected > chunk_size:
            chunk_text = "\n\n".join(current_parts).strip()
            if len(chunk_text) >= min_chunk_chars and start_page is not None and end_page is not None:
                chunks.append(ChunkRecord(text=chunk_text, page_start=start_page, page_end=end_page))
                overlap_text = tail_with_word_boundary(chunk_text, overlap)
                current_parts = [overlap_text] if overlap_text else []
                current_len = len(overlap_text)
                start_page = end_page
            else:
                current_parts = []
                current_len = 0
                start_page = None
        if not current_parts:
            start_page = page_number
            end_page = page_number
        current_parts.append(piece)
        current_len += len(piece) + (2 if len(current_parts) > 1 else 0)
        end_page = page_number

    add_chunk()
    return chunks


def slug_to_title(text: str) -> str:
    cleaned = text.replace("_", " ").replace("-", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.title() if cleaned and cleaned.lower() == cleaned else cleaned


def split_source_tokens(text: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", text)


def strip_leading_numeric_tokens(tokens: Sequence[str]) -> List[str]:
    items = list(tokens)
    while items and items[0].isdigit():
        items.pop(0)
    return items


def looks_like_name_token(token: str) -> bool:
    if len(token) < 2:
        return False
    if token.lower() in {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}:
        return False
    return token[0].isupper() and all(ch.isalpha() or ch in "'-" for ch in token[1:])


def can_infer_author_from_source_name(name: str) -> bool:
    stem = Path(name).stem
    return bool(re.match(r"^\s*\d+", stem)) or " - " in name or " — " in name


def infer_author_and_title_from_source(path: Path) -> Dict[str, str]:
    stem = path.stem.replace("_", " ").replace("-", " ")
    tokens = strip_leading_numeric_tokens(split_source_tokens(stem))
    if not tokens:
        return {"author": "", "title": slug_to_title(path.stem)}

    author = ""
    title_tokens = list(tokens)
    if can_infer_author_from_source_name(path.name) and len(tokens) >= 3:
        if looks_like_name_token(tokens[0]) and looks_like_name_token(tokens[1]):
            author = f"{tokens[0]} {tokens[1]}"
            title_tokens = tokens[2:]

    title = slug_to_title(" ".join(title_tokens).strip()) if title_tokens else slug_to_title(path.stem)
    return {"author": author, "title": title}


def infer_language_from_path(rel_path: Path) -> str:
    mapping = {
        "uk": "ukrainian", "ukrainian": "ukrainian", "ua": "ukrainian",
        "finnish": "finnish", "fi": "finnish",
        "lithuanian": "lithuanian", "lt": "lithuanian",
        "german": "german", "de": "german",
        "swedish": "swedish", "sv": "swedish",
        "spanish": "spanish", "es": "spanish",
        "english": "english", "en": "english",
    }
    for part in rel_path.parts:
        key = part.strip().lower()
        if key in mapping:
            return mapping[key]
    return "unknown"


def infer_metadata(path: Path, source_root: Path) -> Dict[str, str]:
    rel = path.relative_to(source_root)
    parts = list(rel.parts)
    topic = slug_to_title(parts[0]) if len(parts) >= 2 else "books"
    subtopic = slug_to_title(parts[1]) if len(parts) >= 3 else ""
    inferred = infer_author_and_title_from_source(path)
    author = inferred["author"] or (slug_to_title(parts[-2]) if len(parts) >= 3 else "")
    return {
        "collection": "books",
        "topic": topic,
        "subtopic": subtopic,
        "author": author,
        "title": inferred["title"] or slug_to_title(path.stem),
        "language": infer_language_from_path(rel),
        "source_path": rel.as_posix(),
    }


def merge_metadata(base: Dict[str, str], override: Dict[str, str]) -> Dict[str, str]:
    merged = dict(base)
    for key, value in override.items():
        if value is None:
            continue
        value_str = str(value).strip()
        if value_str:
            merged[key] = value_str
    return merged


def iter_alpha_words(text: str) -> Iterator[str]:
    buffer: List[str] = []
    for char in text.lower():
        if char.isalpha():
            buffer.append(char)
        else:
            if len(buffer) >= 4:
                yield "".join(buffer)
            buffer = []
    if len(buffer) >= 4:
        yield "".join(buffer)


def extract_keywords(text: str, limit: int = 8) -> List[str]:
    counts = Counter(word for word in iter_alpha_words(text) if word not in STOPWORDS)
    return [word for word, _ in counts.most_common(limit)]


def chunk_header(metadata: Dict[str, str], chunk_index: int, page_start: int, page_end: int) -> str:
    author = metadata.get("author") or "unknown"
    title = metadata.get("title") or "untitled"
    topic = metadata.get("topic") or "books"
    language = metadata.get("language") or "unknown"
    source_path = metadata.get("source_path") or "unknown"
    page_text = f"page {page_start}" if page_start == page_end else f"pages {page_start}-{page_end}"
    return (
        f"[Source: {title} | Author: {author} | Topic: {topic} | Language: {language} | "
        f"Section: chunk {chunk_index:05d} | {page_text} | File: {source_path}]"
    )


def instruction_variants(metadata: Dict[str, str], keywords: Sequence[str], chunk_index: int, page_start: int, page_end: int, variants_per_chunk: int) -> List[str]:
    author = metadata.get("author") or "unknown"
    title = metadata.get("title") or "untitled"
    topic = metadata.get("topic") or "books"
    subtopic = metadata.get("subtopic") or ""
    language = metadata.get("language") or "unknown"
    keyword_text = ", ".join(keywords) if keywords else "general content"
    pages = f"{page_start}" if page_start == page_end else f"{page_start}-{page_end}"
    options = [
        (
            f"book knowledge | topic={topic} | subtopic={subtopic or 'general'} | author={author} | title={title} | "
            f"language={language} | pages={pages} | section=chunk {chunk_index:05d} | keywords={keyword_text}"
        ),
        f"What does '{title}' by {author} discuss about {keyword_text}?",
        f"Summarize the passage from '{title}' on {keyword_text}.",
    ]
    return options[: max(1, min(variants_per_chunk, len(options)))]


def write_example_manifest(path: Path) -> None:
    manifest = {
        "description": (
            "Offline corpus manifest for Cognos. Fill the glob values with your own local files or public-domain texts. "
            "The script never downloads content. Modern copyrighted works such as Harry Potter must only be used if you already have a lawful local copy."
        ),
        "entries": [
            {"glob": "physics/feynman/**/*.pdf", "topic": "physics", "subtopic": "lectures", "author": "Richard P. Feynman", "title": "The Feynman Lectures on Physics", "language": "english"},
            {"glob": "physics/other/**/*.pdf", "topic": "physics", "subtopic": "general", "language": "english"},
            {"glob": "math/algebra/**/*.*", "topic": "math", "subtopic": "algebra"},
            {"glob": "math/geometry/**/*.*", "topic": "math", "subtopic": "geometry"},
            {"glob": "math/calculus/**/*.*", "topic": "math", "subtopic": "calculus"},
            {"glob": "math/topology/**/*.*", "topic": "math", "subtopic": "topology"},
            {"glob": "math/probability/**/*.*", "topic": "math", "subtopic": "probability"},
            {"glob": "math/group_theory/**/*.*", "topic": "math", "subtopic": "group theory"},
            {"glob": "math/number_theory/**/*.*", "topic": "math", "subtopic": "number theory"},
            {"glob": "philosophy/kant/**/*.*", "topic": "philosophy", "subtopic": "kant", "author": "Immanuel Kant"},
            {"glob": "philosophy/husserl/**/*.*", "topic": "philosophy", "subtopic": "husserl", "author": "Edmund Husserl"},
            {"glob": "religion/bible/**/*.*", "topic": "religion", "subtopic": "bible"},
            {"glob": "myths/ukraine/**/*.*", "topic": "myths", "subtopic": "ukraine"},
            {"glob": "myths/ireland/**/*.*", "topic": "myths", "subtopic": "ireland"},
            {"glob": "myths/finland/**/*.*", "topic": "myths", "subtopic": "finland"},
            {"glob": "myths/sweden/**/*.*", "topic": "myths", "subtopic": "sweden"},
            {"glob": "myths/sumerian/**/*.*", "topic": "myths", "subtopic": "sumerian"},
            {"glob": "myths/greek/**/*.*", "topic": "myths", "subtopic": "greek"},
            {"glob": "myths/egyptian/**/*.*", "topic": "myths", "subtopic": "egyptian"},
            {"glob": "myths/indian/**/*.*", "topic": "myths", "subtopic": "indian"},
            {"glob": "myths/chinese/**/*.*", "topic": "myths", "subtopic": "chinese"},
            {"glob": "myths/japanese/**/*.*", "topic": "myths", "subtopic": "japanese"},
            {"glob": "myths/african/**/*.*", "topic": "myths", "subtopic": "african"},
            {"glob": "fairy_tales/**/*.*", "topic": "fairy tales", "subtopic": "folk"},
            {"glob": "language_manuals/ukrainian/**/*.*", "topic": "language manuals", "subtopic": "ukrainian", "language": "ukrainian"},
            {"glob": "language_manuals/finnish/**/*.*", "topic": "language manuals", "subtopic": "finnish", "language": "finnish"},
            {"glob": "language_manuals/lithuanian/**/*.*", "topic": "language manuals", "subtopic": "lithuanian", "language": "lithuanian"},
            {"glob": "language_manuals/german/**/*.*", "topic": "language manuals", "subtopic": "german", "language": "german"},
            {"glob": "language_manuals/swedish/**/*.*", "topic": "language manuals", "subtopic": "swedish", "language": "swedish"},
            {"glob": "language_manuals/spanish/**/*.*", "topic": "language manuals", "subtopic": "spanish", "language": "spanish"},
            {"glob": "literature/lem_ukrainian/**/*.*", "topic": "literature", "subtopic": "stanislaw lem", "author": "Stanisław Lem", "language": "ukrainian"},
            {"glob": "literature/kafka/**/*.*", "topic": "literature", "subtopic": "kafka", "author": "Franz Kafka"},
            {"glob": "literature/joyce/**/*.*", "topic": "literature", "subtopic": "joyce", "author": "James Joyce"},
            {"glob": "literature/shakespeare/**/*.*", "topic": "literature", "subtopic": "shakespeare", "author": "William Shakespeare"},
            {"glob": "literature/alice_in_wonderland/**/*.*", "topic": "literature", "subtopic": "alice in wonderland", "author": "Lewis Carroll"},
            {"glob": "literature/harry_potter_local_copy_only/**/*.*", "topic": "literature", "subtopic": "harry potter", "author": "J. K. Rowling", "notes": "Use only your own lawful local copy; no auto-download is performed."},
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def load_manifest_entries(manifest_path: Path, source_root: Optional[Path]) -> List[SourceSpec]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    root = source_root.resolve() if source_root else manifest_path.parent.resolve()
    entries = manifest.get("entries", [])
    specs: List[SourceSpec] = []
    seen: set[Path] = set()
    for entry in entries:
        pattern = str(entry.get("glob", "")).strip()
        if not pattern:
            continue
        metadata = {str(k): str(v) for k, v in entry.items() if k != "glob" and v is not None}
        for path in sorted(root.glob(pattern)):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
                continue
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            inferred = infer_metadata(resolved, root)
            specs.append(SourceSpec(path=resolved, metadata=merge_metadata(inferred, metadata)))
    return specs


def walk_source_root(source_root: Path, max_files: int = 0) -> List[SourceSpec]:
    specs: List[SourceSpec] = []
    root = source_root.resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        specs.append(SourceSpec(path=path.resolve(), metadata=infer_metadata(path.resolve(), root)))
        if max_files > 0 and len(specs) >= max_files:
            break
    return specs


def ensure_parent_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def emit_records_for_source(spec: SourceSpec,
                            handle,
                            stats: BuildStats,
                            chunk_size: int,
                            overlap: int,
                            min_chunk_chars: int,
                            variants_per_chunk: int,
                            dry_run: bool,
                            verbose: bool,
                            ocr_cache_dir: Optional[Path] = None) -> None:
    stats.files_seen += 1
    normalized_source_id = normalize_source_id(spec.metadata.get("source_id", ""),
                                               spec.metadata.get("source_path", spec.path.name),
                                               spec.metadata.get("title", spec.path.stem))
    try:
        extraction = extract_text_pages(spec.path, ocr_cache_dir=ocr_cache_dir, verbose=verbose)
    except Exception as exc:
        stats.unreadable_files += 1
        stats.coverage_entries.append({
            "source_id": normalized_source_id,
            "source_path": spec.metadata.get("source_path", spec.path.name),
            "title": spec.metadata.get("title", spec.path.stem),
            "author": spec.metadata.get("author", ""),
            "topic": spec.metadata.get("topic", "books"),
            "language": spec.metadata.get("language", "unknown"),
            "extraction_method": "failed",
            "status": f"unreadable: {exc}",
            "record_count": 0,
            "page_count": 0,
            "ocr_used": False,
        })
        print(f"[WARN] Could not read {spec.path}: {exc}", file=sys.stderr)
        return
    pages = extraction.pages
    if not pages or sum(len(page) for page in pages) < 200:
        stats.empty_files += 1
        stats.coverage_entries.append({
            "source_id": normalized_source_id,
            "source_path": spec.metadata.get("source_path", spec.path.name),
            "title": spec.metadata.get("title", spec.path.stem),
            "author": spec.metadata.get("author", ""),
            "topic": spec.metadata.get("topic", "books"),
            "language": spec.metadata.get("language", "unknown"),
            "extraction_method": extraction.extraction_method,
            "status": "near_empty",
            "record_count": 0,
            "page_count": extraction.page_count,
            "ocr_used": extraction.ocr_used,
        })
        if verbose:
            print(f"[INFO] Skipping near-empty file: {spec.path}", file=sys.stderr)
        return
    chunks = chunk_pages(pages, chunk_size=chunk_size, overlap=overlap, min_chunk_chars=min_chunk_chars)
    if not chunks:
        stats.empty_files += 1
        stats.coverage_entries.append({
            "source_id": normalized_source_id,
            "source_path": spec.metadata.get("source_path", spec.path.name),
            "title": spec.metadata.get("title", spec.path.stem),
            "author": spec.metadata.get("author", ""),
            "topic": spec.metadata.get("topic", "books"),
            "language": spec.metadata.get("language", "unknown"),
            "extraction_method": extraction.extraction_method,
            "status": "no_chunks",
            "record_count": 0,
            "page_count": extraction.page_count,
            "ocr_used": extraction.ocr_used,
        })
        if verbose:
            print(f"[INFO] No usable chunks extracted from: {spec.path}", file=sys.stderr)
        return
    stats.files_used += 1
    if extraction.ocr_used:
        stats.ocr_used_files += 1
    topic = spec.metadata.get("topic", "books")
    source_id = normalized_source_id
    record_count_before = stats.records_written
    for chunk_index, chunk in enumerate(chunks, start=1):
        keywords = extract_keywords(chunk.text)
        instructions = instruction_variants(spec.metadata, keywords, chunk_index, chunk.page_start, chunk.page_end, variants_per_chunk)
        header = chunk_header(spec.metadata, chunk_index, chunk.page_start, chunk.page_end)
        output_text = f"{header}\n\n{chunk.text}".strip()
        for instruction in instructions:
            record = {
                "instruction": instruction,
                "output": output_text,
                "source_path": spec.metadata.get("source_path", spec.path.name),
                "collection": spec.metadata.get("collection", "books"),
                "topic": topic,
                "subtopic": spec.metadata.get("subtopic", ""),
                "author": spec.metadata.get("author", ""),
                "title": spec.metadata.get("title", spec.path.stem),
                "language": spec.metadata.get("language", "unknown"),
                "page_start": str(chunk.page_start),
                "page_end": str(chunk.page_end),
                "source_id": source_id,
                "source_type": "dataset",
                "extraction_method": extraction.extraction_method,
                "ocr_used": "true" if extraction.ocr_used else "false",
                "page_count": str(extraction.page_count),
            }
            line = json.dumps(record, ensure_ascii=False)
            encoded = (line + "\n").encode("utf-8")
            if not dry_run:
                handle.write(line + "\n")
            stats.records_written += 1
            stats.output_bytes += len(encoded)
            stats.per_topic[topic] += 1
    stats.coverage_entries.append({
        "source_id": source_id,
        "source_path": spec.metadata.get("source_path", spec.path.name),
        "title": spec.metadata.get("title", spec.path.stem),
        "author": spec.metadata.get("author", ""),
        "topic": topic,
        "language": spec.metadata.get("language", "unknown"),
        "extraction_method": extraction.extraction_method,
        "status": "ingested",
        "record_count": stats.records_written - record_count_before,
        "page_count": extraction.page_count,
        "ocr_used": extraction.ocr_used,
    })


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a Cognos JSONL dataset from a local book library.")
    parser.add_argument("--source-root", type=Path, default=default_source_root(), help="Root directory with local books. Default: ../Cognos_Storage/source_books")
    parser.add_argument("--manifest", type=Path, default=None, help="Optional JSON manifest mapping globs to metadata.")
    parser.add_argument("--write-example-manifest", type=Path, default=None, help="Write an example manifest with the requested subject areas and exit.")
    parser.add_argument("--output", type=Path, default=default_output_path(), help="Output JSONL path. Default: ../Cognos_Storage/data/training_data.jsonl")
    parser.add_argument("--coverage-report", type=Path, default=default_coverage_report_path(), help="Coverage report JSON path. Default: ../Cognos_Storage/data/dataset_coverage.json")
    parser.add_argument("--ocr-cache-dir", type=Path, default=default_ocr_cache_dir(), help="Cache dir for OCR outputs. Default: ../Cognos_Storage/data/ocr_cache")
    parser.add_argument("--append", action="store_true", help="Append to an existing dataset instead of replacing it.")
    parser.add_argument("--target-size-mb", type=int, default=DEFAULT_TARGET_SIZE_MB, help="Warn if the resulting dataset is smaller than this size.")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE, help="Target chunk size in characters.")
    parser.add_argument("--chunk-overlap", type=int, default=DEFAULT_CHUNK_OVERLAP, help="Approximate overlap between adjacent chunks in characters.")
    parser.add_argument("--min-chunk-chars", type=int, default=DEFAULT_MIN_CHUNK_CHARS, help="Minimum chunk size after cleaning.")
    parser.add_argument("--variants-per-chunk", type=int, default=DEFAULT_VARIANTS_PER_CHUNK, choices=[1, 2, 3], help="How many prompt variants to emit for each chunk.")
    parser.add_argument("--max-files", type=int, default=0, help="Optional cap on processed files for trial runs.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect and count records without writing output.")
    parser.add_argument("--verbose", action="store_true", help="Print progress details.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.write_example_manifest is not None:
        write_example_manifest(args.write_example_manifest)
        print(f"Example manifest written to: {args.write_example_manifest}")
        return 0

    source_root = args.source_root.expanduser().resolve()
    output_path = args.output.expanduser().resolve()
    coverage_report_path = args.coverage_report.expanduser().resolve() if args.coverage_report else None
    ocr_cache_dir = args.ocr_cache_dir.expanduser().resolve() if args.ocr_cache_dir else None

    if args.manifest is not None:
        manifest_path = args.manifest.expanduser().resolve()
        if not manifest_path.exists():
            print(f"Manifest not found: {manifest_path}", file=sys.stderr)
            return 2
        specs = load_manifest_entries(manifest_path, source_root if source_root.exists() else None)
    else:
        if not source_root.exists():
            print(f"Source root not found: {source_root}\nCreate it and place local/public-domain books there, or use --manifest/--source-root.", file=sys.stderr)
            return 2
        specs = walk_source_root(source_root, max_files=max(0, args.max_files))

    if args.max_files > 0 and len(specs) > args.max_files:
        specs = specs[: args.max_files]
    if not specs:
        print("No supported source files were found.", file=sys.stderr)
        return 1

    ensure_parent_dir(output_path)
    mode = "a" if args.append and not args.dry_run else "w"
    existing_size = output_path.stat().st_size if output_path.exists() and args.append else 0
    stats = BuildStats(output_bytes=existing_size)

    if args.dry_run:
        import io
        handle_cm = io.StringIO()
    else:
        handle_cm = open(output_path, mode, encoding="utf-8", newline="")

    with handle_cm as handle:
        for spec in specs:
            if args.verbose:
                print(f"[INFO] Processing {spec.path}", file=sys.stderr)
            emit_records_for_source(spec,
                                    handle,
                                    stats,
                                    max(600, args.chunk_size),
                                    max(0, args.chunk_overlap),
                                    max(120, args.min_chunk_chars),
                                    args.variants_per_chunk,
                                    args.dry_run,
                                    args.verbose,
                                    ocr_cache_dir=ocr_cache_dir)

    final_size = stats.output_bytes
    target_bytes = args.target_size_mb * 1024 * 1024

    print(f"Sources seen:      {stats.files_seen}")
    print(f"Sources used:      {stats.files_used}")
    print(f"Unreadable files:  {stats.unreadable_files}")
    print(f"Near-empty files:  {stats.empty_files}")
    print(f"OCR-used files:    {stats.ocr_used_files}")
    print(f"Records written:   {stats.records_written}")
    print(f"Dataset size:      {final_size / (1024 * 1024):.2f} MiB")
    if not args.dry_run:
        print(f"Output path:       {output_path}")
    if coverage_report_path is not None:
        coverage_report_path.parent.mkdir(parents=True, exist_ok=True)
        coverage_report_path.write_text(
            json.dumps(
                {
                    "files_seen": stats.files_seen,
                    "files_used": stats.files_used,
                    "unreadable_files": stats.unreadable_files,
                    "near_empty_files": stats.empty_files,
                    "ocr_used_files": stats.ocr_used_files,
                    "records_written": stats.records_written,
                    "dataset_size_bytes": final_size,
                    "sources": stats.coverage_entries,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"Coverage report:   {coverage_report_path}")
    if stats.per_topic:
        print("Topic distribution:")
        for topic, count in sorted(stats.per_topic.items(), key=lambda item: (-item[1], item[0])):
            print(f"  - {topic}: {count}")
    if final_size < target_bytes:
        print(f"[WARN] Dataset is smaller than the requested target of {args.target_size_mb} MiB. Add more local books or increase source coverage.", file=sys.stderr)
        return 0 if stats.records_written > 0 else 3
    print("Target size reached or exceeded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
