"""Smoke test: the package is installed and importable from the src layout."""

import skipwise


def test_package_is_importable_and_documented() -> None:
    assert skipwise.__doc__
    assert "learning paths" in skipwise.__doc__
