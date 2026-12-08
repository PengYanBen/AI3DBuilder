"""
Phase 4 Task 2 — Connector 几何推断测试

测试 geometric.py 的 infer_connectors() 函数，
验证墙体、地板、屋顶的 Connector 推断逻辑，
以及边界情况和异常输入的处理。
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from connector.detection.geometric import infer_connectors, _is_valid_bounds, _compute_axis_values
from connector.detection.rules import INFERENCE_RULES, get_rules_for_subcategory
from connector.repository import validate_connector_data
from connector.models import Provenance, ReviewStatus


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
    """创建地板 Manifest 测试数据（4m × 3m × 0.1m 厚）"""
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


def make_roof_manifest(
    min_x=0.0, max_x=4.0,
    min_y=0.0, max_y=3.0,
    min_z=3.0, max_z=3.5,
):
    """创建屋顶 Manifest 测试数据"""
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
            "subcategory": "roof",
            "confidence": 1.0,
            "provenance": "rules",
            "needs_review": False,
        },
    }


class TestWallInference(unittest.TestCase):
    """墙体几何推断测试"""

    def setUp(self):
        self.manifest = make_wall_manifest()
        self.connectors = infer_connectors(self.manifest)

    def test_wall_generates_four_connectors(self):
        """墙体推断应生成 4 个 Connector（left_edge, right_edge, top_edge, bottom_edge）"""
        self.assertEqual(len(self.connectors), 4)
        ids = [c["connector_id"] for c in self.connectors]
        self.assertEqual(sorted(ids), ["bottom_edge", "left_edge", "right_edge", "top_edge"])

    def test_wall_left_edge_position(self):
        """wall_edge left: 位置在 min_x, mid_y, mid_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "left_edge")
        self.assertAlmostEqual(conn["local_position"][0], -2.0, places=6)  # min_x
        self.assertAlmostEqual(conn["local_position"][1], 0.0, places=6)   # mid_y
        self.assertAlmostEqual(conn["local_position"][2], 1.5, places=6)   # mid_z

    def test_wall_left_edge_rotation(self):
        """wall_edge left: rotation = [0, 90, 0]，法线朝 -X（向外）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "left_edge")
        self.assertEqual(conn["local_rotation_deg"], [0.0, 90.0, 0.0])

    def test_wall_right_edge_position(self):
        """wall_edge right: 位置在 max_x, mid_y, mid_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "right_edge")
        self.assertAlmostEqual(conn["local_position"][0], 2.0, places=6)   # max_x
        self.assertAlmostEqual(conn["local_position"][1], 0.0, places=6)   # mid_y
        self.assertAlmostEqual(conn["local_position"][2], 1.5, places=6)   # mid_z

    def test_wall_right_edge_rotation(self):
        """wall_edge right: rotation = [0, -90, 0]，法线朝 +X（向外）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "right_edge")
        self.assertEqual(conn["local_rotation_deg"], [0.0, -90.0, 0.0])

    def test_wall_top_edge_position(self):
        """wall_top: 位置在 mid_x, mid_y, max_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "top_edge")
        self.assertAlmostEqual(conn["local_position"][0], 0.0, places=6)   # mid_x
        self.assertAlmostEqual(conn["local_position"][1], 0.0, places=6)   # mid_y
        self.assertAlmostEqual(conn["local_position"][2], 3.0, places=6)   # max_z

    def test_wall_top_edge_rotation(self):
        """wall_top: rotation = [180, 0, 0]，法线朝 +Z（向上）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "top_edge")
        self.assertEqual(conn["local_rotation_deg"], [180.0, 0.0, 0.0])

    def test_wall_bottom_edge_position(self):
        """wall_bottom: 位置在 mid_x, mid_y, min_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "bottom_edge")
        self.assertAlmostEqual(conn["local_position"][0], 0.0, places=6)   # mid_x
        self.assertAlmostEqual(conn["local_position"][1], 0.0, places=6)   # mid_y
        self.assertAlmostEqual(conn["local_position"][2], 0.0, places=6)   # min_z

    def test_wall_bottom_edge_rotation(self):
        """wall_bottom: rotation = [0, 0, 0]，法线朝 -Z（向下）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "bottom_edge")
        self.assertEqual(conn["local_rotation_deg"], [0.0, 0.0, 0.0])

    def test_wall_connector_types(self):
        """墙体推断的 Connector 类型应正确"""
        type_map = {c["connector_id"]: c["type"] for c in self.connectors}
        self.assertEqual(type_map["left_edge"], "wall_edge")
        self.assertEqual(type_map["right_edge"], "wall_edge")
        self.assertEqual(type_map["top_edge"], "wall_top")
        self.assertEqual(type_map["bottom_edge"], "wall_bottom")

    def test_wall_compatibility_tags(self):
        """墙体推断的 Connector 应包含 ["wall"] 标签"""
        for conn in self.connectors:
            self.assertEqual(conn["compatibility_tags"], ["wall"])


class TestFloorInference(unittest.TestCase):
    """地板几何推断测试"""

    def setUp(self):
        self.manifest = make_floor_manifest()
        self.connectors = infer_connectors(self.manifest)

    def test_floor_generates_four_connectors(self):
        """地板推断应生成 4 个 Connector（4 条边缘）"""
        self.assertEqual(len(self.connectors), 4)
        ids = [c["connector_id"] for c in self.connectors]
        self.assertEqual(sorted(ids), ["edge_x_neg", "edge_x_pos", "edge_y_neg", "edge_y_pos"])

    def test_floor_edge_x_neg_position(self):
        """floor_edge x_neg: 位置在 min_x, mid_y, mid_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_x_neg")
        self.assertAlmostEqual(conn["local_position"][0], 0.0, places=6)   # min_x
        self.assertAlmostEqual(conn["local_position"][1], 1.5, places=6)   # mid_y
        self.assertAlmostEqual(conn["local_position"][2], 0.0, places=6)   # mid_z

    def test_floor_edge_x_neg_rotation(self):
        """floor_edge x_neg: rotation = [0, 90, 0]，法线朝 -X（向外）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_x_neg")
        self.assertEqual(conn["local_rotation_deg"], [0.0, 90.0, 0.0])

    def test_floor_edge_x_pos_position(self):
        """floor_edge x_pos: 位置在 max_x, mid_y, mid_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_x_pos")
        self.assertAlmostEqual(conn["local_position"][0], 4.0, places=6)   # max_x
        self.assertAlmostEqual(conn["local_position"][1], 1.5, places=6)   # mid_y
        self.assertAlmostEqual(conn["local_position"][2], 0.0, places=6)   # mid_z

    def test_floor_edge_x_pos_rotation(self):
        """floor_edge x_pos: rotation = [0, -90, 0]，法线朝 +X（向外）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_x_pos")
        self.assertEqual(conn["local_rotation_deg"], [0.0, -90.0, 0.0])

    def test_floor_edge_y_neg_position(self):
        """floor_edge y_neg: 位置在 mid_x, min_y, mid_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_y_neg")
        self.assertAlmostEqual(conn["local_position"][0], 2.0, places=6)   # mid_x
        self.assertAlmostEqual(conn["local_position"][1], 0.0, places=6)   # min_y
        self.assertAlmostEqual(conn["local_position"][2], 0.0, places=6)   # mid_z

    def test_floor_edge_y_neg_rotation(self):
        """floor_edge y_neg: rotation = [-90, 0, 0]，法线朝 -Y（向外）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_y_neg")
        self.assertEqual(conn["local_rotation_deg"], [-90.0, 0.0, 0.0])

    def test_floor_edge_y_pos_position(self):
        """floor_edge y_pos: 位置在 mid_x, max_y, mid_z"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_y_pos")
        self.assertAlmostEqual(conn["local_position"][0], 2.0, places=6)   # mid_x
        self.assertAlmostEqual(conn["local_position"][1], 3.0, places=6)   # max_y
        self.assertAlmostEqual(conn["local_position"][2], 0.0, places=6)   # mid_z

    def test_floor_edge_y_pos_rotation(self):
        """floor_edge y_pos: rotation = [90, 0, 0]，法线朝 +Y（向外）"""
        conn = next(c for c in self.connectors if c["connector_id"] == "edge_y_pos")
        self.assertEqual(conn["local_rotation_deg"], [90.0, 0.0, 0.0])

    def test_floor_all_types_are_floor_edge(self):
        """地板推断的所有 Connector 类型应为 floor_edge"""
        for conn in self.connectors:
            self.assertEqual(conn["type"], "floor_edge")

    def test_floor_compatibility_tags(self):
        """地板推断的 Connector 应包含 ["floor"] 标签"""
        for conn in self.connectors:
            self.assertEqual(conn["compatibility_tags"], ["floor"])


