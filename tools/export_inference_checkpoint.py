"""Export a training checkpoint as a smaller inference-only artifact."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import torch


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    args = parse_args()
    checkpoint = torch.load(args.checkpoint, map_location="cpu", weights_only=False)
    if "model" not in checkpoint or "configuration" not in checkpoint:
        raise ValueError("checkpoint must contain model and configuration")

    artifact = {
        "format_version": 1,
        "model": checkpoint["model"],
        "configuration": checkpoint["configuration"],
        "source": {
            "checkpoint_name": args.checkpoint.name,
            "checkpoint_sha256": sha256(args.checkpoint),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    torch.save(artifact, args.output)
    manifest = {
        "artifact": str(args.output),
        "sha256": sha256(args.output),
        "bytes": args.output.stat().st_size,
        "source": artifact["source"],
        "excluded_training_state": ["optimizer", "scheduler", "epoch", "history"],
    }
    manifest_path = args.output.with_suffix(args.output.suffix + ".json")
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
