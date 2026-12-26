"""U-Net decoder over a randomly initialized Torchvision MobileNetV3-Small."""

import torch
from torch import nn
from torch.nn import functional as F
from torchvision.models import mobilenet_v3_small


class Up(nn.Module):
    def __init__(self, input_channels, skip_channels, output_channels):
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv2d(input_channels + skip_channels, output_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(output_channels), nn.ReLU(inplace=True),
            nn.Conv2d(output_channels, output_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(output_channels), nn.ReLU(inplace=True),
        )

    def forward(self, deeper, skip):
        deeper = F.interpolate(deeper, size=skip.shape[-2:], mode="bilinear", align_corners=False)
        return self.block(torch.cat((deeper, skip), dim=1))


class MobileSmallUNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = mobilenet_v3_small(weights=None).features
        self.up4 = Up(576, 48, 64)
        self.up3 = Up(64, 24, 48)
        self.up2 = Up(48, 16, 32)
        self.up1 = Up(32, 3, 24)
        self.head = nn.Conv2d(24, 1, 1)

    def forward(self, images):
        features = {}
        value = images
        for index, layer in enumerate(self.encoder):
            value = layer(value)
            if index in (0, 2, 8, 12):
                features[index] = value
        value = self.up4(features[12], features[8])
        value = self.up3(value, features[2])
        value = self.up2(value, features[0])
        value = self.up1(value, images)
        return self.head(value)
