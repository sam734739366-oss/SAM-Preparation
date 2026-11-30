from __future__ import annotations


class ValidationError(ValueError):
    """Input data is missing, malformed, or outside allowed bounds."""


class PermissionDenied(PermissionError):
    """The actor's role does not allow the requested operation."""


class NotFoundError(LookupError):
    """The requested entity does not exist."""


class ConflictError(RuntimeError):
    """The operation conflicts with existing data or application state."""