class TestRoofInference(unittest.TestCase):
    """屋顶几何推断测试"""

    def setUp(self):
        self.manifest = make_roof_manifest()
        self.connectors = infer_connectors(self.manifest)

    def test_roof_generates_one_connector(self):
        """屋顶推断应生成 1 个 Connector（bottom_edge）"""
        self.assertEqual(len(self.connectors), 1)
        self.assertEqual(self.connectors[0]["connector_id"], "bottom_edge")

    def test_roof_bottom_edge_position(self):
        """roof_edge bottom: 位置在 mid_x, mid_y, min_z"""
        conn = self.connectors[0]
        self.assertAlmostEqual(conn["local_position"][0], 2.0, places=6)   # mid_x
        self.assertAlmostEqual(conn["local_position"][1], 1.5, places=6)   # mid_y
        self.assertAlmostEqual(conn["local_position"][2], 3.0, places=6)   # min_z

    def test_roof_bottom_edge_rotation(self):
        """roof_edge bottom: rotation = [0, 0, 0]，法线朝 -Z（向下）"""
        conn = self.connectors[0]
        self.assertEqual(conn["local_rotation_deg"], [0.0, 0.0, 0.0])

    def test_roof_connector_type(self):
        """屋顶推断的 Connector 类型应为 roof_edge"""
        self.assertEqual(self.connectors[0]["type"], "roof_edge")

    def test_roof_compatibility_tags(self):
        """屋顶推断的 Connector 应包含 ["roof"] 标签"""
        self.assertEqual(self.connectors[0]["compatibility_tags"], ["roof"])


