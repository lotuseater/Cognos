#!/usr/bin/env python3
"""
Train a Cognos local adapter on Apple Silicon with MLX, then export a GGUF runtime model.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def default_storage_root() -> Path:
    return (repo_root() / ".." / "Cognos_Storage").resolve()


def slugify_model_id(model_id: str) -> str:
    return model_id.replace("/", "_").replace(" ", "_").replace(":", "_")


def normalize_runtime_name(model_id: str) -> str:
    tail = model_id.split("/")[-1]
    return tail.replace("_GGUF", "").replace("-GGUF", "")


def command_exists(path: Path) -> bool:
    return path.exists() and path.is_file()


def run_step(label: str, command: List[str], dry_run: bool) -> None:
    print(f"[adapter-train] {label}")
    print("  " + " ".join(command))
    if dry_run:
        return
    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        raise SystemExit(f"{label} failed with exit code {result.returncode}")


def find_matching_gguf(directory: Path, runtime_name: str, runtime_quant: str) -> Optional[Path]:
    quant_lower = runtime_quant.lower()
    for candidate in sorted(directory.glob("*.gguf")):
        name = candidate.name.lower()
        if runtime_name.lower() in name and quant_lower in name:
            return candidate
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train and export a Cognos local adapter with MLX.")
    parser.add_argument("--storage-root", type=Path, default=default_storage_root(), help="Path to Cognos_Storage")
    parser.add_argument("--base-model-id", type=str, default="Qwen/Qwen2.5-3B-Instruct", help="HF model id for MLX conversion and LoRA training")
    parser.add_argument("--runtime-model-repo", type=str, default="Qwen/Qwen2.5-3B-Instruct-GGUF", help="HF repo with runtime GGUF files")
    parser.add_argument("--runtime-quant", type=str, default="Q4_K_M", help="Runtime GGUF quantization to download/export")
    parser.add_argument("--output-dir", type=Path, default=None, help="Adapter output directory")
    parser.add_argument("--sft-output", type=Path, default=None, help="Combined SFT JSONL output path")
    parser.add_argument("--iters", type=int, default=120, help="LoRA training iterations")
    parser.add_argument("--batch-size", type=int, default=1, help="LoRA batch size")
    parser.add_argument("--max-seq-length", type=int, default=2048, help="LoRA max sequence length")
    parser.add_argument("--dry-run", action="store_true", help="Print the steps without mutating artifacts")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    storage_root = args.storage_root.expanduser().resolve()
    models_dir = storage_root / "models"
    data_dir = storage_root / "data"
    gguf_dir = models_dir / "gguf"
    base_dir = models_dir / "base"
    adapters_dir = models_dir / "adapters"
    split_dir = data_dir / "sft_dataset"

    gguf_dir.mkdir(parents=True, exist_ok=True)
    base_dir.mkdir(parents=True, exist_ok=True)
    adapters_dir.mkdir(parents=True, exist_ok=True)
    split_dir.mkdir(parents=True, exist_ok=True)

    output_dir = (args.output_dir.expanduser().resolve() if args.output_dir else
                  adapters_dir / "qwen2_5_3b_instruct_cognos")
    output_dir.mkdir(parents=True, exist_ok=True)
    sft_output = (args.sft_output.expanduser().resolve() if args.sft_output else
                  data_dir / "training_data_sft.jsonl")

    python_bin = Path(sys.executable)
    hf_cli = python_bin.with_name("hf")
    builder = repo_root() / "tools" / "build_sft_dataset.py"
    quantize = shutil.which("llama-quantize")

    if not command_exists(hf_cli):
        raise SystemExit(f"hf CLI not found next to {python_bin}")
    if quantize is None and not args.dry_run:
        raise SystemExit("llama-quantize is required on PATH")

    base_model_name = normalize_runtime_name(args.base_model_id)
    base_model_dir = base_dir / f"{slugify_model_id(base_model_name)}_mlx_q4"
    fused_dir = output_dir / "fused"
    fused_f16 = output_dir / f"{base_model_name}-Cognos-F16.gguf"
    runtime_output = gguf_dir / f"{base_model_name}-Cognos-{args.runtime_quant.upper()}.gguf"
    runtime_pointer = gguf_dir / "active_model.txt"
    runtime_baseline = find_matching_gguf(gguf_dir, base_model_name, args.runtime_quant)

    run_step(
        "build SFT dataset",
        [
            str(python_bin),
            str(builder),
            "--corpus-db",
            str(data_dir / "corpus.sqlite"),
            "--mission-traces",
            str(data_dir / "mission_traces.jsonl"),
            "--output",
            str(sft_output),
            "--split-dir",
            str(split_dir),
        ],
        args.dry_run,
    )

    if runtime_baseline is None:
        run_step(
            "download baseline runtime GGUF",
            [
                str(hf_cli),
                "download",
                args.runtime_model_repo,
                "--include",
                f"*{args.runtime_quant.lower()}*.gguf",
                "--local-dir",
                str(gguf_dir),
                "--quiet",
            ],
            args.dry_run,
        )
        runtime_baseline = find_matching_gguf(gguf_dir, base_model_name, args.runtime_quant)

    if not base_model_dir.exists() or not any(base_model_dir.iterdir()):
        run_step(
            "convert base model to MLX",
            [
                str(python_bin),
                "-m",
                "mlx_lm",
                "convert",
                "--hf-path",
                args.base_model_id,
                "--mlx-path",
                str(base_model_dir),
                "--quantize",
                "--q-bits",
                "4",
            ],
            args.dry_run,
        )

    run_step(
        "train LoRA adapter",
        [
            str(python_bin),
            "-m",
            "mlx_lm",
            "lora",
            "--model",
            str(base_model_dir),
            "--train",
            "--data",
            str(split_dir),
            "--fine-tune-type",
            "lora",
            "--mask-prompt",
            "--adapter-path",
            str(output_dir),
            "--iters",
            str(args.iters),
            "--batch-size",
            str(args.batch_size),
            "--max-seq-length",
            str(args.max_seq_length),
            "--steps-per-report",
            "10",
            "--steps-per-eval",
            "60",
            "--save-every",
            "60",
        ],
        args.dry_run,
    )

    run_step(
        "fuse adapter and export GGUF",
        [
            str(python_bin),
            "-m",
            "mlx_lm",
            "fuse",
            "--model",
            str(base_model_dir),
            "--adapter-path",
            str(output_dir),
            "--save-path",
            str(fused_dir),
            "--export-gguf",
            "--gguf-path",
            str(fused_f16),
        ],
        args.dry_run,
    )

    run_step(
        "quantize fused GGUF for runtime",
        [
            str(quantize or "llama-quantize"),
            str(fused_f16),
            str(runtime_output),
            args.runtime_quant.upper(),
        ],
        args.dry_run,
    )

    if not args.dry_run:
        runtime_pointer.write_text(runtime_output.name + "\n", encoding="utf-8")
        manifest = {
            "base_model_id": args.base_model_id,
            "runtime_model_id": base_model_name,
            "runtime_quantization": args.runtime_quant.upper(),
            "baseline_runtime_model": str(runtime_baseline) if runtime_baseline else "",
            "fused_runtime_model": str(runtime_output),
            "base_model_dir": str(base_model_dir),
            "sft_dataset": str(sft_output),
            "sft_split_dir": str(split_dir),
            "training_backend": "mlx-lm",
            "adapter_format": "mlx-lora",
        }
        (output_dir / "adapter_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    print(f"[adapter-train] runtime model target: {runtime_output}")
    print(f"[adapter-train] active runtime pointer: {runtime_pointer}")
    print(f"[adapter-train] adapter directory: {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
