"""
Phase 4 Task 1 — Connector 数据模型单元测试

测试覆盖：
- 有效 Connector 创建和字段验证
- 无效 type/provenance/review_status 被拒绝
- confidence 超出范围被拒绝
- local_position/local_rotation_deg 维度验证
- connector_id 长度约束
- to_dict / from_dict 往返转换
- 可选字段（profile, compatibility_tags, notes）
"""

import sys
import os
import unittest

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", "..", "tools", "python",
    ),
)

from connector.models import (
    Connector, ConnectorType, Provenance, ReviewStatus,
)


class TestConnectorCreation(unittest.TestCase):
    """有效 Connector 创建"""

    def test_create_valid_connector(self):
        """T1: 创建有效 Connector 并验证所有字段"""
        conn = Connector(
            connector_id="left_edge",
            type=ConnectorType.WALL_EDGE,
            local_position=[-2.0, 0.0, 1.5],
            local_rotation_deg=[0.0, 90.0, 0.0],
            provenance=Provenance.MANUAL,
            confidence=1.0,
            review_status=ReviewStatus.APPROVED,
            compatibility_tags=["wall"],
            profile={"width_m": 0.25, "height_m": 3.0, "depth_m": 0.25},
            notes="left edge of wall segment",
        )
        self.assertEqual(conn.connector_id, "left_edge")
        self.assertEqual(conn.type, "wall_edge")
        self.assertEqual(conn.local_position, [-2.0, 0.0, 1.5])
        self.assertEqual(conn.local_rotation_deg, [0.0, 90.0, 0.0])
        self.assertEqual(conn.provenance, "manual")
        self.assertEqual(conn.confidence, 1.0)
        self.assertEqual(conn.review_status, "approved")
        self.assertEqual(conn.compatibility_tags, ["wall"])
        self.assertEqual(
            conn.profile, {"width_m": 0.25, "height_m": 3.0, "depth_m": 0.25}
        )
        self.assertEqual(conn.notes, "left edge of wall segment")

    def test_create_minimal_connector(self):
        """T2: 创建仅含必需字段的 Connector，可选字段默认"""
        conn = Connector(
            connector_id="top",
            type=ConnectorType.WALL_TOP,
            local_position=[0.0, 0.0, 3.0],
            local_rotation_deg=[180.0, 0.0, 0.0],
        )
        self.assertEqual(conn.provenance, Provenance.RULE_GENERATED)
        self.assertEqual(conn.confidence, 0.5)
        self.assertEqual(conn.review_status, ReviewStatus.NEEDS_REVIEW)
        self.assertIsNone(conn.compatibility_tags)
        self.assertIsNone(conn.profile)
        self.assertEqual(conn.notes, "")


class TestConnectorValidation(unittest.TestCase):
    """无效 Connector 被拒绝"""

    def test_invalid_type_rejected(self):
        """T3: 无效 type 被拒绝"""
        with self.assertRaises(ValueError) as ctx:
            Connector(
                connector_id="c1",
                type="invalid_type",
                local_position=[0, 0, 0],
                local_rotation_deg=[0, 0, 0],
            )
        self.assertIn("Invalid type", str(ctx.exception))

    def test_invalid_provenance_rejected(self):
        """T4: 无效 provenance 被拒绝"""
        with self.assertRaises(ValueError) as ctx:
            Connector(
                connector_id="c1",
                type="wall_edge",
                local_position=[0, 0, 0],
                local_rotation_deg=[0, 0, 0],
                provenance="invalid",
            )
        self.assertIn("Invalid provenance", str(ctx.exception))

    def test_invalid_review_status_rejected(self):
        """T5: 无效 review_status 被拒绝"""
        with self.assertRaises(ValueError) as ctx:
            Connector(
                connector_id="c1",
                type="wall_edge",
                local_position=[0, 0, 0],
                local_rotation_deg=[0, 0, 0],
                review_status="invalid",
            )
        self.assertIn("Invalid review_status", str(ctx.exception))

    def test_confidence_out_of_range_rejected(self):
        """T6: confidence 超出 [0, 1] 被拒绝"""
        for bad_conf in [-0.1, 1.1, 2.0]:
            with self.assertRaises(ValueError) as ctx:
                Connector(
                    connector_id="c1",
                    type="wall_edge",
                    local_position=[0, 0, 0],
                    local_rotation_deg=[0, 0, 0],
                    confidence=bad_conf,
                )
            self.assertIn("confidence", str(ctx.exception))

    def test_local_position_wrong_length_rejected(self):
        """T7: local_position 不是 3 元素被拒绝"""
        for bad_pos in [[0, 0], [0, 0, 0, 0], []]:
            with self.assertRaises(ValueError) as ctx:
                Connector(
                    connector_id="c1",
                    type="wall_edge",
                    local_position=bad_pos,
                    local_rotation_deg=[0, 0, 0],
                )
            self.assertIn("local_position", str(ctx.exception))

    def test_local_rotation_wrong_length_rejected(self):
        """T8: local_rotation_deg 不是 3 元素被拒绝"""
        with self.assertRaises(ValueError) as ctx:
            Connector(
                connector_id="c1",
                type="wall_edge",
                local_position=[0, 0, 0],
                local_rotation_deg=[0, 0],
            )
        self.assertIn("local_rotation_deg", str(ctx.exception))

    def test_empty_connector_id_rejected(self):
        """T9: connector_id 为空被拒绝"""
        with self.assertRaises(ValueError) as ctx:
            Connector(
                connector_id="",
                type="wall_edge",
                local_position=[0, 0, 0],
                local_rotation_deg=[0, 0, 0],
            )
        self.assertIn("connector_id", str(ctx.exception))

    def test_too_long_connector_id_rejected(self):
        """T10: connector_id 超过 100 字符被拒绝"""
        with self.assertRaises(ValueError) as ctx:
            Connector(
                connector_id="x" * 101,
                type="wall_edge",
                local_position=[0, 0, 0],
                local_rotation_deg=[0, 0, 0],
            )
        self.assertIn("connector_id", str(ctx.exception))


