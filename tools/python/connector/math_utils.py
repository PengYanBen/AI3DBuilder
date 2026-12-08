"""
Phase 4 Task 4 — 纯 Python 3D 数学库

提供 3×3 矩阵、4×4 矩阵、向量运算和 Euler 角度转换，
替代 Blender 的 mathutils 库（Phase 4 Python 代码运行在纯 Python 环境）。

所有运算遵循右手坐标系约定，与项目分析坐标系（+Z up, -Y forward）一致。
"""

import math
from typing import List, Tuple


# ============================================================================
# 向量运算
# ============================================================================

def vec3(x: float, y: float, z: float) -> List[float]:
    return [x, y, z]


def vec_add(a: List[float], b: List[float]) -> List[float]:
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def vec_sub(a: List[float], b: List[float]) -> List[float]:
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def vec_scale(a: List[float], s: float) -> List[float]:
    return [a[0] * s, a[1] * s, a[2] * s]


def vec_dot(a: List[float], b: List[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vec_cross(a: List[float], b: List[float]) -> List[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def vec_length(a: List[float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def vec_normalize(a: List[float]) -> List[float]:
    length = vec_length(a)
    if length < 1e-12:
        return [0.0, 0.0, 0.0]
    return [a[0] / length, a[1] / length, a[2] / length]


def vec_negate(a: List[float]) -> List[float]:
    return [-a[0], -a[1], -a[2]]


# ============================================================================
# 3×3 矩阵运算（Basis）
# ============================================================================

# 矩阵表示：3×3 矩阵用嵌套列表 [[row0], [row1], [row2]]
# 列向量约定：M × v，v 是列向量 [vx, vy, vz]^T

def mat3_identity() -> List[List[float]]:
    return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]


def mat3_from_euler_deg(rx_deg: float, ry_deg: float, rz_deg: float) -> List[List[float]]:
    """
    从 Euler 角度（degrees，XYZ 顺序）构建 3×3 旋转矩阵。

    旋转顺序：R = R_x(rx) × R_y(ry) × R_z(rz)
    （先绕 Z 轴旋转，再绕 Y 轴，最后绕 X 轴 — 对列向量右乘约定）
    """
    rx = math.radians(rx_deg)
    ry = math.radians(ry_deg)
    rz = math.radians(rz_deg)

    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    # R_x(rx)
    Rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    # R_y(ry)
    Ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    # R_z(rz)
    Rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]

    # R = Rx × Ry × Rz
    return mat3_mul(mat3_mul(Rx, Ry), Rz)


def mat3_mul(a: List[List[float]], b: List[List[float]]) -> List[List[float]]:
    """3×3 矩阵乘法"""
    result = [[0.0] * 3 for _ in range(3)]
    for i in range(3):
        for j in range(3):
            result[i][j] = sum(a[i][k] * b[k][j] for k in range(3))
    return result


def mat3_mul_vec(m: List[List[float]], v: List[float]) -> List[float]:
    """3×3 矩阵 × 3D 向量"""
    return [
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    ]


def mat3_transpose(m: List[List[float]]) -> List[List[float]]:
    """3×3 矩阵转置"""
    return [[m[j][i] for j in range(3)] for i in range(3)]


def mat3_inverse(m: List[List[float]]) -> List[List[float]]:
    """3×3 矩阵求逆（使用伴随矩阵法）"""
    # 计算行列式
    det = (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )
    if abs(det) < 1e-12:
        raise ValueError("Matrix is singular, cannot invert")

    inv_det = 1.0 / det

    # 伴随矩阵的转置 = 逆矩阵
    result = [[0.0] * 3 for _ in range(3)]
    result[0][0] = (m[1][1] * m[2][2] - m[1][2] * m[2][1]) * inv_det
    result[0][1] = (m[0][2] * m[2][1] - m[0][1] * m[2][2]) * inv_det
    result[0][2] = (m[0][1] * m[1][2] - m[0][2] * m[1][1]) * inv_det
    result[1][0] = (m[1][2] * m[2][0] - m[1][0] * m[2][2]) * inv_det
    result[1][1] = (m[0][0] * m[2][2] - m[0][2] * m[2][0]) * inv_det
    result[1][2] = (m[0][2] * m[1][0] - m[0][0] * m[1][2]) * inv_det
    result[2][0] = (m[1][0] * m[2][1] - m[1][1] * m[2][0]) * inv_det
    result[2][1] = (m[0][1] * m[2][0] - m[0][0] * m[2][1]) * inv_det
    result[2][2] = (m[0][0] * m[1][1] - m[0][1] * m[1][0]) * inv_det

    return result


def mat3_to_euler_deg(m: List[List[float]]) -> List[float]:
    """
    从 3×3 旋转矩阵提取 Euler 角度（degrees，XYZ 顺序）。

    返回 [rx, ry, rz] 使得 mat3_from_euler_deg(rx, ry, rz) ≈ m。
    """
    # 提取 ry
    sy = -m[2][0]
    sy = max(-1.0, min(1.0, sy))  # clamp 防止浮点溢出
    ry = math.asin(sy)

    # 判断 gimbal lock 情况
    cy = math.cos(ry)
    if abs(cy) > 1e-6:
        rx = math.atan2(m[2][1], m[2][2])
        rz = math.atan2(m[1][0], m[0][0])
    else:
        # gimbal lock: ry = ±90°
        rx = math.atan2(-m[1][2], m[1][1])
        rz = 0.0

    return [math.degrees(rx), math.degrees(ry), math.degrees(rz)]


# ============================================================================
# 4×4 矩阵运算（Transform）
# ============================================================================

def mat4_identity() -> List[List[float]]:
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def mat4_from_translation(x: float, y: float, z: float) -> List[List[float]]:
    """从平移构建 4×4 矩阵"""
    return [
        [1.0, 0.0, 0.0, x],
        [0.0, 1.0, 0.0, y],
        [0.0, 0.0, 1.0, z],
        [0.0, 0.0, 0.0, 1.0],
    ]


def mat4_from_scale(sx: float, sy: float, sz: float) -> List[List[float]]:
    """从缩放构建 4×4 矩阵"""
    return [
        [sx, 0.0, 0.0, 0.0],
        [0.0, sy, 0.0, 0.0],
        [0.0, 0.0, sz, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def mat4_from_rotation_basis(basis: List[List[float]]) -> List[List[float]]:
    """从 3×3 旋转矩阵构建 4×4 矩阵"""
    return [
        [basis[0][0], basis[0][1], basis[0][2], 0.0],
        [basis[1][0], basis[1][1], basis[1][2], 0.0],
        [basis[2][0], basis[2][1], basis[2][2], 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def mat4_mul(a: List[List[float]], b: List[List[float]]) -> List[List[float]]:
    """4×4 矩阵乘法"""
    result = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            result[i][j] = sum(a[i][k] * b[k][j] for k in range(4))
    return result


def mat4_mul_vec(m: List[List[float]], v: List[float]) -> List[float]:
    """4×4 矩阵 × 3D 向量（w=1，返回前 3 个分量）"""
    return [
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2] + m[0][3],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2] + m[1][3],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2] + m[2][3],
    ]


def mat4_get_translation(m: List[List[float]]) -> List[float]:
    """获取 4×4 矩阵的平移分量"""
    return [m[0][3], m[1][3], m[2][3]]


def mat4_get_basis(m: List[List[float]]) -> List[List[float]]:
    """获取 4×4 矩阵的 3×3 旋转部分"""
    return [
        [m[0][0], m[0][1], m[0][2]],
        [m[1][0], m[1][1], m[1][2]],
        [m[2][0], m[2][1], m[2][2]],
    ]


def mat4_get_column(m: List[List[float]], col: int) -> List[float]:
    """获取 4×4 矩阵的指定列（前 3 个分量）"""
    return [m[0][col], m[1][col], m[2][col]]
