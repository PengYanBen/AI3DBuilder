"""
Phase 4 Task 5 — Connector Validation Engine 测试

测试 validate_connection() 和 validate_connections()，
验证位置重合、方向满足、尺寸容差、重复占用等检查项。
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from connector.validation.engine import (
    validate_connection,
    validate_connections,
    ValidationResult,
    ValidationWarning,
    ValidationError,
    _compute_connector_world_position,
    _compute_connector_world_normal,
)
from connector.math_utils import (
    mat4_identity,
    mat4_from_translation,
    mat4_from_rotation_basis,
    mat3_from_euler_deg,
    mat4_mul,
)


def make_connector(
    connector_id="test", type="wall_edge",
    position=None, rotation=None,
    tags=None, profile=None,
    provenance="manual", confidence=1.0, review_status="approved",
):
    data = {
        "connector_id": connector_id,
        "type": type,
        "local_position": position or [0, 0, 0],
        "local_rotation_deg": rotation or [0, 0, 0],
        "provenance": provenance,
        "confidence": confidence,
        "review_status": review_status,
    }
    if tags:
        data["compatibility_tags"] = tags
    if profile:
        data["profile"] = profile
    return data


# ============================================================================
# 辅助函数测试
# ============================================================================

class TestComputeWorldPosition(unittest.TestCase):

    def test_identity_transform(self):
        conn = make_connector(position=[1, 2, 3])
        pos = _compute_connector_world_position(conn, mat4_identity())
        self.assertAlmostEqual(pos[0], 1.0)
        self.assertAlmostEqual(pos[1], 2.0)
        self.assertAlmostEqual(pos[2], 3.0)

    def test_translated_transform(self):
        conn = make_connector(position=[1, 0, 0])
        wt = mat4_from_translation(10, 5, 0)
        pos = _compute_connector_world_position(conn, wt)
        self.assertAlmostEqual(pos[0], 11.0)
        self.assertAlmostEqual(pos[1], 5.0)
        self.assertAlmostEqual(pos[2], 0.0)


class TestComputeWorldNormal(unittest.TestCase):

    def test_default_rotation(self):
        """默认旋转 [0,0,0]，法线 = -Z = [0, 0, -1]"""
        conn = make_connector(rotation=[0, 0, 0])
        normal = _compute_connector_world_normal(conn, mat4_identity())
        self.assertAlmostEqual(normal[0], 0.0, places=4)
        self.assertAlmostEqual(normal[1], 0.0, places=4)
        self.assertAlmostEqual(normal[2], -1.0, places=4)

    def test_rotated_90_y(self):
        """旋转 [0,90,0]，法线 = -Z 旋转后"""
        conn = make_connector(rotation=[0, 90, 0])
        normal = _compute_connector_world_normal(conn, mat4_identity())
        # R_y(90) × [0,0,-1] = [-sin(90), 0, -cos(90)] = [-1, 0, 0]
        self.assertAlmostEqual(normal[0], -1.0, places=4)
        self.assertAlmostEqual(normal[1], 0.0, places=4)
        self.assertAlmostEqual(normal[2], 0.0, places=4)


# ============================================================================
# validate_connection 测试
# ============================================================================

class TestValidateConnection(unittest.TestCase):

    def test_valid_connection(self):
        """位置重合 + 方向相反 = valid"""
        source = make_connector(
            connector_id="src",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[-2, 0, 1.5],
            rotation=[0, -90, 0],
        )
        # 两者在同一位置，法线相反
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertTrue(result.valid)
        self.assertEqual(len(result.errors), 0)

    def test_position_mismatch(self):
        """位置差距超过容差"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[1, 0, 0],
            rotation=[0, 180, 0],
        )
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertFalse(result.valid)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0].code, "POSITION_MISMATCH")

    def test_position_within_tolerance(self):
        """位置差距在容差内"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[0.01, 0, 0],
            rotation=[0, 180, 0],
        )
        result = validate_connection(
            source, target, mat4_identity(), mat4_identity(),
            position_tolerance=0.02,
        )
        self.assertTrue(result.valid)

    def test_direction_mismatch(self):
        """法线方向不相反"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],  # 法线 [0,0,-1]
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 0, 0],  # 法线 [0,0,-1]，同向不是反向
        )
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertFalse(result.valid)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0].code, "DIRECTION_MISMATCH")

    def test_direction_opposite_valid(self):
        """法线方向相反（dot ≈ -1）"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],  # 法线 [0,0,-1]
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 180, 0],  # 法线 [0,0,1]，相反
        )
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertTrue(result.valid)

    def test_size_warning(self):
        """尺寸差异超过容差产生 Warning（不影响 valid）"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
            profile={"width_m": 5.0, "height_m": 3.0, "depth_m": 0.25},
        )
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertTrue(result.valid)  # Warning 不影响 valid
        self.assertGreater(len(result.warnings), 0)
        self.assertEqual(result.warnings[0].code, "SIZE_TOLERANCE_EXCEEDED")

    def test_size_within_tolerance_no_warning(self):
        """尺寸差异在容差内不产生 Warning"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
            profile={"width_m": 4.02, "height_m": 3.0, "depth_m": 0.25},
        )
        result = validate_connection(
            source, target, mat4_identity(), mat4_identity(),
            size_tolerance=0.05,
        )
        self.assertTrue(result.valid)
        self.assertEqual(len(result.warnings), 0)

    def test_no_profile_no_size_warning(self):
        """没有 profile 时不产生尺寸 Warning"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertTrue(result.valid)
        self.assertEqual(len(result.warnings), 0)

    def test_multiple_errors(self):
        """同时有位置和方向错误"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[1, 0, 0],
            rotation=[0, 0, 0],
        )
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertFalse(result.valid)
        self.assertEqual(len(result.errors), 2)
        codes = {e.code for e in result.errors}
        self.assertIn("POSITION_MISMATCH", codes)
        self.assertIn("DIRECTION_MISMATCH", codes)

    def test_diagnostics_present(self):
        """验证结果包含 diagnostics"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertIn("position_distance_m", result.diagnostics)
        self.assertIn("normal_dot", result.diagnostics)
        self.assertIn("source_pos", result.diagnostics)
        self.assertIn("target_pos", result.diagnostics)

    def test_world_transform_applied(self):
        """验证使用世界变换矩阵的正确性"""
        source = make_connector(
            connector_id="src",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[-2, 0, 1.5],
            rotation=[0, -90, 0],
        )
        # 资产 A 在原点，资产 B 也在原点
        # source 世界位置 = [-2, 0, 1.5]
        # target 世界位置 = [-2, 0, 1.5]
        # 位置重合，方向相反
        result = validate_connection(source, target, mat4_identity(), mat4_identity())
        self.assertTrue(result.valid)


