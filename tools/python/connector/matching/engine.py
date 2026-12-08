"""
Phase 4 Task 4 — Connector Matching Engine

匹配算法：遍历两个资产的 Connector 对，筛选兼容的对，
计算推荐 Transform 和匹配评分，返回排序后的候选匹配列表。

三个核心概念区分：
- Compatibility: 两个 Connector 是否允许连接（二元判断）
- Matching: 两个 Connector 是否能求得有效 Transform（求解器成功）
- Validation: 求解结果是否满足所有约束（后续验证）

Matching Score 评分维度：
- 尺寸匹配度 (0.30): profile 尺寸差异越小得分越高
- 标签匹配度 (0.20): 标签交集比例
- 类型特异性 (0.20): 非 generic 类型匹配得 1.0；generic_attach 得 0.3
- Provenance 优先级 (0.15): manual=1.0, rule_generated=0.7, ai_suggested=0.4，取两者最小值
- Confidence (0.15): min(conf_a, conf_b)
"""

import math
from typing import Dict, List, Optional, Tuple

from ..compatibility.engine import check_compatibility, CompatibilityResult
from .transform_solver import solve_placement_transform


# ============================================================================
# Matching Score 计算
# ============================================================================

# 评分权重
WEIGHT_SIZE = 0.30
WEIGHT_TAGS = 0.20
WEIGHT_TYPE = 0.20
WEIGHT_PROVENANCE = 0.15
WEIGHT_CONFIDENCE = 0.15

# Provenance 优先级映射
_PROVENANCE_PRIORITY = {
    "manual": 1.0,
    "rule_generated": 0.7,
    "ai_suggested": 0.4,
}

_DIM_NAMES = ["width_m", "height_m", "depth_m"]


def _score_size(source: Dict, target: Dict, size_tolerance: float = 0.05) -> float:
    """尺寸匹配度评分"""
    sp = source.get("profile")
    tp = target.get("profile")
    if not sp or not tp:
        return 0.5  # 无 profile 数据，中性分

    min_score = 1.0
    for dim_name in _DIM_NAMES:
        val_a = sp.get(dim_name)
        val_b = tp.get(dim_name)
        if val_a is None or val_b is None:
            continue
        diff = abs(val_a - val_b)
        score = 1.0 - min(diff / size_tolerance, 1.0) if size_tolerance > 0 else 1.0
        min_score = min(min_score, score)

    return min_score


def _score_tags(source: Dict, target: Dict) -> float:
    """标签匹配度评分"""
    st = source.get("compatibility_tags")
    tt = target.get("compatibility_tags")
    if not st or not tt:
        return 0.5  # 无标签，中性分

    common = len(set(st) & set(tt))
    max_len = max(len(st), len(tt), 1)
    return common / max_len


def _score_type(source: Dict, target: Dict) -> float:
    """类型特异性评分"""
    source_type = source.get("type", "")
    target_type = target.get("type", "")
    if source_type == "generic_attach" or target_type == "generic_attach":
        return 0.3
    return 1.0


def _score_provenance(source: Dict, target: Dict) -> float:
    """Provenance 优先级评分"""
    sp = _PROVENANCE_PRIORITY.get(source.get("provenance", ""), 0.5)
    tp = _PROVENANCE_PRIORITY.get(target.get("provenance", ""), 0.5)
    return min(sp, tp)


def _score_confidence(source: Dict, target: Dict) -> float:
    """Confidence 评分"""
    return min(source.get("confidence", 0.5), target.get("confidence", 0.5))


def compute_match_score(source: Dict, target: Dict, size_tolerance: float = 0.05) -> float:
    """
    计算 Matching Score（0.0-1.0）。

    总分 = 尺寸匹配度×0.30 + 标签匹配度×0.20 + 类型特异性×0.20
           + Provenance优先级×0.15 + Confidence×0.15
    """
    score = (
        WEIGHT_SIZE * _score_size(source, target, size_tolerance)
        + WEIGHT_TAGS * _score_tags(source, target)
        + WEIGHT_TYPE * _score_type(source, target)
        + WEIGHT_PROVENANCE * _score_provenance(source, target)
        + WEIGHT_CONFIDENCE * _score_confidence(source, target)
    )
    return max(0.0, min(1.0, score))