class TestProvenanceAndConfidence(unittest.TestCase):
    """推断结果的 provenance、confidence、review_status 语义验证"""

    def setUp(self):
        self.manifest = make_wall_manifest()
        self.connectors = infer_connectors(self.manifest)

    def test_provenance_is_rule_generated(self):
        """所有推断结果的 provenance 必须为 'rule_generated'"""
        for conn in self.connectors:
            self.assertEqual(conn["provenance"], Provenance.RULE_GENERATED)

    def test_confidence_less_than_one(self):
        """所有推断结果的 confidence 必须 < 1.0"""
        for conn in self.connectors:
            self.assertLess(conn["confidence"], 1.0)

    def test_confidence_non_negative(self):
        """所有推断结果的 confidence 必须 >= 0.0"""
        for conn in self.connectors:
            self.assertGreaterEqual(conn["confidence"], 0.0)

    def test_review_status_is_needs_review(self):
        """所有推断结果的 review_status 必须为 'needs_review'"""
        for conn in self.connectors:
            self.assertEqual(conn["review_status"], ReviewStatus.NEEDS_REVIEW)


class TestValidationCompatibility(unittest.TestCase):
    """推断结果必须通过 validate_connector_data 验证"""

    def test_wall_connectors_pass_validation(self):
        """墙体推断的 Connector 必须通过 validate_connector_data"""
        connectors = infer_connectors(make_wall_manifest())
        for conn in connectors:
            validate_connector_data(conn)  # 不抛异常即通过

    def test_floor_connectors_pass_validation(self):
        """地板推断的 Connector 必须通过 validate_connector_data"""
        connectors = infer_connectors(make_floor_manifest())
        for conn in connectors:
            validate_connector_data(conn)

    def test_roof_connectors_pass_validation(self):
        """屋顶推断的 Connector 必须通过 validate_connector_data"""
        connectors = infer_connectors(make_roof_manifest())
        for conn in connectors:
            validate_connector_data(conn)


