"""
Phase 4 Task 2 — Connector Detection 模块

包含显式检测和几何推断两种 Connector 检测方式。
"""

from .geometric import infer_connectors
from .explicit import detect_connectors_from_nodes, detect_connectors_from_manifest
from .rules import INFERENCE_RULES, get_rules_for_subcategory

__all__ = [
    "infer_connectors",
    "detect_connectors_from_nodes",
    "detect_connectors_from_manifest",
    "INFERENCE_RULES",
    "get_rules_for_subcategory",
]