# ============================================================================
# 匹配结果数据结构
# ============================================================================

class MatchResult:
    """单个匹配结果"""

    def __init__(
        self,
        source_connector_id: str,
        target_connector_id: str,
        compatible: bool,
        match_score: float = 0.0,
        recommended_transform: Optional[Dict] = None,
        reject_reason: str = "",
        match_reasons: Optional[List[str]] = None,
    ):
        self.source_connector_id = source_connector_id
        self.target_connector_id = target_connector_id
        self.compatible = compatible
        self.match_score = match_score
        self.recommended_transform = recommended_transform
        self.reject_reason = reject_reason
        self.match_reasons = match_reasons or []

    def to_dict(self) -> Dict:
        return {
            "source_connector_id": self.source_connector_id,
            "target_connector_id": self.target_connector_id,
            "compatible": self.compatible,
            "match_score": round(self.match_score, 4),
            "recommended_transform": self.recommended_transform,
            "reject_reason": self.reject_reason,
            "match_reasons": self.match_reasons,
        }


# ============================================================================
# 匹配引擎
# ============================================================================

def match_connectors(
    source_connectors: List[Dict],
    target_connectors: List[Dict],
    source_world_transform: List[List[float]],
    angle_tolerance_deg: float = 2.0,
    size_tolerance: float = 0.05,
) -> Dict:
    """
    匹配两个资产的 Connector，返回候选匹配列表。

    Args:
        source_connectors: 资产 A 的 Connector 列表
        target_connectors: 资产 B 的 Connector 列表
        source_world_transform: 资产 A 的 4×4 世界变换矩阵
        angle_tolerance_deg: 方向角度容差
        size_tolerance: 尺寸容差

    Returns:
        {
            "matches": [MatchResult.to_dict(), ...],  # 兼容且求解成功的匹配
            "rejected": [MatchResult.to_dict(), ...],  # 不兼容或求解失败的
        }

    匹配列表按 (match_score desc, source_connector_id asc, target_connector_id asc) 排序。
    """
    matches: List[MatchResult] = []
    rejected: List[MatchResult] = []

    for source_conn in source_connectors:
        for target_conn in target_connectors:
            source_id = source_conn.get("connector_id", "")
            target_id = target_conn.get("connector_id", "")

            # Compatibility 检查
            compat = check_compatibility(
                source_conn, target_conn, angle_tolerance_deg, size_tolerance
            )

            if not compat.compatible:
                rejected.append(MatchResult(
                    source_connector_id=source_id,
                    target_connector_id=target_id,
                    compatible=False,
                    reject_reason=compat.reason,
                ))
                continue

            # Matching: 调用 Transform Solver
            transform_result = solve_placement_transform(
                source_conn, target_conn, source_world_transform
            )

            if not transform_result.get("success", False):
                rejected.append(MatchResult(
                    source_connector_id=source_id,
                    target_connector_id=target_id,
                    compatible=False,
                    reject_reason=f"transform solve failed: {transform_result.get('error', '')}",
                ))
                continue

            # 计算 Matching Score
            score = compute_match_score(source_conn, target_conn, size_tolerance)

            # 收集匹配原因
            reasons = []
            for check_name, (passed, detail) in compat.checks.items():
                if passed:
                    reasons.append(f"{check_name}_ok")

            matches.append(MatchResult(
                source_connector_id=source_id,
                target_connector_id=target_id,
                compatible=True,
                match_score=score,
                recommended_transform=transform_result,
                match_reasons=reasons,
            ))

    # 排序：(match_score desc, source_connector_id asc, target_connector_id asc)
    matches.sort(key=lambda m: (-m.match_score, m.source_connector_id, m.target_connector_id))

    return {
        "matches": [m.to_dict() for m in matches],
        "rejected": [r.to_dict() for r in rejected],
    }
