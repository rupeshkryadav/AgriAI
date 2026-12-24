"""Small, deterministic image features shared by disease training and inference."""

from __future__ import annotations

import numpy as np
from PIL import Image

FEATURE_VERSION = "rgb-grid-hist-hog-v1"
IMAGE_SIZE = (32, 32)


def image_features(image: Image.Image) -> np.ndarray:
    """Return a compact RGB, colour-histogram and gradient descriptor."""
    rgb = np.asarray(image.convert("RGB").resize(IMAGE_SIZE, Image.Resampling.BILINEAR), dtype=np.float32) / 255.0

    # Four-by-four spatial colour means retain coarse lesion and leaf layout.
    grid = rgb.reshape(4, 8, 4, 8, 3).mean(axis=(1, 3)).reshape(-1)

    # Global per-channel histograms retain colour distribution across lighting.
    histograms = [np.histogram(rgb[:, :, channel], bins=16, range=(0.0, 1.0), density=True)[0] for channel in range(3)]

    gray = rgb @ np.asarray([0.299, 0.587, 0.114], dtype=np.float32)
    gy, gx = np.gradient(gray)
    magnitude = np.sqrt(gx * gx + gy * gy)
    angle = np.mod(np.arctan2(gy, gx), np.pi)
    bins = np.minimum((angle * (8.0 / np.pi)).astype(np.int32), 7)
    hog = []
    for row in range(4):
        for col in range(4):
            block_bins = bins[row * 8:(row + 1) * 8, col * 8:(col + 1) * 8]
            block_magnitude = magnitude[row * 8:(row + 1) * 8, col * 8:(col + 1) * 8]
            histogram = np.bincount(block_bins.ravel(), weights=block_magnitude.ravel(), minlength=8).astype(np.float32)
            norm = float(np.linalg.norm(histogram))
            hog.extend(histogram / norm if norm else histogram)

    features = np.concatenate([grid, *histograms, np.asarray(hog, dtype=np.float32)]).astype(np.float32)
    if features.shape != (224,) or not np.isfinite(features).all():
        raise ValueError("Image feature extraction produced invalid values.")
    return features