class TestConnectorSerialization(unittest.TestCase):
    """to_dict / from_dict 往返转换"""

    def test_to_dict_from_dict_roundtrip(self):
        """T11: to_dict → from_dict 往返保持数据一致"""
        original = Connector(
            connector_id="right_edge",
            type=ConnectorType.WALL_EDGE,
            local_position=[2.0, 0.0, 1.5],
            local_rotation_deg=[0.0, -90.0, 0.0],
            provenance=Provenance.MANUAL,
            confidence=1.0,
            review_status=ReviewStatus.APPROVED,
            compatibility_tags=["wall", "structural"],
            profile={"width_m": 0.25, "height_m": 3.0, "depth_m": 0.25},
            notes="right edge",
        )
        d = original.to_dict()
        restored = Connector.from_dict(d)

        self.assertEqual(restored.connector_id, original.connector_id)
        self.assertEqual(restored.type, original.type)
        self.assertEqual(restored.local_position, original.local_position)
        self.assertEqual(restored.local_rotation_deg, original.local_rotation_deg)
        self.assertEqual(restored.provenance, original.provenance)
        self.assertEqual(restored.confidence, original.confidence)
        self.assertEqual(restored.review_status, original.review_status)
        self.assertEqual(restored.compatibility_tags, original.compatibility_tags)
        self.assertEqual(restored.profile, original.profile)
        self.assertEqual(restored.notes, original.notes)

    def test_to_dict_omits_none_optional_fields(self):
        """T12: to_dict 省略 None 的可选字段"""
        conn = Connector(
            connector_id="c1",
            type="generic_attach",
            local_position=[0, 0, 0],
            local_rotation_deg=[0, 0, 0],
        )
        d = conn.to_dict()
        self.assertNotIn("compatibility_tags", d)
        self.assertNotIn("profile", d)
        self.assertNotIn("notes", d)

    def test_from_dict_with_defaults(self):
        """T13: from_dict 对缺失字段使用默认值"""
        d = {
            "connector_id": "c1",
            "type": "wall_edge",
            "local_position": [0, 0, 0],
            "local_rotation_deg": [0, 0, 0],
        }
        conn = Connector.from_dict(d)
        self.assertEqual(conn.provenance, Provenance.RULE_GENERATED)
        self.assertEqual(conn.confidence, 0.5)
        self.assertEqual(conn.review_status, ReviewStatus.NEEDS_REVIEW)
        self.assertIsNone(conn.compatibility_tags)
        self.assertIsNone(conn.profile)


class TestConnectorTypeConstants(unittest.TestCase):
    """ConnectorType / Provenance / ReviewStatus 常量"""

    def test_all_types_defined(self):
        """T14: 所有 9 种 Connector 类型已定义"""
        expected = {
            "wall_edge", "wall_top", "wall_bottom", "door_opening",
            "window_opening", "floor_edge", "roof_edge", "road_edge",
            "generic_attach",
        }
        self.assertEqual(ConnectorType.ALL, expected)

    def test_all_provenances_defined(self):
        """T15: 所有 3 种 Provenance 已定义"""
        self.assertEqual(
            Provenance.ALL,
            {"manual", "rule_generated", "ai_suggested"},
        )

    def test_all_review_statuses_defined(self):
        """T16: 所有 4 种 ReviewStatus 已定义"""
        self.assertEqual(
            ReviewStatus.ALL,
            {"unreviewed", "needs_review", "approved", "rejected"},
        )


if __name__ == "__main__":
    unittest.main()
