"""Core domain and persistence services for SAM Preparation.

The package deliberately has no UI dependencies so it can be reused by the
desktop application, reports, and automated tests.
"""

from .config import APP_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_VERSION"]
