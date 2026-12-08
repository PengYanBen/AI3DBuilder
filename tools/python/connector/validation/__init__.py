"""
Phase 4 Task 5 — Connector Validation Engine

验证连接结果是否满足所有约束。
"""

from .engine import (
    validate_connection,
    validate_connections,
    ValidationResult,
    ValidationWarning,
    ValidationError,
)

__all__ = [
    "validate_connection",
    "validate_connections",
    "ValidationResult",
    "ValidationWarning",
    "ValidationError",
]
