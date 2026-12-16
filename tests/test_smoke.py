"""Proves the toolchain works: the package installs and imports."""

import askops


def test_package_imports() -> None:
    assert askops.__version__ == "0.0.1"
