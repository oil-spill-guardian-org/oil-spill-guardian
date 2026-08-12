"""PyTorch mirror of the community "lightweight U-Net" 5-class SAR checkpoint
(``sahilvishwa2108/oil-spill-detection-models`` -> ``unet_final_model.h5``).
Task 3.3 - the model is *integrated*, not trained here.

Topology (from introspecting the Keras functional graph)
--------------------------------------------------------
* input................. 256x256x3 (RGB-replicated VV)
* encoder: 4 max-pool stages, base 16 -> 32 -> 64 -> 128 -> 256, each stage is
  a BN-freE conv->relu->conv->relu block (the checkpoint stores NO batch-norm /
  dropout weights, so this mirror omits both - dropout is a no-op at inference).
* bottle-neck.......... 256 channels at 16x16.
* decoder: 4 stages, each a ``Conv2DTranspose`` (learned upsampling) followed by
  a concatenated conv block.
* output............... 1x1 conv -> 5 logits, softmax at inference.

The graph is fully convolutional, so the repo's 512x512 pipeline tiles run at
their native resolution (no 256 resize needed).

Weight layout note
------------------
torch ``state_dict`` params are registered in graph-execution order, which
matches the Keras graph order 1:1, so the converter (``scripts/
convert_checkpoint.py``) maps weights **positionally** and asserts shapes at
every step. Keep this module's sub-module order untouched if you re-order the
graph.
"""
from __future__ import annotations

import torch
import torch.nn as nn


class ConvBlock(nn.Module):
    """conv -> relu -> conv -> relu (no batch-norm: matches the checkpoint)."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.double_conv = nn.Sequential(
            nn.Conv2d(in_channels, out_channels, kernel_size=3, padding=1, bias=True),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_channels, out_channels, kernel_size=3, padding=1, bias=True),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.double_conv(x)


class DownB(nn.Module):
    """Max-pool + conv block (encoder stage)."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.maxpool_conv = nn.Sequential(
            nn.MaxPool2d(2),
            ConvBlock(in_channels, out_channels),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.maxpool_conv(x)


class UpB(nn.Module):
    """Conv2DTranspose + concatenated conv block (decoder stage)."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        # stride=2 transpose with 3x3 kernel (same as the checkpoint's).
        self.transpose = nn.ConvTranspose2d(
            in_channels, out_channels, kernel_size=3, stride=2,
            padding=1, output_padding=1, bias=True,
        )
        self.conv = ConvBlock(in_channels + out_channels, out_channels)

    def forward(self, x: torch.Tensor, skip: torch.Tensor) -> torch.Tensor:
        up = self.transpose(x)
        diff_y = skip.size()[2] - up.size()[2]
        diff_x = skip.size()[3] - up.size()[3]
        if diff_y or diff_x:
            up = nn.functional.pad(up, [diff_x // 2, diff_x - diff_x // 2,
                                        diff_y // 2, diff_y - diff_y // 2])
        return self.conv(torch.cat([skip, up], dim=1))


class KerasConvUNet(nn.Module):
    """Torch mirror of the community 5-class U-Net checkpoint.

    Parameters
    ----------
    base:
        Width of the first encoder stage (16 for this checkpoint, giving
        ``base -> 2x -> 4x -> 8x -> 16x`` down the encoder).
    n_channels:
        Input channels (3 - VV replicated to RGB).
    n_classes:
        Softmax classes (5: background, oil, ships, look-alike, wakes).
    """

    def __init__(self, base: int = 16, n_channels: int = 3, n_classes: int = 5):
        super().__init__()
        c0, c1, c2, c3, c4 = base, base * 2, base * 4, base * 8, base * 16
        self.n_channels = n_channels
        self.n_classes = n_classes

        self.inc = ConvBlock(n_channels, c0)
        self.down1 = DownB(c0, c1)
        self.down2 = DownB(c1, c2)
        self.down3 = DownB(c2, c3)
        self.down4 = DownB(c3, c4)
        self.up1 = UpB(c4, c3)
        self.up2 = UpB(c3, c2)
        self.up3 = UpB(c2, c1)
        self.up4 = UpB(c1, c0)
        self.outc = nn.Conv2d(c0, n_classes, kernel_size=1, bias=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x1 = self.inc(x)
        x2 = self.down1(x1)
        x3 = self.down2(x2)
        x4 = self.down3(x3)
        x5 = self.down4(x4)
        x = self.up1(x5, x4)
        x = self.up2(x, x3)
        x = self.up3(x, x2)
        x = self.up4(x, x1)
        return self.outc(x)

    def predict_proba(self, x: torch.Tensor) -> torch.Tensor:
        """Softmax over classes -> ``(N, n_classes, H, W)`` in ``[0, 1]``."""
        return torch.softmax(self.forward(x), dim=1)