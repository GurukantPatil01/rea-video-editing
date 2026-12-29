"""Read REA Video packages without modifying them."""

from .adapter import PackageError, read_package

__all__ = ["PackageError", "read_package"]
