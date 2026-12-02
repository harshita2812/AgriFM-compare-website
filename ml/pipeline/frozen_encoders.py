"""Frozen pretrained encoders used for the AgriFieldNet linear-probe comparison.

Every encoder loads a checkpoint pinned in ``assets.lock.json``, verifies its SHA-256 at
runtime, and loads weights with strict key/shape matching. If any of these steps fails the
encoder raises; the caller records the model as BLOCKED with the exact error. No encoder ever
falls back to random weights.

Input conventions (documented per model, recorded in every report):

* AgriFieldNet source bands are 8-bit rescaled Sentinel-2 values (uint8), not surface
  reflectance. The published reflectance normalisation of each checkpoint therefore cannot be
  applied verbatim. Instead every band is standardised with label-free dataset statistics
  (``band_mean``/``band_std``) so each encoder receives zero-mean, unit-variance inputs, which
  is the distribution its own normalisation produces on its pretraining data. The radiometric
  mapping between AgriFieldNet DN and the pretraining reflectance is NOT verified.
* ResNet-50 (timm ``resnet50.a1_in1k``): RGB = (B04, B03, B02). Standardised bands are fed to
  the network as its ImageNet-normalised input (zero mean, unit variance per channel). Features: ``layer3`` output
  (1024 channels, stride 16 → 16×16 grid for a 256×256 tile).
* Prithvi-EO-2.0-300M: HLS bands (B02, B03, B04, B05=NIR-narrow, B06=SWIR1, B07=SWIR2) mapped to
  Sentinel-2 (B02, B03, B04, B8A, B11, B12). Single time step (T=1). Tile resized 256→224
  bilinearly. Features: final encoder LayerNorm output for the 14×14 patch tokens (1024 dims).
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

ROOT = Path(__file__).resolve().parents[2]


class EncoderBlocked(RuntimeError):
    """Raised when a checkpoint cannot be verified or loaded faithfully."""


def lock_record(asset_id: str) -> dict[str, Any]:
    lock = json.loads((ROOT / "assets.lock.json").read_text(encoding="utf-8"))
    for item in lock.get("assets", []):
        if item.get("id") == asset_id:
            return item
    raise EncoderBlocked(f"No pinned record for {asset_id} in assets.lock.json.")


def verify_checkpoint(asset_root: Path, asset_id: str) -> tuple[Path, dict[str, Any]]:
    record = lock_record(asset_id)
    path = (asset_root / record["target"]).resolve()
    if not path.is_file():
        raise EncoderBlocked(f"Checkpoint file not found: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    observed = digest.hexdigest()
    if observed.lower() != str(record.get("sha256", "")).lower():
        raise EncoderBlocked(f"SHA-256 mismatch for {asset_id}: expected {record.get('sha256')}, observed {observed}")
    return path, {
        "asset_id": asset_id,
        "path": str(path),
        "sha256": observed,
        "sha256_verified_at_runtime": True,
        "revision": record.get("revision"),
        "url": record.get("url"),
        "license": record.get("license"),
    }


# --------------------------------------------------------------------------- ResNet-50


class ResNet50Layer3(nn.Module):
    model_id = "resnet50-a1-in1k"
    display_name = "ResNet-50 (ImageNet a1_in1k, frozen)"
    feature_dim = 1024
    bands = ("B04", "B03", "B02")
    grid = 16

    def __init__(self, asset_root: Path) -> None:
        super().__init__()
        from safetensors.torch import load_file
        from torchvision.models import resnet50

        path, self.checkpoint = verify_checkpoint(asset_root, self.model_id)
        net = resnet50(weights=None)
        state = load_file(str(path))
        try:
            net.load_state_dict(state, strict=True)
        except RuntimeError as error:
            raise EncoderBlocked(f"ResNet-50 strict load failed: {error}") from error
        self.checkpoint["keys_loaded"] = len(state)
        self.body = nn.Sequential(net.conv1, net.bn1, net.relu, net.maxpool, net.layer1, net.layer2, net.layer3)
        self.eval()

    def preprocessing(self) -> dict[str, Any]:
        return {
            "bands": list(self.bands),
            "input_size": [256, 256],
            "normalisation": "dataset band z-score fed directly as the ImageNet-normalised input (zero mean, unit variance per channel)",
            "feature_layer": "layer3 (stride 16)",
            "feature_grid": [16, 16],
            "pixel_to_feature": "nearest feature cell: (row//16, col//16)",
        }

    @torch.no_grad()
    def forward(self, standardised: torch.Tensor) -> torch.Tensor:
        # ``standardised`` is already zero-mean/unit-variance per band, which is exactly the
        # ImageNet-normalised input space, so it is fed directly to the network.
        return self.body(standardised)

    def pixel_cells(self, rows: np.ndarray, cols: np.ndarray, height: int, width: int) -> tuple[np.ndarray, np.ndarray]:
        return np.minimum(rows * self.grid // height, self.grid - 1), np.minimum(cols * self.grid // width, self.grid - 1)


# --------------------------------------------------------------------------- Prithvi


class _Attention(nn.Module):
    def __init__(self, dim: int, heads: int) -> None:
        super().__init__()
        self.heads = heads
        self.qkv = nn.Linear(dim, dim * 3, bias=True)
        self.proj = nn.Linear(dim, dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        b, n, c = x.shape
        qkv = self.qkv(x).reshape(b, n, 3, self.heads, c // self.heads).permute(2, 0, 3, 1, 4)
        x = F.scaled_dot_product_attention(qkv[0], qkv[1], qkv[2])
        return self.proj(x.transpose(1, 2).reshape(b, n, c))


class _Mlp(nn.Module):
    def __init__(self, dim: int, hidden: int) -> None:
        super().__init__()
        self.fc1 = nn.Linear(dim, hidden)
        self.act = nn.GELU()
        self.fc2 = nn.Linear(hidden, dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc2(self.act(self.fc1(x)))


class _Block(nn.Module):
    """timm-compatible pre-norm transformer block (parameter names match the checkpoint)."""

    def __init__(self, dim: int, heads: int, mlp_ratio: float) -> None:
        super().__init__()
        self.norm1 = nn.LayerNorm(dim, eps=1e-6)
        self.attn = _Attention(dim, heads)
        self.norm2 = nn.LayerNorm(dim, eps=1e-6)
        self.mlp = _Mlp(dim, int(dim * mlp_ratio))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x + self.attn(self.norm1(x))
        return x + self.mlp(self.norm2(x))


class _PatchEmbed(nn.Module):
    def __init__(self, in_chans: int, dim: int) -> None:
        super().__init__()
        self.proj = nn.Conv3d(in_chans, dim, kernel_size=(1, 16, 16), stride=(1, 16, 16))


class PrithviEncoder(nn.Module):
    model_id = "prithvi-300m"
    display_name = "Prithvi-EO-2.0-300M (frozen encoder)"
    feature_dim = 1024
    bands = ("B02", "B03", "B04", "B8A", "B11", "B12")
    grid = 14

    def __init__(self, asset_root: Path) -> None:
        super().__init__()
        path, self.checkpoint = verify_checkpoint(asset_root, self.model_id)
        dim, depth, heads = 1024, 24, 16
        self.patch_embed = _PatchEmbed(6, dim)
        self.cls_token = nn.Parameter(torch.zeros(1, 1, dim))
        self.pos_embed = nn.Parameter(torch.zeros(1, 1 + 4 * 14 * 14, dim), requires_grad=False)
        self.blocks = nn.ModuleList([_Block(dim, heads, 4.0) for _ in range(depth)])
        self.norm = nn.LayerNorm(dim, eps=1e-6)
        # mmap keeps the 1.3 GB checkpoint out of resident memory; decoder weights are ignored.
        full = torch.load(str(path), map_location="cpu", weights_only=True, mmap=True)
        encoder_state = {key[len("encoder."):]: value for key, value in full.items() if key.startswith("encoder.")}
        try:
            self.load_state_dict(encoder_state, strict=True)
        except RuntimeError as error:
            raise EncoderBlocked(f"Prithvi encoder strict load failed: {error}") from error
        self.checkpoint["keys_loaded"] = len(encoder_state)
        self.checkpoint["decoder_keys_ignored"] = sum(1 for key in full if key.startswith("decoder."))
        del full
        self.eval()

    def preprocessing(self) -> dict[str, Any]:
        return {
            "bands": list(self.bands),
            "band_mapping": "HLS B02,B03,B04,B05(NIR-narrow),B06(SWIR1),B07(SWIR2) -> Sentinel-2 B02,B03,B04,B8A,B11,B12",
            "temporal_frames": 1,
            "temporal_pos_embed": "first time step of the pinned 4-frame 3-D sin-cos embedding",
            "input_size": [224, 224],
            "resize": "bilinear 256->224",
            "normalisation": "dataset band z-score (AgriFieldNet is uint8 DN; published HLS reflectance mean/std not applicable)",
            "published_normalisation_not_used": {
                "mean": [1087.0, 1342.0, 1433.0, 2734.0, 1958.0, 1363.0],
                "std": [2248.0, 2179.0, 2178.0, 1850.0, 1242.0, 1049.0],
                "source": "Prithvi-EO-2.0-300M config.json at the pinned revision",
            },
            "feature_layer": "final encoder LayerNorm, patch tokens (CLS dropped)",
            "feature_grid": [14, 14],
            "pixel_to_feature": "nearest token: (row*14//256, col*14//256)",
        }

    @torch.no_grad()
    def forward(self, standardised: torch.Tensor) -> torch.Tensor:
        x = F.interpolate(standardised, size=(224, 224), mode="bilinear", align_corners=False)
        x = self.patch_embed.proj(x.unsqueeze(2))  # B, D, 1, 14, 14
        b, d = x.shape[:2]
        x = x.flatten(2).transpose(1, 2)  # B, 196, D
        x = x + self.pos_embed[:, 1:1 + 196, :]
        cls = (self.cls_token + self.pos_embed[:, :1, :]).expand(b, -1, -1)
        x = torch.cat([cls, x], dim=1)
        for block in self.blocks:
            x = block(x)
        x = self.norm(x)[:, 1:, :]
        return x.transpose(1, 2).reshape(b, d, 14, 14)

    def pixel_cells(self, rows: np.ndarray, cols: np.ndarray, height: int, width: int) -> tuple[np.ndarray, np.ndarray]:
        return np.minimum(rows * self.grid // height, self.grid - 1), np.minimum(cols * self.grid // width, self.grid - 1)


ENCODERS = {"resnet50": ResNet50Layer3, "prithvi": PrithviEncoder}

BLOCKED_ENCODERS = {
    "satmae": {
        "model_id": "satmae-vit-base",
        "display_name": "SatMAE ViT-Base",
        "status": "BLOCKED",
        "error": (
            "Not run: no SatMAE group-channel ViT adapter was implemented within the evaluation-night "
            "timebox. The checkpoint is pinned and present, but its fMoW-Sentinel band grouping and "
            "normalisation have not been reconciled with AgriFieldNet uint8 bands."
        ),
    },
    "croma": {
        "model_id": "croma-base",
        "display_name": "CROMA base",
        "status": "BLOCKED",
        "error": (
            "Not run: no CROMA adapter was implemented within the timebox, and AgriFieldNet provides no "
            "Sentinel-1 SAR for CROMA's paired radar/optical encoder (the optical-only branch was not attempted)."
        ),
    },
}


def standardise(stack: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    """Band-first float32 stack (C,H,W) -> z-scored with dataset statistics."""
    return ((stack.astype(np.float32) - mean[:, None, None]) / std[:, None, None]).astype(np.float32)


def finite_check(features: np.ndarray, name: str) -> None:
    if not np.isfinite(features).all():
        raise EncoderBlocked(f"{name} produced non-finite features.")
    if math.isclose(float(np.std(features)), 0.0):
        raise EncoderBlocked(f"{name} produced constant features.")
