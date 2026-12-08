"""
Phase 4 Task 2 — Connector 几何推断规则配置

定义每种资产子类型对应的 Connector 推断规则。
推断规则基于 Manifest 中已有的 analysis.bounds 和 classification.subcategory，
不需要重新分析模型。

坐标系约定（分析坐标系 +Z up）：
- X = 长度方向
- Y = 厚度方向
- Z = 高度方向（竖直）

Connector 框架约定：
- +Y 为上方向
- -Z 为向外/前方方向（法线）

旋转验证：
- wall_edge left:  R_y(+90°)  × [0,0,-1] = [-1,0,0] → 法线朝 -X（向外）✓
- wall_edge right: R_y(-90°)  × [0,0,-1] = [1,0,0]  → 法线朝 +X（向外）✓
- wall_top:        R_x(180°)  × [0,0,-1] = [0,0,1]  → 法线朝 +Z（向上）✓
- wall_bottom:     R_x(0°)    × [0,0,-1] = [0,0,-1] → 法线朝 -Z（向下）✓
- floor_edge x_neg: R_y(+90°) × [0,0,-1] = [-1,0,0] → 法线朝 -X（向外）✓
- floor_edge x_pos: R_y(-90°) × [0,0,-1] = [1,0,0]  → 法线朝 +X（向外）✓
- floor_edge y_neg: R_x(-90°) × [0,0,-1] = [0,-1,0] → 法线朝 -Y（向外）✓
- floor_edge y_pos: R_x(+90°) × [0,0,-1] = [0,1,0]  → 法线朝 +Y（向外）✓
"""

from typing import Dict, List, Optional


# ============================================================================
# 推断规则数据结构
# ============================================================================

# 每条规则定义如何从 bounds 推断一个 Connector
# position_axes: 每个轴使用 "min"/"mid"/"max" 表示从 bounds 中取哪个值
# rotation_deg: Euler 角度 [rx, ry, rz]（degrees）
# confidence: 推断置信度（< 1.0，因为是规则推断而非人工标注）

INFERENCE_RULES: Dict[str, List[Dict]] = {
    "wall": [
        {
            "connector_id": "left_edge",
            "type": "wall_edge",
            "position_axes": ["min", "mid", "mid"],
            "rotation_deg": [0.0, 90.0, 0.0],
            "compatibility_tags": ["wall"],
            "confidence": 0.7,
        },
        {
            "connector_id": "right_edge",
            "type": "wall_edge",
            "position_axes": ["max", "mid", "mid"],
            "rotation_deg": [0.0, -90.0, 0.0],
            "compatibility_tags": ["wall"],
            "confidence": 0.7,
        },
        {
            "connector_id": "top_edge",
            "type": "wall_top",
            "position_axes": ["mid", "mid", "max"],
            "rotation_deg": [180.0, 0.0, 0.0],
            "compatibility_tags": ["wall"],
            "confidence": 0.7,
        },
        {
            "connector_id": "bottom_edge",
            "type": "wall_bottom",
            "position_axes": ["mid", "mid", "min"],
            "rotation_deg": [0.0, 0.0, 0.0],
            "compatibility_tags": ["wall"],
            "confidence": 0.7,
        },
    ],
    "floor": [
        {
            "connector_id": "edge_x_neg",
            "type": "floor_edge",
            "position_axes": ["min", "mid", "mid"],
            "rotation_deg": [0.0, 90.0, 0.0],
            "compatibility_tags": ["floor"],
            "confidence": 0.7,
        },
        {
            "connector_id": "edge_x_pos",
            "type": "floor_edge",
            "position_axes": ["max", "mid", "mid"],
            "rotation_deg": [0.0, -90.0, 0.0],
            "compatibility_tags": ["floor"],
            "confidence": 0.7,
        },
        {
            "connector_id": "edge_y_neg",
            "type": "floor_edge",
            "position_axes": ["mid", "min", "mid"],
            "rotation_deg": [-90.0, 0.0, 0.0],
            "compatibility_tags": ["floor"],
            "confidence": 0.7,
        },
        {
            "connector_id": "edge_y_pos",
            "type": "floor_edge",
            "position_axes": ["mid", "max", "mid"],
            "rotation_deg": [90.0, 0.0, 0.0],
            "compatibility_tags": ["floor"],
            "confidence": 0.7,
        },
    ],
    "roof": [
        {
            "connector_id": "bottom_edge",
            "type": "roof_edge",
            "position_axes": ["mid", "mid", "min"],
            "rotation_deg": [0.0, 0.0, 0.0],
            "compatibility_tags": ["roof"],
            "confidence": 0.7,
        },
    ],
}


def get_rules_for_subcategory(subcategory: str) -> Optional[List[Dict]]:
    """
    获取指定子类型的推断规则。

    Returns:
        推断规则列表，None 表示该子类型没有推断规则
    """
    return INFERENCE_RULES.get(subcategory)
