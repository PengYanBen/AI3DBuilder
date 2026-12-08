"""
Phase 4 Task 4 — Connector Matching Engine

匹配算法：遍历两个资产的 Connector 对，筛选兼容的对，
计算推荐 Transform 和匹配评分，返回排序后的候选匹配列表。
"""

from .engine import (
    match_connectors,
    compute_match_score,
    MatchResult,
)
from .transform_solver import solve_placement_transform

__all__ = [
    "match_connectors",
    "compute_match_score",
    "MatchResult",
    "solve_placement_transform",
]
