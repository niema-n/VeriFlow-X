import os
from pathlib import Path

import pytest
import torch

from scripts.v3_cv.p210_compare import load_model
from scripts.v3_cv.p210_finalize import parity


def test_gpu_saved_checkpoint_loads_and_infers_on_cpu():
    checkpoint = os.environ.get("P210_CPU_P28")
    if not checkpoint:
        pytest.skip("Checkpoint P2.8 local requis")
    assert not torch.cuda.is_available()
    model = load_model(Path(checkpoint))
    with torch.inference_mode():
        output = model(torch.zeros(1, 3, 64, 64))
    assert output.shape == (1, 1, 64, 64)
    assert torch.isfinite(output).all()


def test_onnx_cpu_parity_on_dev_video_subset():
    paths = [os.environ.get(name) for name in ("P210_CPU_P28", "P210_CPU_ONNX", "P210_CPU_DEV")]
    if not all(paths):
        pytest.skip("Checkpoint, ONNX et DEV locaux requis")
    result = parity(Path(paths[0]), Path(paths[1]), (Path(paths[2]),), size=512)
    assert result["frames"] == 16
    assert result["max_abs_difference"] <= 1e-3
    assert result["mask_disagreement_rate"] == 0
