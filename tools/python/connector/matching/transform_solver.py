"""
Phase 4 Task 4 — Connector Transform Solver

计算资产 B 的 placement transform，使资产 B 的 target Connector
与资产 A 的 source Connector 对齐。

对齐要求：
1. 位置对齐：target Connector 世界位置 = source Connector 世界位置
2. 方向对齐：target Connector 法线与 source Connector 法线相反（一个向外，一个向内）
3. 上方向对齐：target Connector 上方向与 source Connector 上方向一致

使用纯 Python 矩阵运算（math_utils.py），不依赖 Blender mathutils。
"""

import math
from typing import Dict, List, Tuple

from ..math_utils import (
    mat3_from_euler_deg,
    mat3_inverse,
    mat3_mul,
    mat3_mul_vec,
    mat3_to_euler_deg,
    mat3_transpose,
    mat4_from_rotation_basis,
    mat4_from_translation,
    mat4_get_basis,
    mat4_get_column,
    mat4_get_translation,
    mat4_identity,
    mat4_mul,
    mat4_mul_vec,
    vec_add,
    vec_cross,
    vec_dot,
    vec_negate,
    vec_normalize,
    vec_scale,
    vec_sub,
)


def solve_placement_transform(
    source_connector: Dict,
    target_connector: Dict,
    source_world_transform: List[List[float]],
) -> Dict:
    """
    计算资产 B 的 placement transform，使 target Connector 与 source Connector 对齐。

    Args:
        source_connector: source Connector 数据字典（已放置资产的 Connector）
        target_connector: target Connector 数据字典（待放置资产的 Connector）
        source_world_transform: 资产 A 的 4×4 世界变换矩阵
            （T_place_a × T_axis × T_norm_a，在 Godot 坐标系中）

    Returns:
        {
            "position_m": [x, y, z],
            "rotation_deg": [rx, ry, rz],
            "scale": [1.0, 1.0, 1.0],
            "success": True/False,
            "error": "" (失败时描述),
        }

    算法步骤（参见 PHASE4_MODULAR_CONNECTORS_PLAN.md D.5）：
    1. 计算 source Connector 在世界空间中的 frame
    2. 计算 target Connector 在资产 B 局部空间中的 frame
    3. 求解资产 B 的旋转 R_b（法线反向 + 上方向对齐）
    4. 计算资产 B 的位置 P_b
    5. 组合资产 B 的 placement transform
    """
    # Step 1: 计算 source Connector 在世界空间中的 frame
    source_pos_local = source_connector["local_position"]
    source_rot_local = source_connector["local_rotation_deg"]

    # T_conn_a = Translate(local_position) × Rotate(local_rotation_deg)
    T_conn_a_rot = mat3_from_euler_deg(*source_rot_local)
    T_conn_a = mat4_mul(
        mat4_from_translation(*source_pos_local),
        mat4_from_rotation_basis(T_conn_a_rot),
    )

    # source_frame_world = source_world_transform × T_conn_a
    source_frame_world = mat4_mul(source_world_transform, T_conn_a)

    # source Connector 的法线 (世界空间): frame 的 -Z 方向
    source_normal = vec_normalize(vec_negate(mat4_get_column(source_frame_world, 2)))
    # source Connector 的上方向 (世界空间): frame 的 +Y 方向
    source_up = vec_normalize(mat4_get_column(source_frame_world, 1))
    source_pos_world = mat4_get_translation(source_frame_world)

    # Step 2: 计算 target Connector 在资产 B 局部空间中的 frame
    target_pos_local = target_connector["local_position"]
    target_rot_local = target_connector["local_rotation_deg"]

    T_conn_b_rot = mat3_from_euler_deg(*target_rot_local)
    T_conn_b = mat4_mul(
        mat4_from_translation(*target_pos_local),
        mat4_from_rotation_basis(T_conn_b_rot),
    )

    # target Connector 的法线 (资产 B 局部空间): frame 的 -Z 方向
    target_normal_local = vec_normalize(vec_negate(mat4_get_column(T_conn_b, 2)))
    # target Connector 的上方向 (资产 B 局部空间): frame 的 +Y 方向
    target_up_local = vec_normalize(mat4_get_column(T_conn_b, 1))
    target_pos_local_vec = mat4_get_translation(T_conn_b)

    # Step 3: 计算资产 B 需要的旋转 R_b
    # 要求: R_b × target_normal_local = -source_normal (法线反向)
    # 要求: R_b × target_up_local ≈ source_up (上方向对齐)

    # 3a. 法线反向: 将 target 法线旋转到 source 法线的反方向
    desired_normal = vec_negate(source_normal)

    # 3b. 构建目标 Basis:
    #     Z轴 = -desired_normal = source_normal (指向 source 的向外方向)
    #     Y轴 = source_up (与 source 上方向一致)
    #     X轴 = Y × Z (右手坐标系)
    target_z = source_normal
    target_y = source_up
    target_x = vec_normalize(vec_cross(target_y, target_z))
    # 重新正交化 Y (防止 X×Z 与 Y 不完全垂直)
    target_y = vec_normalize(vec_cross(target_z, target_x))

    desired_basis = [
        [target_x[0], target_y[0], target_z[0]],
        [target_x[1], target_y[1], target_z[1]],
        [target_x[2], target_y[2], target_z[2]],
    ]

    # 3c. 资产 B 的旋转 = desired_basis × inverse(target_connector_local_basis)
    target_conn_basis = mat4_get_basis(T_conn_b)
    try:
        target_conn_basis_inv = mat3_inverse(target_conn_basis)
    except ValueError:
        return {
            "position_m": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
            "success": False,
            "error": "target connector basis is singular",
        }

    R_b = mat3_mul(desired_basis, target_conn_basis_inv)

    # Step 4: 计算资产 B 的位置 P_b
    # 要求: T_place_b × T_conn_b 的 translation = source_pos
    # T_place_b = Translate(P_b) × Rotate(R_b)
    # source_pos = P_b + R_b × target_pos_local
    # P_b = source_pos - R_b × target_pos_local
    R_b_times_pos = mat3_mul_vec(R_b, target_pos_local_vec)
    P_b = vec_sub(source_pos_world, R_b_times_pos)

    # Step 5: 组合资产 B 的 placement transform
    rotation_deg = mat3_to_euler_deg(R_b)

    return {
        "position_m": P_b,
        "rotation_deg": rotation_deg,
        "scale": [1.0, 1.0, 1.0],
        "success": True,
        "error": "",
    }
