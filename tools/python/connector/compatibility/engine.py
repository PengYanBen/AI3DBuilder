"""
Phase 4 Task 3 — Connector Compatibility Engine

判断两个 Connector 是否允许连接（二元判断：兼容/不兼容 + 原因）。

兼容性判断流程：
1. 类型兼容检查 → 类型是否在兼容矩阵中
2. 方向兼容检查 → 法线方向是否相反（点积 ≈ -1）
3. 尺寸兼容检查 → profile 尺寸差异是否在容差内
4. 标签兼容检查 → compatibility_tags 是否有交集

兼容性判断是确定性的纯函数：相同输入 → 相同输出。
"""

import math
from typing import Dict, List, Optional, Tuple


# ============================================================================
# 类型兼容矩阵
# ============================================================================

# 行 = source type, 列 = target type
# True = 兼容, False = 不兼容
_TYPE_COMPATIBILITY: Dict[str, Dict[str, bool]] = {
    "wall_edge":      {"wall_edge": True,  "wall_top": False, "wall_bottom": False, "door_opening": False, "window_opening": False, "floor_edge": False, "roof_edge": False, "road_edge": False, "generic_attach": True},
    "wall_top":       {"wall_edge": False, "wall_top": True,  "wall_bottom": False, "door_opening": False, "window_opening": False, "floor_edge": True,  "roof_edge": True,  "road_edge": False, "generic_attach": True},
    "wall_bottom":    {"wall_edge": False, "wall_top": False, "wall_bottom": True,  "door_opening": False, "window_opening": False, "floor_edge": True,  "roof_edge": False, "road_edge": False, "generic_attach": True},
    "door_opening":   {"wall_edge": False, "wall_top": False, "wall_bottom": False, "door_opening": True,  "window_opening": False, "floor_edge": False, "roof_edge": False, "road_edge": False, "generic_attach": True},
    "window_opening": {"wall_edge": False, "wall_top": False, "wall_bottom": False, "door_opening": False, "window_opening": True,  "floor_edge": False, "roof_edge": False, "road_edge": False, "generic_attach": True},
    "floor_edge":     {"wall_edge": False, "wall_top": True,  "wall_bottom": True,  "door_opening": False, "window_opening": False, "floor_edge": True,  "roof_edge": False, "road_edge": False, "generic_attach": True},
    "roof_edge":      {"wall_edge": False, "wall_top": True,  "wall_bottom": False, "door_opening": False, "window_opening": False, "floor_edge": False, "roof_edge": True,  "road_edge": False, "generic_attach": True},
    "road_edge":      {"wall_edge": False, "wall_top": False, "wall_bottom": False, "door_opening": False, "window_opening": False, "floor_edge": False, "roof_edge": False, "road_edge": True,  "generic_attach": True},
    "generic_attach": {"wall_edge": True,  "wall_top": True,  "wall_bottom": True,  "door_opening": True,  "window_opening": True,  "floor_edge": True,  "roof_edge": True,  "road_edge": True,  "generic_attach": True},
}


def check_type_compatibility(source_type: str, target_type: str) -> bool:
    """检查两个 Connector 类型是否兼容"""
    row = _TYPE_COMPATIBILITY.get(source_type)
    if row is None:
        return False
    return row.get(target_type, False)


# ============================================================================
# 方向兼容判断
# ============================================================================

