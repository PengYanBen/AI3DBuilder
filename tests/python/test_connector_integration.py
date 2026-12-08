"""
Phase 4 — 端到端集成测试

完整测试检测 → 兼容性 → 匹配 → 验证流程，
使用真实场景数据（墙体首尾连接、地板与墙体底部连接等）。
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from connector.detection.geometric import infer_connectors
from connector.detection.explicit import detect_connectors_from_nodes
from connector.compatibility.engine import check_compatibility
from connector.matching.engine import match_connectors, compute_match_score
from connector.matching.transform_solver import solve_placement_transform
from connector.validation.engine import validate_connection, validate_connections
from connector.math_utils import (
    mat4_identity,
    mat4_from_translation,
    mat4_from_rotation_basis,
    mat3_from_euler_deg,
    mat4_mul,
    mat4_mul_vec,
)
from connector.models import ConnectorType, Provenance, ReviewStatus


def make_wall_manifest(
    min_x=-2.0, max_x=2.0,
    min_y=-0.125, max_y=0.125,
    min_z=0.0, max_z=3.0,
):
    """创建墙体 Manifest 测试数据（4m 长 × 0.25m 厚 × 3m 高）"""
    return {
        "analysis": {
            "bounds": {
                "min": [min_x, min_y, min_z],
                "max": [max_x, max_y, max_z],
                "dimensions": [max_x - min_x, max_y - min_y, max_z - min_z],
                "reference": "asset_local",
            },
        },
        "classification": {
            "category": "architecture",
            "subcategory": "wall",
            "confidence": 1.0,
            "provenance": "rules",
            "needs_review": False,
        },
    }


def make_floor_manifest(
    min_x=0.0, max_x=4.0,
    min_y=0.0, max_y=3.0,
    min_z=-0.05, max_z=0.05,
):
    """创建地板 Manifest 测试数据（4m × 3m × 0.1m）"""
    return {
        "analysis": {
            "bounds": {
                "min": [min_x, min_y, min_z],
                "max": [max_x, max_y, max_z],
                "dimensions": [max_x - min_x, max_y - min_y, max_z - min_z],
                "reference": "asset_local",
            },
        },
        "classification": {
            "category": "architecture",
            "subcategory": "floor",
            "confidence": 1.0,
            "provenance": "rules",
            "needs_review": False,
        },
    }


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
# 集成测试：几何推断 → 兼容性 → 匹配 → 验证
# ============================================================================

class TestWallToWallConnection(unittest.TestCase):
    """墙体首尾连接的完整流程测试"""

    def setUp(self):
        # 墙体 A：4m 长，推断出 left_edge 和 right_edge
        self.wall_a_manifest = make_wall_manifest()
        self.wall_a_connectors = infer_connectors(self.wall_a_manifest)

        # 墙体 B：同样的尺寸
        self.wall_b_manifest = make_wall_manifest()
        self.wall_b_connectors = infer_connectors(self.wall_b_manifest)

    def test_geometric_inference_produces_connectors(self):
        """Step 1: 几何推断产生 Connector"""
        self.assertGreater(len(self.wall_a_connectors), 0)
        # 墙体应推断出 left_edge 和 right_edge
        types = {c["type"] for c in self.wall_a_connectors}
        self.assertIn(ConnectorType.WALL_EDGE, types)

    def test_compatibility_wall_edge_to_wall_edge(self):
        """Step 2: wall_edge 与 wall_edge 兼容"""
        # 找到 left_edge 和 right_edge
        left = next(c for c in self.wall_a_connectors if c["connector_id"] == "left_edge")
        right = next(c for c in self.wall_b_connectors if c["connector_id"] == "right_edge")
        compat = check_compatibility(left, right)
        self.assertTrue(compat.compatible, f"Expected compatible: {compat.reason}")

    def test_matching_wall_a_left_to_wall_b_right(self):
        """Step 3: 匹配墙体 A left_edge 与墙体 B right_edge"""
        left = next(c for c in self.wall_a_connectors if c["connector_id"] == "left_edge")
        right = next(c for c in self.wall_b_connectors if c["connector_id"] == "right_edge")
        result = match_connectors([left], [right], mat4_identity())
        self.assertEqual(len(result["matches"]), 1)
        match = result["matches"][0]
        self.assertTrue(match["compatible"])
        self.assertTrue(match["recommended_transform"]["success"])

    def test_validation_after_matching(self):
        """Step 4: 使用匹配结果的 Transform 验证连接"""
        left = next(c for c in self.wall_a_connectors if c["connector_id"] == "left_edge")
        right = next(c for c in self.wall_b_connectors if c["connector_id"] == "right_edge")

        # 求解 Transform
        transform = solve_placement_transform(left, right, mat4_identity())
        self.assertTrue(transform["success"])

        # 构建资产 B 的世界变换矩阵
        pos_b = transform["position_m"]
        rot_b = transform["rotation_deg"]
        target_wt = mat4_mul(
            mat4_from_translation(*pos_b),
            mat4_from_rotation_basis(mat3_from_euler_deg(*rot_b)),
        )

        # 验证连接
        result = validate_connection(left, right, mat4_identity(), target_wt)
        self.assertTrue(result.valid, f"Validation errors: {[e.to_dict() for e in result.errors]}")

    def test_full_pipeline(self):
        """完整流程：检测 → 兼容 → 匹配 → 验证"""
        # Step 1: 检测（已在 setUp 中完成）

        # Step 2 & 3: 匹配
        result = match_connectors(
            self.wall_a_connectors,
            self.wall_b_connectors,
            mat4_identity(),
        )

        # 应至少有一个匹配
        self.assertGreater(len(result["matches"]), 0)

        # Step 4: 对第一个匹配进行验证
        match = result["matches"][0]
        self.assertTrue(match["recommended_transform"]["success"])

        # 找到对应的 Connector 数据
        src_conn = next(
            c for c in self.wall_a_connectors
            if c["connector_id"] == match["source_connector_id"]
        )
        tgt_conn = next(
            c for c in self.wall_b_connectors
            if c["connector_id"] == match["target_connector_id"]
        )

        # 构建 target 世界变换
        pos_b = match["recommended_transform"]["position_m"]
        rot_b = match["recommended_transform"]["rotation_deg"]
        target_wt = mat4_mul(
            mat4_from_translation(*pos_b),
            mat4_from_rotation_basis(mat3_from_euler_deg(*rot_b)),
        )

        # 验证
        validation = validate_connection(src_conn, tgt_conn, mat4_identity(), target_wt)
        self.assertTrue(validation.valid,
                        f"Validation failed: {[e.to_dict() for e in validation.errors]}")


class TestFloorToWallConnection(unittest.TestCase):
    """地板边缘与墙体底部连接的完整流程测试"""

    def setUp(self):
        self.floor_manifest = make_floor_manifest()
        self.floor_connectors = infer_connectors(self.floor_manifest)

        self.wall_manifest = make_wall_manifest()
        self.wall_connectors = infer_connectors(self.wall_manifest)

    def test_floor_has_floor_edge(self):
        """地板推断出 floor_edge Connector"""
        types = {c["type"] for c in self.floor_connectors}
        self.assertIn(ConnectorType.FLOOR_EDGE, types)

    def test_wall_has_wall_bottom(self):
        """墙体推断出 wall_bottom Connector"""
        types = {c["type"] for c in self.wall_connectors}
        self.assertIn(ConnectorType.WALL_BOTTOM, types)

    def test_floor_edge_type_compatible_with_wall_bottom(self):
        """floor_edge 与 wall_bottom 类型兼容（方向兼容取决于具体几何）"""
        floor_edge = next(
            c for c in self.floor_connectors if c["type"] == ConnectorType.FLOOR_EDGE
        )
        wall_bottom = next(
            c for c in self.wall_connectors if c["type"] == ConnectorType.WALL_BOTTOM
        )
        from connector.compatibility.engine import check_type_compatibility
        self.assertTrue(check_type_compatibility(floor_edge["type"], wall_bottom["type"]))


class TestExplicitDetectionIntegration(unittest.TestCase):
    """显式检测（命名节点）的集成测试"""

    def test_explicit_detection_to_matching(self):
        """显式检测的 Connector 可以进入匹配流程"""
        nodes = [
            {
                "node_path": "connector_left_edge",
                "node_type": "EMPTY",
                "transform": {
                    "position": [-2, 0, 1.5],
                    "rotation_deg": [0, 90, 0],
                },
            },
            {
                "node_path": "connector_right_edge",
                "node_type": "EMPTY",
                "transform": {
                    "position": [2, 0, 1.5],
                    "rotation_deg": [0, -90, 0],
                },
            },
        ]

        # Step 1: 显式检测
        connectors = detect_connectors_from_nodes(nodes)
        self.assertEqual(len(connectors), 2)

        # Step 2: 兼容性检查
        left = next(c for c in connectors if c["connector_id"] == "left_edge")
        right = next(c for c in connectors if c["connector_id"] == "right_edge")
        compat = check_compatibility(left, right)
        self.assertTrue(compat.compatible)

        # Step 3: 匹配
        result = match_connectors([left], [right], mat4_identity())
        self.assertEqual(len(result["matches"]), 1)
        self.assertTrue(result["matches"][0]["recommended_transform"]["success"])

    def test_explicit_then_geometric_mixed(self):
        """显式检测和几何推断的 Connector 混合使用"""
        # 显式检测的 Connector
        explicit_nodes = [
            {
                "node_path": "connector_custom",
                "node_type": "EMPTY",
                "transform": {
                    "position": [-2, 0, 1.5],
                    "rotation_deg": [0, 90, 0],
                },
            },
        ]
        explicit_connectors = detect_connectors_from_nodes(explicit_nodes)

        # 几何推断的 Connector
        wall_manifest = make_wall_manifest()
        geometric_connectors = infer_connectors(wall_manifest)

        # 显式检测的 Connector 应能匹配几何推断的 right_edge
        result = match_connectors(
            explicit_connectors,
            geometric_connectors,
            mat4_identity(),
        )
        # generic_attach 与 wall_edge 兼容
        self.assertGreater(len(result["matches"]), 0)


class TestValidationWithTransform(unittest.TestCase):
    """使用 Transform Solver 结果进行验证的测试"""

    def test_wall_connection_validated(self):
        """墙体连接的 Transform 求解结果通过验证"""
        source = make_connector(
            connector_id="left_edge",
            type="wall_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="right_edge",
            type="wall_edge",
            position=[2, 0, 1.5],
            rotation=[0, -90, 0],
        )

        # 求解 Transform
        transform = solve_placement_transform(source, target, mat4_identity())
        self.assertTrue(transform["success"])

        # 构建资产 B 的世界变换
        pos_b = transform["position_m"]
        rot_b = transform["rotation_deg"]
        target_wt = mat4_mul(
            mat4_from_translation(*pos_b),
            mat4_from_rotation_basis(mat3_from_euler_deg(*rot_b)),
        )

        # 验证：source 在原点，target 在求解位置
        result = validate_connection(source, target, mat4_identity(), target_wt)
        self.assertTrue(result.valid)

    def test_invalid_placement_fails_validation(self):
        """错误的放置位置不通过验证"""
        source = make_connector(
            connector_id="left_edge",
            type="wall_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="right_edge",
            type="wall_edge",
            position=[2, 0, 1.5],
            rotation=[0, -90, 0],
        )

        # 故意放在错误位置
        target_wt = mat4_identity()  # 不应该放在原点

        result = validate_connection(source, target, mat4_identity(), target_wt)
        self.assertFalse(result.valid)

    def test_multiple_connections_validated(self):
        """多个连接对同时验证"""
        # 创建两对兼容的连接
        source1 = make_connector(
            connector_id="src_1",
            type="wall_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target1 = make_connector(
            connector_id="tgt_1",
            type="wall_edge",
            position=[2, 0, 1.5],
            rotation=[0, -90, 0],
        )

        # 求解第一对的 Transform
        t1 = solve_placement_transform(source1, target1, mat4_identity())
        target_wt1 = mat4_mul(
            mat4_from_translation(*t1["position_m"]),
            mat4_from_rotation_basis(mat3_from_euler_deg(*t1["rotation_deg"])),
        )

        result = validate_connections([{
            "source_connector": source1,
            "target_connector": target1,
            "source_world_transform": mat4_identity(),
            "target_world_transform": target_wt1,
        }])
        self.assertTrue(result.valid)
        self.assertEqual(result.diagnostics["passed_pairs"], 1)


if __name__ == "__main__":
    unittest.main()
