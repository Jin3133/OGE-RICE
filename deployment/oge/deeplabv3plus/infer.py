"""Inference entry point for the OGE seed-model image.

The executable accepts a georeferenced RGB raster (or an ordinary RGB image),
runs overlap-tile inference, and writes a uint8 binary GeoTIFF or PNG mask.
It deliberately has no dependency on the business backend.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np
import rasterio
import segmentation_models_pytorch as smp
import torch
from PIL import Image


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--model",
        type=Path,
        default=Path(os.getenv("OGE_MODEL_PATH", "/opt/model/model-inference.pt")),
    )
    parser.add_argument("--threshold", type=float, default=0.60)
    # OGE CPU third-party operators have a comparatively short execution
    # window.  A 256 px tile keeps DeepLabV3+ inference within that window for
    # small management-unit chips while retaining 25% overlap blending.
    parser.add_argument("--tile-size", "--tile_size", dest="tile_size", type=int, default=256)
    parser.add_argument("--overlap", type=int, default=64)
    parser.add_argument("--batch-size", "--batch_size", dest="batch_size", type=int, default=1)
    parser.add_argument("--metadata-output", type=Path)
    return parser.parse_args()


def positions(length: int, tile_size: int, stride: int) -> list[int]:
    if length <= tile_size:
        return [0]
    values = list(range(0, length - tile_size + 1, stride))
    if values[-1] != length - tile_size:
        values.append(length - tile_size)
    return values


def blending_weights(tile_size: int) -> np.ndarray:
    axis = np.hanning(tile_size).astype(np.float32)
    return np.maximum(np.outer(axis, axis), 0.05).astype(np.float32)


def load_rgb(path: Path) -> tuple[np.ndarray, dict | None]:
    try:
        with rasterio.open(path) as source:
            if source.count < 3:
                raise ValueError("input raster must contain at least three bands")
            rgb = np.moveaxis(source.read([1, 2, 3]), 0, -1)
            profile = source.profile.copy()
    except rasterio.errors.RasterioIOError:
        rgb = np.asarray(Image.open(path).convert("RGB"))
        profile = None
    if rgb.dtype != np.uint8:
        finite = np.isfinite(rgb)
        if not finite.any():
            raise ValueError("input image contains no finite values")
        low, high = np.percentile(rgb[finite], [2, 98])
        if high <= low:
            raise ValueError("input image has no usable radiometric range")
        rgb = np.clip((rgb - low) / (high - low) * 255, 0, 255).astype(np.uint8)
    return rgb, profile


def load_model(path: Path, device: torch.device) -> tuple[torch.nn.Module, dict]:
    artifact = torch.load(path, map_location=device, weights_only=False)
    configuration = artifact["configuration"]
    model = smp.DeepLabV3Plus(
        encoder_name=configuration["model"]["encoder"],
        encoder_weights=None,
        in_channels=3,
        classes=1,
    ).to(device)
    model.load_state_dict(artifact["model"])
    model.eval()
    return model, artifact


def write_mask(path: Path, mask: np.ndarray, profile: dict | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if profile is None or path.suffix.lower() == ".png":
        Image.fromarray(mask * 255).save(path)
        return
    output_profile = profile.copy()
    # Source block sizes are not necessarily valid for a new single-band TIFF.
    output_profile.pop("blockxsize", None)
    output_profile.pop("blockysize", None)
    output_profile.update(
        driver="GTiff",
        count=1,
        dtype="uint8",
        nodata=None,
        compress="deflate",
        tiled=False,
    )
    with rasterio.open(path, "w", **output_profile) as destination:
        destination.write(mask, 1)


def main() -> None:
    args = parse_args()
    if not 0 < args.threshold < 1:
        raise ValueError("threshold must be between zero and one")
    if args.overlap < 0 or args.overlap >= args.tile_size:
        raise ValueError("overlap must be non-negative and smaller than tile size")

    rgb, profile = load_rgb(args.input)
    valid = np.any(rgb != 0, axis=2)
    if not valid.any():
        raise ValueError("input image contains no valid RGB pixels")
    scene_mean = rgb[valid].mean(axis=0).astype(np.float32)
    scene_std = np.maximum(rgb[valid].std(axis=0), 1.0).astype(np.float32)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, artifact = load_model(args.model, device)
    stride = args.tile_size - args.overlap
    windows = [
        (row, column)
        for row in positions(rgb.shape[0], args.tile_size, stride)
        for column in positions(rgb.shape[1], args.tile_size, stride)
        if valid[row : row + args.tile_size, column : column + args.tile_size].any()
    ]
    probability_sum = np.zeros(valid.shape, dtype=np.float32)
    weight_sum = np.zeros(valid.shape, dtype=np.float32)
    weights = blending_weights(args.tile_size)

    for offset in range(0, len(windows), args.batch_size):
        batch_windows = windows[offset : offset + args.batch_size]
        tensors = []
        shapes = []
        for row, column in batch_windows:
            tile = rgb[row : row + args.tile_size, column : column + args.tile_size]
            tile_valid = valid[row : row + args.tile_size, column : column + args.tile_size]
            height, width = tile.shape[:2]
            normalized = np.zeros((args.tile_size, args.tile_size, 3), dtype=np.float32)
            normalized[:height, :width] = (tile.astype(np.float32) - scene_mean) / scene_std
            padded_valid = np.zeros((args.tile_size, args.tile_size), dtype=bool)
            padded_valid[:height, :width] = tile_valid
            normalized[~padded_valid] = 0
            tensors.append(np.moveaxis(normalized, -1, 0))
            shapes.append((height, width))
        tensor = torch.from_numpy(np.stack(tensors)).to(device)
        with torch.inference_mode():
            probabilities = torch.sigmoid(model(tensor)).cpu().numpy()[:, 0]
        for (row, column), probability, (height, width) in zip(
            batch_windows, probabilities, shapes, strict=True
        ):
            window_weight = weights[:height, :width]
            probability_sum[row : row + height, column : column + width] += (
                probability[:height, :width] * window_weight
            )
            weight_sum[row : row + height, column : column + width] += window_weight

    covered = weight_sum > 0
    probability = np.zeros(valid.shape, dtype=np.float32)
    probability[covered] = probability_sum[covered] / weight_sum[covered]
    mask = ((probability >= args.threshold) & valid).astype(np.uint8)
    write_mask(args.output, mask, profile)

    metadata = {
        "input": str(args.input),
        "output": str(args.output),
        "model": str(args.model),
        "model_source": artifact.get("source", {}),
        "device": str(device),
        "threshold": args.threshold,
        "tile_size": args.tile_size,
        "overlap": args.overlap,
        "valid_fraction": round(float(valid.mean()), 6),
        "predicted_fraction_valid": round(float(mask[valid].mean()), 6),
        "normalization": "per-scene RGB mean/std over nonzero pixels",
    }
    if args.metadata_output is not None:
        args.metadata_output.parent.mkdir(parents=True, exist_ok=True)
        args.metadata_output.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(metadata, ensure_ascii=False))


if __name__ == "__main__":
    main()
