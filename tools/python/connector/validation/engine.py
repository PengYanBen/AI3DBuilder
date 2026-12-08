"""
Phase 4 Task 5 — Connector Validation Engine

验证连接结果是否满足所有约束。

验证检查项：
| 检查项 | 严重级别 |
|--------|----------|
| 位置重合 | Error |
| 方向满足 | Error |
| 尺寸在容差内 | Warning |
| 无重复占用 | Error |

验证规则：
- valid = true 当且仅当 errors 为空
- warnings 不影响 valid，但必须报告
- 允许部分连接不完整（orphaned connectors 只产生 Warning）
"""

import math
from typing import Dict, List, Optional, Tuple

from ..compatibility.engine import _euler_to_normal
from ..math_utils import (
    mat3_from_euler_deg,
    mat3_mul_vec,
    mat4_from_rotation_basis,
    mat4_from_translation,
    mat4_get_column,
    mat4_get_translation,
    mat4_identity,
    mat4_mul,
    mat4_mul_vec,
    vec_dot,
    vec_length,
    vec_negate,
    vec_normalize,
    vec_sub,
)


# ============================================================================
# 验证结果数据结构
# ============================================================================

class ValidationWarning:
    def __init__(self, code: str, connector_id: str, message: str):
        self.code = code
        self.connector_id = connector_id
        self.message = message

    def to_dict(self) -> Dict:
        return {"code": self.code, "connector_id": self.connector_id, "message": self.message}


class ValidationError:
    def __init__(self, code: str, connector_id: str, message: str):
        self.code = code
        self.connector_id = connector_id
        self.message = message

    def to_dict(self) -> Dict:
        return {"code": self.code, "connector_id": self.connector_id, "message": self.message}


class ValidationResult:
    def __init__(
        self,
        valid: bool,
        warnings: Optional[List[ValidationWarning]] = None,
        errors: Optional[List[ValidationError]] = None,
        diagnostics: Optional[Dict] = None,
    ):
        self.valid = valid
        self.warnings = warnings or []
        self.errors = errors or []
        self.diagnostics = diagnostics or {}

    def to_dict(self) -> Dict:
        return {
            "valid": self.valid,
            "warnings": [w.to_dict() for w in self.warnings],
            "errors": [e.to_dict() for e in self.errors],
            "diagnostics": self.diagnostics,
        }


# ============================================================================
# 验证检查
# ============================================================================

def _compute_connector_world_position(
    connector: Dict,
    asset_world_transform: List[List[float]],
) -> List[float]:
    """计算 Connector 在世界空间中的位置"""
    pos_local = connector["local_position"]
    return mat4_mul_vec(asset_world_transform, pos_local)


def _compute_connector_world_normal(
    connector: Dict,
    asset_world_transform: List[List[float]],
) -> List[float]:
    """计算 Connector 在世界空间中的法线方向（-Z 轴）"""
    rot_local = connector["local_rotation_deg"]
    rot_basis = mat3_from_euler_deg(*rot_local)

    # 获取世界变换的 basis 部分
    world_basis = [
        [asset_world_transform[0][0], asset_world_transform[0][1], asset_world_transform[0][2]],
        [asset_world_transform[1][0], asset_world_transform[1][1], asset_world_transform[1][2]],
        [asset_world_transform[2][0], asset_world_transform[2][1], asset_world_transform[2][2]],
    ]

    # 法线 = world_basis × rot_basis × [0, 0, -1]
    local_normal = mat3_mul_vec(rot_basis, [0.0, 0.0, -1.0])
    world_normal = mat3_mul_vec(world_basis, local_normal)
    return vec_normalize(world_normal)


