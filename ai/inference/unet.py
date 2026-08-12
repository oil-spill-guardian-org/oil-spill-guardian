"""PyTorch U-Net with the classic ``milesial/pytorch-unet`` key layout.

This is the architecture a pretrained checkpoint is loaded into. Using the
widely-shared naming convention (``inc``/``down1..4``/``up1..4``/``outc``)
means a state dict produced by the common open-source U-Net baseline (e.g. the
standard 'U-Net for SAR oil spill detection' checkpoint) can be dropped into
``ai/models/`` and ``Segmenter.load()`` will pick it up without re-mapping.

State-dict compatibility note: if a downloaded checkpoint was exported with a
*different* key layout (the Kaggle checkpoints in Keras land differently), use
``scripts/convert_checkpoint.py`` (see ``ai/model_card.md``) to re-export a
torch state dict with these exact key names. The window does not need to be
512x512 — U-Net is fully convolutional, so the 512x512 pipeline tiles run at
nominal resolution.
"""
from __future__ import annotations

import torch
from torch import nn


class DoubleConv(nn.Module):
    """(conv -> BN -> ReLU) x2."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.double_conv = nn.Sequential(
            nn.Conv2d(in_channels, out_channels, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_channels, out_channels, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.double_conv(x)


class Down(nn.Module):
    """Downsampling: max-pool + DoubleConv."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.maxpool_conv = nn.Sequential(
            nn.MaxPool2d(2),
            DoubleConv(in_channels, out_channels),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.maxpool_conv(x)


class Up(nn.Module):
    """Upsampling: bilinear up + concat skip + DoubleConv."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.up = nn.Upsample(scale_factor=2, mode="bilinear", align_corners=True)
        self.conv = DoubleConv(in_channels, out_channels)

    def forward(self, x1: torch.Tensor, x2: torch.Tensor) -> torch.Tensor:
        x1 = self.up(x1)
        diff_y = x2.size()[2] - x1.size()[2]
        diff_x = x2.size()[3] - x1.size()[3]
        x1 = nn.functional.pad(x1, [diff_x // 2, diff_x - diff_x // 2,
                                    diff_y // 2, diff_y - diff_y // 2])
        x = torch.cat([x2, x1], dim=1)
        return self.conv(x)


class OutConv(nn.Module):
    """Final 1x1 convolution to logits."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.conv = nn.Conv2d(in_channels, out_channels, kernel_size=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.conv(x)


class UNet(nn.Module):
    """Encoder-decoder U-Net matching the classic checkpoint key layout.

    Parameters
    ----------
    n_channels:
        Number of input channels (the pretrained 3-channel SAR checkpoints
        expect ``3``; the pipeline replicates the VV band accordingly).
    n_classes:
        Number of output classes. ``2`` = binary background/\u200bspill (softmax),
        ``5`` = the 5-class checkpoint layout (index 1 stays "oil spill").
    base:
        Base feature count of the first double-conv block (``64`` classic).
    """

    def __init__(self, n_channels: int = 3, n_classes: int = 2, base: int = 64):
        super().__init__()
        self.n_channels = n_channels
        self.n_classes = n_classes

        self.inc = DoubleConv(n_channels, base)
        self.down1 = Down(base, base * 2)
        self.down2 = Down(base * 2, base * 4)
        self.down3 = Down(base * 4, base * 8)
        self.down4 = Down(base * 8, base * 8)
        self.up1 = Up(base * 16, base * 4)
        self.up2 = Up(base * 8, base * 2)
        self.up3 = Up(base * 4, base)
        self.up4 = Up(base * 2, base)
        self.outc = OutConv(base, n_classes)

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