from __future__ import annotations

from importlib.metadata import version
from pathlib import Path

import security_vision_alchemy


def test_package_version_matches_metadata() -> None:
    assert security_vision_alchemy.__version__ == version("security-vision-alchemy")


def test_py_typed_marker_is_present() -> None:
    package_dir = Path(security_vision_alchemy.__file__).parent
    assert (package_dir / "py.typed").is_file()
