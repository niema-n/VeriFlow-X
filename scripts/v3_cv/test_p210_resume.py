import os
from pathlib import Path
import shutil

import pytest

from scripts.v3_cv.p210_resume import verify_patch


def test_reference_patch_integrity_and_tamper(tmp_path):
    root_name = os.environ.get("P210_PATCH_ROOT")
    if not root_name:
        pytest.skip("Correctif DEV local requis")
    root = Path(root_name)
    records = verify_patch(root)
    assert len(records) == 528
    changed_root = tmp_path / "p210"
    shutil.copytree(root, changed_root)
    target_name = next(iter(records))
    altered = changed_root / target_name
    data = altered.read_bytes()
    altered.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    with pytest.raises(ValueError, match="corrompu"):
        verify_patch(changed_root)