def _euler_to_normal(rotation_deg: List[float]) -> List[float]:
    """
    从 Euler 角度计算 Connector 法线方向（-Z 轴方向）。

    Connector 框架约定：-Z 为向外/前方方向（法线）。
    法线 = R_x(rx) × R_y(ry) × R_z(rz) × [0, 0, -1]

    使用分析坐标系（+Z up）。
    """
    rx = math.radians(rotation_deg[0])
    ry = math.radians(rotation_deg[1])
    rz = math.radians(rotation_deg[2])

    # [0, 0, -1] 先绕 Z 轴旋转（不影响 Z 分量），再绕 Y 轴旋转，最后绕 X 轴旋转
    # R_z(rz) × [0, 0, -1] = [0, 0, -1]（Z 轴旋转不改变 Z 轴上的向量）
    # R_y(ry) × [0, 0, -1] = [-sin(ry), 0, -cos(ry)]
    # R_x(rx) × [-sin(ry), 0, -cos(ry)] = [-sin(ry), cos(rx)*(-(-cos(ry))), ...]
    # 让我更仔细地计算

    # 使用矩阵乘法: R = R_x × R_y × R_z (Euler XYZ)
    # 法线 = R × [0, 0, -1]^T

    # R_z(rz) × [0,0,-1] = [0, 0, -1]  (绕 Z 轴旋转不改变 Z 方向向量)
    # R_y(ry) × [0,0,-1]:
    #   [cos(ry), 0, sin(ry)]   [0]    [sin(ry)*(-1)]   [-sin(ry)]
    #   [0,       1, 0      ] × [0]  = [0           ] = [0        ]
    #   [-sin(ry),0, cos(ry)]   [-1]   [cos(ry)*(-1)]  [-cos(ry) ]
    #
    # R_x(rx) × [-sin(ry), 0, -cos(ry)]:
    #   [1, 0,       0      ]   [-sin(ry)]   [-sin(ry)              ]
    #   [0, cos(rx), -sin(rx)] × [0       ] = [sin(rx)*cos(ry)      ]
    #   [0, sin(rx), cos(rx) ]   [-cos(ry)]   [cos(rx)*(-cos(ry))]  = [-cos(rx)*cos(ry)]

    nx = -math.sin(ry)
    ny = math.sin(rx) * math.cos(ry)
    nz = -math.cos(rx) * math.cos(ry)

    return [nx, ny, nz]


def check_direction_compatibility(
    source_rotation_deg: List[float],
    target_rotation_deg: List[float],
    angle_tolerance_deg: float = 2.0,
) -> bool:
    """
    检查两个 Connector 的法线方向是否兼容（相反）。

    两个 Connector 匹配时，法线方向应当相反（一个向外，一个向内）。
    设两个法线之间的夹角为 θ，则 dot = cos(θ)。
    方向匹配要求 θ ≈ 180°（即 dot ≈ -1），允许偏差不超过 angle_tolerance。

    正确公式：dot <= -cos(angle_tolerance) 时方向兼容。

    Args:
        source_rotation_deg: source Connector 的 Euler 角度
        target_rotation_deg: target Connector 的 Euler 角度
        angle_tolerance_deg: 允许的角度偏差（度），默认 2°

    Returns:
        True 表示方向兼容
    """
    normal_a = _euler_to_normal(source_rotation_deg)
    normal_b = _euler_to_normal(target_rotation_deg)

    # 点积
    dot = sum(a * b for a, b in zip(normal_a, normal_b))

    # 方向兼容：dot <= -cos(angle_tolerance)
    threshold = -math.cos(math.radians(angle_tolerance_deg))
    return dot <= threshold


# ============================================================================
# 尺寸兼容判断
# ============================================================================

_DIM_NAMES = ["width_m", "height_m", "depth_m"]


def check_size_compatibility(
    source_profile: Optional[Dict],
    target_profile: Optional[Dict],
    size_tolerance: float = 0.05,
) -> Tuple[bool, str]:
    """
    检查两个 Connector 的 profile 尺寸是否兼容。

    处理规则：
    - 任一 profile 为 None 或空 → 跳过尺寸检查（兼容）
    - 某个维度字段缺失 → 跳过该维度
    - 尺寸差异 <= size_tolerance → 兼容
    - 尺寸差异 > size_tolerance → 不兼容

    Returns:
        (兼容?, 原因描述)
    """
    if not source_profile or not target_profile:
        return True, "skipped (no profile)"

    for dim_name in _DIM_NAMES:
        val_a = source_profile.get(dim_name)
        val_b = target_profile.get(dim_name)
        if val_a is None or val_b is None:
            continue
        diff = abs(val_a - val_b)
        if diff > size_tolerance:
            return False, f"size mismatch: {dim_name} diff={diff:.3f}m > tolerance={size_tolerance}m"

    return True, "compatible"


