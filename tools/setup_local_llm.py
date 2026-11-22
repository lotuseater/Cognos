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


def resolve_hf_cli() -> Optional[Path]:
    candidate = Path(sys.executable).with_name("hf")
    if candidate.exists():
        return candidate
    resolved = shutil.which("hf")
    if resolved:
        return Path(resolved)
    return None


def download_matching_gguf(repo_id: str, quant: str, target_dir: Path, dry_run: bool) -> None:
    pattern = f"*{quant.lower()}*.gguf"
    if dry_run:
        # Planning must work before the downloader is installed or storage exists.
        print("[setup-local-llm] would download a matching runtime model")
        print(f"  repo={repo_id} include={pattern} local_dir={target_dir}")
        return
    hf_cli = resolve_hf_cli()
    if hf_cli is not None:
        command = [
            str(hf_cli),
            "download",
            repo_id,
            "--include",
            pattern,
            "--local-dir",
            str(target_dir),
            "--quiet",
        ]
        print("[setup-local-llm] downloading baseline runtime model")
        print("  " + " ".join(command))
        result = subprocess.run(command, check=False)
        if result.returncode != 0:
            raise SystemExit(f"Download failed with exit code {result.returncode}")
        return

    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise SystemExit(
            "Neither the `hf` CLI nor huggingface_hub is available. "
            "Install huggingface_hub in this Python environment or ensure `hf` is on PATH."
        ) from exc

    print("[setup-local-llm] downloading baseline runtime model via huggingface_hub")
    print(f"  repo={repo_id} include={pattern} local_dir={target_dir}")
    snapshot_download(
        repo_id=repo_id,
        allow_patterns=[pattern],
        local_dir=str(target_dir),
        local_dir_use_symlinks=False,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download and activate a baseline GGUF model for Cognos.")
    parser.add_argument("--storage-root", type=Path, default=default_storage_root(), help="Path to Cognos_Storage")
    parser.add_argument("--model-repo", type=str, default="Qwen/Qwen2.5-3B-Instruct-GGUF", help="Hugging Face GGUF repo id")
    parser.add_argument("--quant", type=str, default="Q4_K_M", help="Quantization suffix to download and activate")
    parser.add_argument("--dry-run", action="store_true", help="Show download and activation plans without writing files or downloading")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    storage_root = args.storage_root.expanduser().resolve()
    gguf_dir = storage_root / "models" / "gguf"
    runtime_name = normalize_runtime_name(args.model_repo)
    model_path = find_matching_gguf(gguf_dir, runtime_name, args.quant)
    pointer = gguf_dir / "active_model.txt"

    if args.dry_run:
        if model_path is None:
            download_matching_gguf(args.model_repo, args.quant, gguf_dir, True)
            print(f"[setup-local-llm] would activate a matching {runtime_name} {args.quant} GGUF after download")
        else:
            print(f"[setup-local-llm] would activate existing model: {model_path}")
        print(f"[setup-local-llm] would write pointer file: {pointer}")
        return 0

    gguf_dir.mkdir(parents=True, exist_ok=True)
    if model_path is None:
        download_matching_gguf(args.model_repo, args.quant, gguf_dir, False)
        model_path = find_matching_gguf(gguf_dir, runtime_name, args.quant)

    if model_path is None:
        raise SystemExit("No matching GGUF file was found after download")

    pointer.write_text(model_path.name + "\n", encoding="utf-8")

    print(f"[setup-local-llm] active model: {model_path}")
    print(f"[setup-local-llm] pointer file: {pointer}")
    if shutil.which("llama-cli") is None:
        print("[setup-local-llm] warning: llama-cli is not on PATH yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