# ============================================================================
# validate_connections 测试
# ============================================================================

class TestValidateConnections(unittest.TestCase):

    def test_empty_pairs(self):
        result = validate_connections([])
        self.assertTrue(result.valid)
        self.assertEqual(result.diagnostics["checked_pairs"], 0)

    def test_single_valid_pair(self):
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        result = validate_connections([{
            "source_connector": source,
            "target_connector": target,
            "source_world_transform": mat4_identity(),
            "target_world_transform": mat4_identity(),
        }])
        self.assertTrue(result.valid)
        self.assertEqual(result.diagnostics["checked_pairs"], 1)
        self.assertEqual(result.diagnostics["passed_pairs"], 1)
        self.assertEqual(result.diagnostics["failed_pairs"], 0)

    def test_single_invalid_pair(self):
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[1, 0, 0],
            rotation=[0, 0, 0],
        )
        result = validate_connections([{
            "source_connector": source,
            "target_connector": target,
            "source_world_transform": mat4_identity(),
            "target_world_transform": mat4_identity(),
        }])
        self.assertFalse(result.valid)
        self.assertEqual(result.diagnostics["failed_pairs"], 1)

    def test_duplicate_occupancy(self):
        """同一 Connector 被多个匹配占用"""
        source = make_connector(
            connector_id="src_1",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target1 = make_connector(
            connector_id="tgt_1",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        target2 = make_connector(
            connector_id="tgt_2",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        result = validate_connections([
            {
                "source_connector": source,
                "target_connector": target1,
                "source_world_transform": mat4_identity(),
                "target_world_transform": mat4_identity(),
            },
            {
                "source_connector": source,  # 同一 source 被占用两次
                "target_connector": target2,
                "source_world_transform": mat4_identity(),
                "target_world_transform": mat4_identity(),
            },
        ])
        self.assertFalse(result.valid)
        # 应有 DUPLICATE_OCCUPANCY 错误
        dup_errors = [e for e in result.errors if e.code == "DUPLICATE_OCCUPANCY"]
        self.assertGreater(len(dup_errors), 0)

    def test_mixed_valid_invalid(self):
        """混合有效和无效连接对"""
        # 有效对
        source1 = make_connector(
            connector_id="src_1",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target1 = make_connector(
            connector_id="tgt_1",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        # 无效对（位置不匹配）
        source2 = make_connector(
            connector_id="src_2",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target2 = make_connector(
            connector_id="tgt_2",
            position=[1, 0, 0],
            rotation=[0, 180, 0],
        )
        result = validate_connections([
            {
                "source_connector": source1,
                "target_connector": target1,
                "source_world_transform": mat4_identity(),
                "target_world_transform": mat4_identity(),
            },
            {
                "source_connector": source2,
                "target_connector": target2,
                "source_world_transform": mat4_identity(),
                "target_world_transform": mat4_identity(),
            },
        ])
        self.assertFalse(result.valid)
        self.assertEqual(result.diagnostics["checked_pairs"], 2)
        self.assertEqual(result.diagnostics["passed_pairs"], 1)
        self.assertEqual(result.diagnostics["failed_pairs"], 1)

    def test_warnings_collected(self):
        """多个 Warning 被收集"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
            profile={"width_m": 5.0, "height_m": 3.0, "depth_m": 0.25},
        )
        result = validate_connections([{
            "source_connector": source,
            "target_connector": target,
            "source_world_transform": mat4_identity(),
            "target_world_transform": mat4_identity(),
        }])
        self.assertTrue(result.valid)  # Warning 不影响 valid
        self.assertGreater(len(result.warnings), 0)


# ============================================================================
# 数据结构测试
# ============================================================================

class TestValidationDataStructures(unittest.TestCase):

    def test_validation_warning_to_dict(self):
        w = ValidationWarning(code="SIZE_TOLERANCE_EXCEEDED",
                              connector_id="c1",
                              message="size diff too large")
        d = w.to_dict()
        self.assertEqual(d["code"], "SIZE_TOLERANCE_EXCEEDED")
        self.assertEqual(d["connector_id"], "c1")
        self.assertEqual(d["message"], "size diff too large")

    def test_validation_error_to_dict(self):
        e = ValidationError(code="POSITION_MISMATCH",
                            connector_id="c1",
                            message="position too far")
        d = e.to_dict()
        self.assertEqual(d["code"], "POSITION_MISMATCH")
        self.assertEqual(d["connector_id"], "c1")
        self.assertEqual(d["message"], "position too far")

    def test_validation_result_to_dict(self):
        r = ValidationResult(
            valid=True,
            warnings=[ValidationWarning("W1", "c1", "warn")],
            errors=[],
            diagnostics={"checked_pairs": 1},
        )
        d = r.to_dict()
        self.assertTrue(d["valid"])
        self.assertEqual(len(d["warnings"]), 1)
        self.assertEqual(len(d["errors"]), 0)
        self.assertEqual(d["diagnostics"]["checked_pairs"], 1)

    def test_validation_result_defaults(self):
        r = ValidationResult(valid=True)
        self.assertEqual(r.warnings, [])
        self.assertEqual(r.errors, [])
        self.assertEqual(r.diagnostics, {})


if __name__ == "__main__":
    unittest.main()