# ============================================================================
# 标签兼容判断
# ============================================================================

def check_tag_compatibility(
    source_tags: Optional[List[str]],
    target_tags: Optional[List[str]],
) -> Tuple[bool, str]:
    """
    检查两个 Connector 的 compatibility_tags 是否兼容。

    处理规则：
    - 任一 Connector 没有 tags → 跳过标签检查（兼容）
    - 两个 Connector 都有 tags → 必须有交集

    Returns:
        (兼容?, 原因描述)
    """
    if not source_tags or not target_tags:
        return True, "skipped (no tags)"

    common = set(source_tags) & set(target_tags)
    if not common:
        return False, "no common compatibility tags"
    return True, f"common tags: {sorted(common)}"


# ============================================================================
# 综合兼容性判断
# ============================================================================

class CompatibilityResult:
    """兼容性判断结果"""

    def __init__(
        self,
        compatible: bool,
        reason: str = "",
        checks: Optional[Dict[str, Tuple[bool, str]]] = None,
    ):
        self.compatible = compatible
        self.reason = reason
        self.checks = checks or {}

    def __repr__(self):
        return f"CompatibilityResult(compatible={self.compatible}, reason='{self.reason}')"

    def to_dict(self) -> Dict:
        return {
            "compatible": self.compatible,
            "reason": self.reason,
            "checks": {
                k: {"passed": v[0], "detail": v[1]}
                for k, v in self.checks.items()
            },
        }


def check_compatibility(
    source_connector: Dict,
    target_connector: Dict,
    angle_tolerance_deg: float = 2.0,
    size_tolerance: float = 0.05,
) -> CompatibilityResult:
    """
    综合兼容性判断：类型 → 方向 → 尺寸 → 标签。

    Args:
        source_connector: source Connector 数据字典
        target_connector: target Connector 数据字典
        angle_tolerance_deg: 方向角度容差（度）
        size_tolerance: 尺寸容差（米）

    Returns:
        CompatibilityResult，包含兼容性判断结果和详细原因
    """
    checks: Dict[str, Tuple[bool, str]] = {}

    # Step 1: 类型兼容检查
    source_type = source_connector.get("type", "")
    target_type = target_connector.get("type", "")
    type_ok = check_type_compatibility(source_type, target_type)
    if type_ok:
        checks["type"] = (True, f"{source_type} ↔ {target_type}")
    else:
        checks["type"] = (False, f"type incompatible: {source_type} ↔ {target_type}")
        return CompatibilityResult(False, "type_incompatible", checks)

    # Step 2: 方向兼容检查
    source_rot = source_connector.get("local_rotation_deg", [0, 0, 0])
    target_rot = target_connector.get("local_rotation_deg", [0, 0, 0])
    direction_ok = check_direction_compatibility(source_rot, target_rot, angle_tolerance_deg)
    if direction_ok:
        checks["direction"] = (True, "normals opposite (within tolerance)")
    else:
        checks["direction"] = (False, "direction mismatch (normals not opposite)")
        return CompatibilityResult(False, "direction_incompatible", checks)

    # Step 3: 尺寸兼容检查
    source_profile = source_connector.get("profile")
    target_profile = target_connector.get("profile")
    size_ok, size_reason = check_size_compatibility(source_profile, target_profile, size_tolerance)
    checks["size"] = (size_ok, size_reason)
    if not size_ok:
        return CompatibilityResult(False, "size_incompatible", checks)

    # Step 4: 标签兼容检查
    source_tags = source_connector.get("compatibility_tags")
    target_tags = target_connector.get("compatibility_tags")
    tag_ok, tag_reason = check_tag_compatibility(source_tags, target_tags)
    checks["tags"] = (tag_ok, tag_reason)
    if not tag_ok:
        return CompatibilityResult(False, "tag_incompatible", checks)

    return CompatibilityResult(True, "all checks passed", checks)
