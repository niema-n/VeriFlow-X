import cv2
import numpy as np
import pytest

from scripts.v3_cv.video import inspect_video, report


@pytest.fixture
def sample_video(tmp_path):
    path = tmp_path / "demo.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 120))
    assert writer.isOpened()
    for index in range(20):
        frame = np.full((120, 160, 3), 60, np.uint8)
        cv2.rectangle(frame, (30 + index, 20), (125 + index, 100), (230, 230, 230), -1)
        cv2.putText(frame, "INVOICE", (42 + index, 65), cv2.FONT_HERSHEY_SIMPLEX, .5, (0, 0, 0), 1)
        writer.write(frame)
    writer.release()
    return path


def test_sampling_and_quality(sample_video):
    frames, metadata = inspect_video(sample_video, every_n=2, interval_s=.5, max_frames=3)
    assert [frame.index for frame in frames] == [0, 6, 12]
    assert metadata["selected_frames"] == 3
    scores = report(frames, metadata)
    assert scores["median_sharpness"] > 0
    assert 60 < scores["median_brightness"] < 230
    assert 0 <= scores["median_stability"] <= 1


def test_invalid_sampling(sample_video):
    with pytest.raises(ValueError):
        inspect_video(sample_video, every_n=0)
