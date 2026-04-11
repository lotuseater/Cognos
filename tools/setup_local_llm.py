#!/usr/bin/env python3
"""
Download and activate a baseline local GGUF model for Cognos.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def default_storage_root() -> Path:
    return (repo_root() / ".." / "Cognos_Storage").resolve()


def normalize_runtime_name(repo_id: str) -> str:
    tail = repo_id.split("/")[-1]
    return tail.replace("_GGUF", "").replace("-GGUF", "")


def find_matching_gguf(directory: Path, runtime_name: str, runtime_quant: str) -> Optional[Path]:
    quant_lower = runtime_quant.lower()
    for candidate in sorted(directory.glob("*.gguf")):
        name = candidate.name.lower()
        if runtime_name.lower() in name and quant_lower in name:
            return candidate
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download and activate a baseline GGUF model for Cognos.")
    parser.add_argument("--storage-root", type=Path, default=default_storage_root(), help="Path to Cognos_Storage")
    parser.add_argument("--model-repo", type=str, default="Qwen/Qwen2.5-3B-Instruct-GGUF", help="Hugging Face GGUF repo id")
    parser.add_argument("--quant", type=str, default="Q4_K_M", help="Quantization suffix to download and activate")
    parser.add_argument("--dry-run", action="store_true", help="Print the download command without executing it")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    storage_root = args.storage_root.expanduser().resolve()
    gguf_dir = storage_root / "models" / "gguf"
    gguf_dir.mkdir(parents=True, exist_ok=True)

    runtime_name = normalize_runtime_name(args.model_repo)
    hf_cli = Path(sys.executable).with_name("hf")
    if not hf_cli.exists():
        resolved = shutil.which("hf")
        if resolved:
            hf_cli = Path(resolved)
    if not hf_cli.exists():
        raise SystemExit("hf CLI not found. Install huggingface_hub in the Python environment or ensure `hf` is on PATH.")

    model_path = find_matching_gguf(gguf_dir, runtime_name, args.quant)
    if model_path is None:
        command = [
            str(hf_cli),
            "download",
            args.model_repo,
            "--include",
            f"*{args.quant.lower()}*.gguf",
            "--local-dir",
            str(gguf_dir),
            "--quiet",
        ]
        print("[setup-local-llm] downloading baseline runtime model")
        print("  " + " ".join(command))
        if not args.dry_run:
            result = subprocess.run(command, check=False)
            if result.returncode != 0:
                raise SystemExit(f"Download failed with exit code {result.returncode}")
        model_path = find_matching_gguf(gguf_dir, runtime_name, args.quant)

    if model_path is None:
        raise SystemExit("No matching GGUF file was found after download")

    pointer = gguf_dir / "active_model.txt"
    if not args.dry_run:
        pointer.write_text(model_path.name + "\n", encoding="utf-8")

    print(f"[setup-local-llm] active model: {model_path}")
    print(f"[setup-local-llm] pointer file: {pointer}")
    if shutil.which("llama-cli") is None:
        print("[setup-local-llm] warning: llama-cli is not on PATH yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
