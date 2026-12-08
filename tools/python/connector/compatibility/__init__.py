"""
Phase 4 Task 3 — Connector Compatibility Engine

判断两个 Connector 是否允许连接（二元判断：兼容/不兼容 + 原因）。
"""

from .engine import (
    check_compatibility,
    check_type_compatibility,
    check_direction_compatibility,
    check_size_compatibility,
    check_tag_compatibility,
    CompatibilityResult,
)

__all__ = [
    "check_compatibility",
    "check_type_compatibility",
    "check_direction_compatibility",
    "check_size_compatibility",
    "check_tag_compatibility",
    "CompatibilityResult",
]