def validate_connection(
    source_connector: Dict,
    target_connector: Dict,
    source_world_transform: List[List[float]],
    target_world_transform: List[List[float]],
    position_tolerance: float = 0.02,
    angle_tolerance_deg: float = 2.0,
    size_tolerance: float = 0.05,
) -> ValidationResult:
    """
    验证单个连接对是否满足所有约束。

    Args:
        source_connector: source Connector 数据字典
        target_connector: target Connector 数据字典
        source_world_transform: 资产 A 的 4×4 世界变换矩阵
        target_world_transform: 资产 B 的 4×4 世界变换矩阵
        position_tolerance: 位置容差（米）
        angle_tolerance_deg: 角度容差（度）
        size_tolerance: 尺寸容差（米）

    Returns:
        ValidationResult
    """
    warnings: List[ValidationWarning] = []
    errors: List[ValidationError] = []

    # 1. 位置重合检查
    source_pos = _compute_connector_world_position(source_connector, source_world_transform)
    target_pos = _compute_connector_world_position(target_connector, target_world_transform)
    pos_diff = vec_length(vec_sub(source_pos, target_pos))

    if pos_diff > position_tolerance:
        errors.append(ValidationError(
            code="POSITION_MISMATCH",
            connector_id=source_connector.get("connector_id", ""),
            message=(
                f"Position distance {pos_diff:.4f}m exceeds tolerance "
                f"{position_tolerance}m"
            ),
        ))

    # 2. 方向满足检查（法线相反）
    source_normal = _compute_connector_world_normal(source_connector, source_world_transform)
    target_normal = _compute_connector_world_normal(target_connector, target_world_transform)
    dot = vec_dot(source_normal, target_normal)
    threshold = -math.cos(math.radians(angle_tolerance_deg))

    if dot > threshold:
        angle_deg = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
        errors.append(ValidationError(
            code="DIRECTION_MISMATCH",
            connector_id=source_connector.get("connector_id", ""),
            message=(
                f"Normal angle {angle_deg:.1f}° (dot={dot:.4f}) "
                f"does not satisfy opposite requirement "
                f"(need dot <= {-threshold:.4f})"
            ),
        ))

    # 3. 尺寸在容差内（Warning 级别）
    source_profile = source_connector.get("profile")
    target_profile = target_connector.get("profile")
    if source_profile and target_profile:
        for dim_name in ["width_m", "height_m", "depth_m"]:
            val_a = source_profile.get(dim_name)
            val_b = target_profile.get(dim_name)
            if val_a is not None and val_b is not None:
                diff = abs(val_a - val_b)
                if diff > size_tolerance:
                    warnings.append(ValidationWarning(
                        code="SIZE_TOLERANCE_EXCEEDED",
                        connector_id=source_connector.get("connector_id", ""),
                        message=(
                            f"Size difference {diff:.3f}m for {dim_name} "
                            f"exceeds tolerance {size_tolerance}m"
                        ),
                    ))

    valid = len(errors) == 0
    return ValidationResult(
        valid=valid,
        warnings=warnings,
        errors=errors,
        diagnostics={
            "position_distance_m": round(pos_diff, 6),
            "normal_dot": round(dot, 6),
            "source_pos": [round(p, 6) for p in source_pos],
            "target_pos": [round(p, 6) for p in target_pos],
        },
    )


def _make_occupancy_key(
    connector: Dict,
    world_transform: List[List[float]],
    asset_id: Optional[str] = None,
) -> str:
    """
    构建 Connector 占用唯一标识。

    Connector ID 仅在单个 Asset 内唯一，不同 Asset 可能有相同名称的 Connector。
    使用 Asset 身份 + Connector ID 区分占用对象。

    Args:
        connector: Connector 数据字典
        world_transform: 资产的 4×4 世界变换矩阵
        asset_id: 可选的资产 ID。如果提供，优先使用。

    Returns:
        占用唯一标识字符串
    """
    conn_id = connector.get("connector_id", "")
    if asset_id:
        return f"{asset_id}::{conn_id}"
    # 退化方案：使用 world_transform 作为 Asset 身份标识
    # （同一场景中两个不同 Asset 不太可能有完全相同的 4×4 变换矩阵）
    wt_tuple = tuple(tuple(row) for row in world_transform)
    return f"{wt_tuple}::{conn_id}"


def validate_connections(
    connection_pairs: List[Dict],
    position_tolerance: float = 0.02,
    angle_tolerance_deg: float = 2.0,
    size_tolerance: float = 0.05,
) -> ValidationResult:
    """
    验证多个连接对。

    Args:
        connection_pairs: 连接对列表，每个元素包含：
            - source_connector: Dict
            - target_connector: Dict
            - source_world_transform: 4×4 矩阵
            - target_world_transform: 4×4 矩阵

    Returns:
        ValidationResult，包含所有 warnings 和 errors
    """
    all_warnings: List[ValidationWarning] = []
    all_errors: List[ValidationError] = []
    checked_pairs = 0
    passed_pairs = 0
    failed_pairs = 0

    # 占用检查：一个 Connector 不被多个匹配同时占用
    occupied_connectors: Dict[str, int] = {}

    for pair in connection_pairs:
        source_conn = pair["source_connector"]
        target_conn = pair["target_connector"]
        source_wt = pair["source_world_transform"]
        target_wt = pair["target_world_transform"]

        checked_pairs += 1

        result = validate_connection(
            source_conn, target_conn, source_wt, target_wt,
            position_tolerance, angle_tolerance_deg, size_tolerance,
        )

        all_warnings.extend(result.warnings)
        all_errors.extend(result.errors)

        if result.valid:
            passed_pairs += 1
        else:
            failed_pairs += 1

        # 占用检查：使用 Asset 身份 + Connector ID 区分占用对象
        source_asset_id = pair.get("source_asset_id")
        target_asset_id = pair.get("target_asset_id")
        source_key = _make_occupancy_key(source_conn, source_wt, source_asset_id)
        target_key = _make_occupancy_key(target_conn, target_wt, target_asset_id)
        occupied_connectors[source_key] = occupied_connectors.get(source_key, 0) + 1
        occupied_connectors[target_key] = occupied_connectors.get(target_key, 0) + 1

    # 检查重复占用
    for conn_id, count in occupied_connectors.items():
        if count > 1:
            all_errors.append(ValidationError(
                code="DUPLICATE_OCCUPANCY",
                connector_id=conn_id,
                message=f"Connector '{conn_id}' is occupied {count} times",
            ))

    valid = len(all_errors) == 0
    return ValidationResult(
        valid=valid,
        warnings=all_warnings,
        errors=all_errors,
        diagnostics={
            "checked_pairs": checked_pairs,
            "passed_pairs": passed_pairs,
            "failed_pairs": failed_pairs,
        },
    )
