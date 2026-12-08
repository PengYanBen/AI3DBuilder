"""
Phase 4 Task 2 — Connector Detection 模块

包含显式检测和几何推断两种 Connector 检测方式。
"""

from .geometric import infer_connectors
from .rules import INFERENCE_RULES, get_rules_for_subcategory

__all__ = [
    "infer_connectors",
    "INFERENCE_RULES",
    "get_rules_for_subcategory",
]
