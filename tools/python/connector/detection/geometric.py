"""
Phase 4 Task 2 — Connector 几何推断引擎

基于 Manifest 中已有的 analysis.bounds 和 classification.subcategory，
根据预定义规则推断 Connector 位置和方向。

输入：Manifest record（包含 analysis.bounds 和 classification.subcategory）
输出：候选 Connector 数据字典列表

所有推断结果：
- provenance = "rule_generated"
- confidence < 1.0
- review_status = "needs_review"

推断结果需通过 validate_connector_data() 验证才能使用。
"""

import math
from typing import Dict, List

from .rules import INFERENCE_RULES, get_rules_for_subcategory


# ============================================================================
# 辅助函数
# ============================================================================

def _compute_axis_values(bounds: Dict) -> Dict[str, List[float]]:
    """
    从 bounds 计算 min/mid/max 三个轴的值。

    Returns:
        {"min": [x_min, y_min, z_min],
         "mid": [x_mid, y_mid, z_mid],
         "max": [x_max, y_max, z_max]}
    """
    min_vals = list(bounds["min"])
    max_vals = list(bounds["max"])
    mid_vals = [
        (min_vals[0] + max_vals[0]) / 2.0,
        (min_vals[1] + max_vals[1]) / 2.0,
        (min_vals[2] + max_vals[2]) / 2.0,
    ]
    return {"min": min_vals, "mid": mid_vals, "max": max_vals}


def _is_valid_bounds(bounds: Dict) -> bool:
    """
    验证 bounds 数据是否有效。

    无效情况：
    - bounds 为 None 或不是 dict
    - 缺少 min/max 字段
    - min/max 不是 3 元素列表
    - min > max（任一轴）
    - dimensions 全为 0（空几何）
    - 包含 NaN 或 Infinity
    """
    if not isinstance(bounds, dict):
        return False
    if "min" not in bounds or "max" not in bounds:
        return False
    min_vals = bounds["min"]
    max_vals = bounds["max"]
    if not isinstance(min_vals, list) or not isinstance(max_vals, list):
        return False
    if len(min_vals) != 3 or len(max_vals) != 3:
        return False
    for v in min_vals + max_vals:
        if not isinstance(v, (int, float)):
            return False
        if isinstance(v, bool):
            return False
        if isinstance(v, float) and not math.isfinite(v):
            return False
    # min <= max（允许等号，表示退化情况）
    for i in range(3):
        if min_vals[i] > max_vals[i]:
            return False
    # dimensions 全为 0 → 空几何，不推断
    dims = [max_vals[i] - min_vals[i] for i in range(3)]
    if all(d == 0 for d in dims):
        return False
    return True


# ============================================================================
# 主入口
# ============================================================================

def infer_connectors(manifest_record: Dict) -> List[Dict]:
    """
    从 Manifest 的 bounds 和 classification 推断 Connector。

    根据 classification.subcategory 查找适用的推断规则，
    结合 analysis.bounds 计算 Connector 的 local_position 和 local_rotation_deg。

    所有推断结果的 provenance = "rule_generated"，confidence < 1.0，
    review_status = "needs_review"，表示需要人工审核。

    Args:
        manifest_record: Manifest 记录字典，需包含 analysis.bounds 和 classification.subcategory

    Returns:
        候选 Connector 数据字典列表。空列表表示无法推断（无规则、无效 bounds 等）。
        每个 Connector 字典可通过 validate_connector_data() 验证。

    边界情况处理：
    - 缺少 analysis 或 classification → 返回空列表
    - bounds 无效（空几何、min>max、NaN/Infinity）→ 返回空列表
    - subcategory 无对应规则 → 返回空列表
    """
    # 1. 获取 bounds
    analysis = manifest_record.get("analysis")
    if not isinstance(analysis, dict):
        return []
    bounds = analysis.get("bounds")
    if not _is_valid_bounds(bounds):
        return []

    # 2. 获取 subcategory
    classification = manifest_record.get("classification")
    if not isinstance(classification, dict):
        return []
    subcategory = classification.get("subcategory", "")
    if not isinstance(subcategory, str) or not subcategory:
        return []

    # 3. 查找适用的规则
    rules = get_rules_for_subcategory(subcategory)
    if not rules:
        return []

    # 4. 计算每个 Connector 的位置
    axis_values = _compute_axis_values(bounds)

    connectors = []
    for rule in rules:
        position = [
            axis_values[rule["position_axes"][0]][0],
            axis_values[rule["position_axes"][1]][1],
            axis_values[rule["position_axes"][2]][2],
        ]

        connector_data = {
            "connector_id": rule["connector_id"],
            "type": rule["type"],
            "local_position": position,
            "local_rotation_deg": list(rule["rotation_deg"]),
            "provenance": "rule_generated",
            "confidence": rule.get("confidence", 0.7),
            "review_status": "needs_review",
        }
        if rule.get("compatibility_tags"):
            connector_data["compatibility_tags"] = list(rule["compatibility_tags"])

        connectors.append(connector_data)

    return connectors