class TestEdgeCases(unittest.TestCase):
    """边界情况和异常输入处理"""

    def test_missing_analysis_returns_empty(self):
        """缺少 analysis 字段 → 返回空列表"""
        manifest = {"classification": {"subcategory": "wall"}}
        self.assertEqual(infer_connectors(manifest), [])

    def test_missing_bounds_returns_empty(self):
        """缺少 bounds 字段 → 返回空列表"""
        manifest = {
            "analysis": {},
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_missing_classification_returns_empty(self):
        """缺少 classification 字段 → 返回空列表"""
        manifest = {
            "analysis": {"bounds": {"min": [0, 0, 0], "max": [1, 1, 1]}},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_missing_subcategory_returns_empty(self):
        """缺少 subcategory 字段 → 返回空列表"""
        manifest = {
            "analysis": {"bounds": {"min": [0, 0, 0], "max": [1, 1, 1]}},
            "classification": {},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_empty_subcategory_returns_empty(self):
        """subcategory 为空字符串 → 返回空列表"""
        manifest = {
            "analysis": {"bounds": {"min": [0, 0, 0], "max": [1, 1, 1]}},
            "classification": {"subcategory": ""},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_unknown_subcategory_returns_empty(self):
        """未知 subcategory → 返回空列表"""
        manifest = {
            "analysis": {"bounds": {"min": [0, 0, 0], "max": [1, 1, 1]}},
            "classification": {"subcategory": "furniture"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_empty_geometry_returns_empty(self):
        """空几何（dimensions 全为 0）→ 返回空列表"""
        manifest = {
            "analysis": {
                "bounds": {"min": [0, 0, 0], "max": [0, 0, 0], "dimensions": [0, 0, 0]},
            },
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_min_greater_than_max_returns_empty(self):
        """bounds min > max → 返回空列表"""
        manifest = {
            "analysis": {
                "bounds": {"min": [2, 2, 2], "max": [1, 1, 1]},
            },
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_nan_in_bounds_returns_empty(self):
        """bounds 包含 NaN → 返回空列表"""
        manifest = {
            "analysis": {
                "bounds": {"min": [float("nan"), 0, 0], "max": [1, 1, 1]},
            },
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_infinity_in_bounds_returns_empty(self):
        """bounds 包含 Infinity → 返回空列表"""
        manifest = {
            "analysis": {
                "bounds": {"min": [0, 0, 0], "max": [float("inf"), 1, 1]},
            },
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_boolean_in_bounds_returns_empty(self):
        """bounds 包含布尔值 → 返回空列表"""
        manifest = {
            "analysis": {
                "bounds": {"min": [True, 0, 0], "max": [1, 1, 1]},
            },
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_bounds_not_dict_returns_empty(self):
        """bounds 不是 dict → 返回空列表"""
        manifest = {
            "analysis": {"bounds": "invalid"},
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_bounds_min_not_list_returns_empty(self):
        """bounds.min 不是 list → 返回空列表"""
        manifest = {
            "analysis": {"bounds": {"min": "invalid", "max": [1, 1, 1]}},
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_bounds_wrong_length_returns_empty(self):
        """bounds.min/max 不是 3 元素 → 返回空列表"""
        manifest = {
            "analysis": {"bounds": {"min": [0, 0], "max": [1, 1, 1]}},
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_analysis_not_dict_returns_empty(self):
        """analysis 不是 dict → 返回空列表"""
        manifest = {
            "analysis": "invalid",
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])

    def test_classification_not_dict_returns_empty(self):
        """classification 不是 dict → 返回空列表"""
        manifest = {
            "analysis": {"bounds": {"min": [0, 0, 0], "max": [1, 1, 1]}},
            "classification": "invalid",
        }
        self.assertEqual(infer_connectors(manifest), [])


class TestNonStandardDimensions(unittest.TestCase):
    """非标准尺寸资产的推断测试"""

    def test_thin_wall_inference(self):
        """薄墙体（厚度 0.05m）仍应正常推断"""
        manifest = make_wall_manifest(min_y=-0.025, max_y=0.025)
        connectors = infer_connectors(manifest)
        self.assertEqual(len(connectors), 4)
        # mid_y 应为 0
        for conn in connectors:
            if conn["connector_id"] in ("left_edge", "right_edge", "top_edge", "bottom_edge"):
                self.assertAlmostEqual(conn["local_position"][1], 0.0, places=6)

    def test_short_wall_inference(self):
        """矮墙体（高度 0.5m）仍应正常推断"""
        manifest = make_wall_manifest(min_z=0.0, max_z=0.5)
        connectors = infer_connectors(manifest)
        self.assertEqual(len(connectors), 4)
        # mid_z 应为 0.25
        left = next(c for c in connectors if c["connector_id"] == "left_edge")
        self.assertAlmostEqual(left["local_position"][2], 0.25, places=6)

    def test_offset_wall_inference(self):
        """偏移原点的墙体（min_x=10, max_x=14）仍应正常推断"""
        manifest = make_wall_manifest(min_x=10.0, max_x=14.0)
        connectors = infer_connectors(manifest)
        self.assertEqual(len(connectors), 4)
        left = next(c for c in connectors if c["connector_id"] == "left_edge")
        self.assertAlmostEqual(left["local_position"][0], 10.0, places=6)
        right = next(c for c in connectors if c["connector_id"] == "right_edge")
        self.assertAlmostEqual(right["local_position"][0], 14.0, places=6)

    def test_degenerate_flat_wall(self):
        """退化情况：墙体某个维度为 0（如厚度为 0）→ 不应推断"""
        manifest = make_wall_manifest(min_y=0, max_y=0)  # 厚度为 0
        connectors = infer_connectors(manifest)
        # 厚度为 0 但其他维度不为 0，dimensions 不全为 0，仍可推断
        # bounds 有效（min <= max，dimensions 不全为 0）
        self.assertEqual(len(connectors), 4)

    def test_completely_degenerate_returns_empty(self):
        """完全退化（所有维度为 0）→ 返回空列表"""
        manifest = {
            "analysis": {
                "bounds": {"min": [5, 5, 5], "max": [5, 5, 5], "dimensions": [0, 0, 0]},
            },
            "classification": {"subcategory": "wall"},
        }
        self.assertEqual(infer_connectors(manifest), [])


class TestRulesModule(unittest.TestCase):
    """rules.py 模块测试"""

    def test_wall_rules_exist(self):
        """wall 子类型有推断规则"""
        rules = get_rules_for_subcategory("wall")
        self.assertIsNotNone(rules)
        self.assertEqual(len(rules), 4)

    def test_floor_rules_exist(self):
        """floor 子类型有推断规则"""
        rules = get_rules_for_subcategory("floor")
        self.assertIsNotNone(rules)
        self.assertEqual(len(rules), 4)

    def test_roof_rules_exist(self):
        """roof 子类型有推断规则"""
        rules = get_rules_for_subcategory("roof")
        self.assertIsNotNone(rules)
        self.assertEqual(len(rules), 1)

    def test_unknown_subcategory_returns_none(self):
        """未知子类型返回 None"""
        self.assertIsNone(get_rules_for_subcategory("furniture"))
        self.assertIsNone(get_rules_for_subcategory(""))
        self.assertIsNone(get_rules_for_subcategory("unknown"))

    def test_all_rules_have_required_fields(self):
        """每条规则必须包含 connector_id, type, position_axes, rotation_deg"""
        for subcategory, rules in INFERENCE_RULES.items():
            for rule in rules:
                self.assertIn("connector_id", rule, f"{subcategory} rule missing connector_id")
                self.assertIn("type", rule, f"{subcategory} rule missing type")
                self.assertIn("position_axes", rule, f"{subcategory} rule missing position_axes")
                self.assertIn("rotation_deg", rule, f"{subcategory} rule missing rotation_deg")
                self.assertEqual(len(rule["position_axes"]), 3)
                self.assertEqual(len(rule["rotation_deg"]), 3)

    def test_position_axes_values_valid(self):
        """position_axes 的值只能是 'min', 'mid', 'max'"""
        valid_axes = {"min", "mid", "max"}
        for rules in INFERENCE_RULES.values():
            for rule in rules:
                for axis in rule["position_axes"]:
                    self.assertIn(axis, valid_axes)

    def test_all_connector_types_are_valid(self):
        """规则中定义的 Connector 类型必须是 Schema 合法枚举值"""
        from connector.models import ConnectorType
        for rules in INFERENCE_RULES.values():
            for rule in rules:
                self.assertIn(rule["type"], ConnectorType.ALL)


class TestIsValidBounds(unittest.TestCase):
    """_is_valid_bounds 辅助函数测试"""

    def test_valid_bounds(self):
        """正常的 bounds 应通过验证"""
        bounds = {"min": [0, 0, 0], "max": [1, 1, 1]}
        self.assertTrue(_is_valid_bounds(bounds))

    def test_none_bounds(self):
        """None bounds 不通过"""
        self.assertFalse(_is_valid_bounds(None))

    def test_missing_min(self):
        """缺少 min 不通过"""
        self.assertFalse(_is_valid_bounds({"max": [1, 1, 1]}))

    def test_missing_max(self):
        """缺少 max 不通过"""
        self.assertFalse(_is_valid_bounds({"min": [0, 0, 0]}))

    def test_min_not_list(self):
        """min 不是 list 不通过"""
        self.assertFalse(_is_valid_bounds({"min": "bad", "max": [1, 1, 1]}))

    def test_wrong_length(self):
        """长度不为 3 不通过"""
        self.assertFalse(_is_valid_bounds({"min": [0, 0], "max": [1, 1, 1]}))

    def test_min_greater_than_max(self):
        """min > max 不通过"""
        self.assertFalse(_is_valid_bounds({"min": [2, 0, 0], "max": [1, 1, 1]}))

    def test_all_zero_dimensions(self):
        """dimensions 全为 0 不通过"""
        self.assertFalse(_is_valid_bounds({"min": [5, 5, 5], "max": [5, 5, 5]}))

    def test_nan_in_bounds(self):
        """NaN 不通过"""
        self.assertFalse(_is_valid_bounds({"min": [float("nan"), 0, 0], "max": [1, 1, 1]}))

    def test_inf_in_bounds(self):
        """Infinity 不通过"""
        self.assertFalse(_is_valid_bounds({"min": [0, 0, 0], "max": [float("inf"), 1, 1]}))

    def test_bool_in_bounds(self):
        """布尔值不通过"""
        self.assertFalse(_is_valid_bounds({"min": [True, 0, 0], "max": [1, 1, 1]}))

    def test_min_equal_max_partial(self):
        """部分轴 min==max 但其他轴不同 → 通过"""
        bounds = {"min": [0, 5, 0], "max": [1, 5, 1]}
        self.assertTrue(_is_valid_bounds(bounds))


class TestComputeAxisValues(unittest.TestCase):
    """_compute_axis_values 辅助函数测试"""

    def test_compute_mid_values(self):
        """mid 值应为 min/max 的平均"""
        bounds = {"min": [-2.0, -0.125, 0.0], "max": [2.0, 0.125, 3.0]}
        result = _compute_axis_values(bounds)
        self.assertAlmostEqual(result["mid"][0], 0.0, places=6)
        self.assertAlmostEqual(result["mid"][1], 0.0, places=6)
        self.assertAlmostEqual(result["mid"][2], 1.5, places=6)

    def test_min_and_max_preserved(self):
        """min 和 max 值应原样保留"""
        bounds = {"min": [1, 2, 3], "max": [4, 5, 6]}
        result = _compute_axis_values(bounds)
        self.assertEqual(result["min"], [1, 2, 3])
        self.assertEqual(result["max"], [4, 5, 6])


if __name__ == "__main__":
    unittest.main()
