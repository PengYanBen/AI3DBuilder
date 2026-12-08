"""
Phase 4 Task 4 — Connector Matching Engine 测试

测试 Matching Score 计算、Transform Solver、匹配引擎 match_connectors()。
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from connector.matching.engine import (
    compute_match_score,
    _score_size,
    _score_tags,
    _score_type,
    _score_provenance,
    _score_confidence,
    match_connectors,
    MatchResult,
    WEIGHT_SIZE,
    WEIGHT_TAGS,
    WEIGHT_TYPE,
    WEIGHT_PROVENANCE,
    WEIGHT_CONFIDENCE,
)
from connector.matching.transform_solver import solve_placement_transform
from connector.math_utils import mat4_identity, mat4_from_translation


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
# Matching Score 测试
# ============================================================================

class TestScoreSize(unittest.TestCase):

    def test_identical_profiles(self):
        source = {"profile": {"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25}}
        target = {"profile": {"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25}}
        self.assertAlmostEqual(_score_size(source, target), 1.0)

    def test_no_profile(self):
        source = {}
        target = {}
        self.assertAlmostEqual(_score_size(source, target), 0.5)

    def test_one_profile_missing(self):
        source = {"profile": {"width_m": 4.0}}
        target = {}
        self.assertAlmostEqual(_score_size(source, target), 0.5)

    def test_small_difference(self):
        source = {"profile": {"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25}}
        target = {"profile": {"width_m": 4.02, "height_m": 3.0, "depth_m": 0.25}}
        # diff = 0.02, tolerance = 0.05, score = 1 - 0.02/0.05 = 0.6
        self.assertAlmostEqual(_score_size(source, target), 0.6, places=2)

    def test_large_difference(self):
        source = {"profile": {"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25}}
        target = {"profile": {"width_m": 5.0, "height_m": 3.0, "depth_m": 0.25}}
        # diff = 1.0 >> tolerance, score = 0.0
        self.assertAlmostEqual(_score_size(source, target), 0.0)

    def test_partial_dimensions(self):
        source = {"profile": {"width_m": 4.0}}
        target = {"profile": {"width_m": 4.0}}
        # Only width_m present, diff = 0, score = 1.0
        self.assertAlmostEqual(_score_size(source, target), 1.0)

    def test_min_score_across_dimensions(self):
        source = {"profile": {"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25}}
        target = {"profile": {"width_m": 4.0, "height_m": 3.5, "depth_m": 0.25}}
        # height diff = 0.5 >> tolerance → score = 0 for that dim
        self.assertAlmostEqual(_score_size(source, target), 0.0)


class TestScoreTags(unittest.TestCase):

    def test_identical_tags(self):
        source = {"compatibility_tags": ["exterior", "load_bearing"]}
        target = {"compatibility_tags": ["exterior", "load_bearing"]}
        self.assertAlmostEqual(_score_tags(source, target), 1.0)

    def test_no_tags(self):
        source = {}
        target = {}
        self.assertAlmostEqual(_score_tags(source, target), 0.5)

    def test_one_tag_missing(self):
        source = {"compatibility_tags": ["exterior"]}
        target = {}
        self.assertAlmostEqual(_score_tags(source, target), 0.5)

    def test_partial_overlap(self):
        source = {"compatibility_tags": ["exterior", "load_bearing"]}
        target = {"compatibility_tags": ["exterior", "decorative"]}
        # common = 1, max_len = 2, score = 0.5
        self.assertAlmostEqual(_score_tags(source, target), 0.5)

    def test_no_overlap(self):
        source = {"compatibility_tags": ["exterior"]}
        target = {"compatibility_tags": ["interior"]}
        self.assertAlmostEqual(_score_tags(source, target), 0.0)


class TestScoreType(unittest.TestCase):

    def test_non_generic_match(self):
        source = {"type": "wall_edge"}
        target = {"type": "wall_edge"}
        self.assertAlmostEqual(_score_type(source, target), 1.0)

    def test_source_generic(self):
        source = {"type": "generic_attach"}
        target = {"type": "wall_edge"}
        self.assertAlmostEqual(_score_type(source, target), 0.3)

    def test_target_generic(self):
        source = {"type": "wall_edge"}
        target = {"type": "generic_attach"}
        self.assertAlmostEqual(_score_type(source, target), 0.3)

    def test_both_generic(self):
        source = {"type": "generic_attach"}
        target = {"type": "generic_attach"}
        self.assertAlmostEqual(_score_type(source, target), 0.3)


class TestScoreProvenance(unittest.TestCase):

    def test_both_manual(self):
        source = {"provenance": "manual"}
        target = {"provenance": "manual"}
        self.assertAlmostEqual(_score_provenance(source, target), 1.0)

    def test_both_rule_generated(self):
        source = {"provenance": "rule_generated"}
        target = {"provenance": "rule_generated"}
        self.assertAlmostEqual(_score_provenance(source, target), 0.7)

    def test_both_ai_suggested(self):
        source = {"provenance": "ai_suggested"}
        target = {"provenance": "ai_suggested"}
        self.assertAlmostEqual(_score_provenance(source, target), 0.4)

    def test_mixed(self):
        source = {"provenance": "manual"}
        target = {"provenance": "ai_suggested"}
        self.assertAlmostEqual(_score_provenance(source, target), 0.4)

    def test_unknown_provenance(self):
        source = {"provenance": "unknown"}
        target = {"provenance": "manual"}
        self.assertAlmostEqual(_score_provenance(source, target), 0.5)


class TestScoreConfidence(unittest.TestCase):

    def test_both_high(self):
        source = {"confidence": 1.0}
        target = {"confidence": 1.0}
        self.assertAlmostEqual(_score_confidence(source, target), 1.0)

    def test_min(self):
        source = {"confidence": 0.8}
        target = {"confidence": 0.3}
        self.assertAlmostEqual(_score_confidence(source, target), 0.3)

    def test_default(self):
        source = {}
        target = {}
        self.assertAlmostEqual(_score_confidence(source, target), 0.5)


class TestComputeMatchScore(unittest.TestCase):

    def test_perfect_match(self):
        source = make_connector(
            type="wall_edge",
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
            tags=["exterior"],
            provenance="manual",
            confidence=1.0,
        )
        target = make_connector(
            type="wall_edge",
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
            tags=["exterior"],
            provenance="manual",
            confidence=1.0,
        )
        score = compute_match_score(source, target)
        self.assertAlmostEqual(score, 1.0)

    def test_weighted_sum(self):
        """验证权重组合：所有维度中等得分"""
        source = make_connector(
            type="generic_attach",
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
            tags=["exterior"],
            provenance="rule_generated",
            confidence=0.7,
        )
        target = make_connector(
            type="generic_attach",
            profile={"width_m": 4.02, "height_m": 3.0, "depth_m": 0.25},
            tags=["exterior", "load_bearing"],
            provenance="rule_generated",
            confidence=0.7,
        )
        score = compute_match_score(source, target)
        # size: 0.6, tags: 0.5, type: 0.3, provenance: 0.7, confidence: 0.7
        expected = (
            WEIGHT_SIZE * 0.6 + WEIGHT_TAGS * 0.5 + WEIGHT_TYPE * 0.3
            + WEIGHT_PROVENANCE * 0.7 + WEIGHT_CONFIDENCE * 0.7
        )
        self.assertAlmostEqual(score, expected, places=4)

    def test_score_clamped_to_1(self):
        """分数不超过 1.0"""
        source = make_connector(confidence=2.0)
        target = make_connector(confidence=2.0)
        score = compute_match_score(source, target)
        self.assertLessEqual(score, 1.0)

    def test_score_clamped_to_0(self):
        """分数不低于 0.0"""
        source = make_connector(type="generic_attach", confidence=0.0)
        target = make_connector(type="generic_attach", confidence=0.0)
        score = compute_match_score(source, target)
        self.assertGreaterEqual(score, 0.0)


# ============================================================================
# Transform Solver 测试
# ============================================================================

class TestSolvePlacementTransform(unittest.TestCase):

    def test_identity_transform(self):
        """source 和 target 都在原点，无旋转"""
        source = make_connector(
            connector_id="src",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target = make_connector(
            connector_id="tgt",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        result = solve_placement_transform(source, target, mat4_identity())
        self.assertTrue(result["success"])
        self.assertAlmostEqual(result["position_m"][0], 0.0, places=4)
        self.assertAlmostEqual(result["position_m"][1], 0.0, places=4)
        self.assertAlmostEqual(result["position_m"][2], 0.0, places=4)

    def test_wall_edge_connection(self):
        """
        墙体 A left_edge (pos=[-2,0,1.5], rot=[0,90,0]) 与
        墙体 B right_edge (pos=[2,0,1.5], rot=[0,-90,0]) 匹配。
        资产 A 放在原点（identity world transform）。
        预期：资产 B 需要放在 [-4, 0, 0]。
        """
        source = make_connector(
            connector_id="left_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="right_edge",
            position=[2, 0, 1.5],
            rotation=[0, -90, 0],
        )
        result = solve_placement_transform(source, target, mat4_identity())
        self.assertTrue(result["success"])
        self.assertAlmostEqual(result["position_m"][0], -4.0, places=2)
        self.assertAlmostEqual(result["position_m"][1], 0.0, places=2)
        self.assertAlmostEqual(result["position_m"][2], 0.0, places=2)

    def test_source_world_transform_applied(self):
        """source 资产有世界变换时，target 放置位置应考虑该变换"""
        source = make_connector(
            connector_id="left_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="right_edge",
            position=[2, 0, 1.5],
            rotation=[0, -90, 0],
        )
        # 资产 A 放在 [10, 0, 0]
        source_wt = mat4_from_translation(10, 0, 0)
        result = solve_placement_transform(source, target, source_wt)
        self.assertTrue(result["success"])
        # 预期 B 放在 [10-4, 0, 0] = [6, 0, 0]
        self.assertAlmostEqual(result["position_m"][0], 6.0, places=1)
        self.assertAlmostEqual(result["position_m"][1], 0.0, places=1)
        self.assertAlmostEqual(result["position_m"][2], 0.0, places=1)

    def test_result_has_required_fields(self):
        source = make_connector(position=[0, 0, 0], rotation=[0, 0, 0])
        target = make_connector(position=[0, 0, 0], rotation=[0, 0, 0])
        result = solve_placement_transform(source, target, mat4_identity())
        self.assertIn("position_m", result)
        self.assertIn("rotation_deg", result)
        self.assertIn("scale", result)
        self.assertIn("success", result)
        self.assertEqual(result["scale"], [1.0, 1.0, 1.0])

    def test_rotation_deg_is_3_elements(self):
        source = make_connector(position=[0, 0, 0], rotation=[0, 0, 0])
        target = make_connector(position=[0, 0, 0], rotation=[0, 0, 0])
        result = solve_placement_transform(source, target, mat4_identity())
        self.assertEqual(len(result["rotation_deg"]), 3)


# ============================================================================
# MatchResult 数据结构测试
# ============================================================================

class TestMatchResult(unittest.TestCase):

    def test_to_dict(self):
        mr = MatchResult(
            source_connector_id="src_1",
            target_connector_id="tgt_1",
            compatible=True,
            match_score=0.85,
            recommended_transform={"position_m": [1, 2, 3]},
            match_reasons=["type_ok", "direction_ok"],
        )
        d = mr.to_dict()
        self.assertEqual(d["source_connector_id"], "src_1")
        self.assertEqual(d["target_connector_id"], "tgt_1")
        self.assertTrue(d["compatible"])
        self.assertAlmostEqual(d["match_score"], 0.85)
        self.assertEqual(d["recommended_transform"], {"position_m": [1, 2, 3]})
        self.assertEqual(d["match_reasons"], ["type_ok", "direction_ok"])
        self.assertEqual(d["reject_reason"], "")

    def test_rejected_to_dict(self):
        mr = MatchResult(
            source_connector_id="src_1",
            target_connector_id="tgt_1",
            compatible=False,
            reject_reason="type_incompatible",
        )
        d = mr.to_dict()
        self.assertFalse(d["compatible"])
        self.assertEqual(d["reject_reason"], "type_incompatible")
        self.assertIsNone(d["recommended_transform"])

    def test_default_match_reasons(self):
        mr = MatchResult("s", "t", True)
        self.assertEqual(mr.match_reasons, [])


# ============================================================================
# match_connectors 引擎测试
# ============================================================================

class TestMatchConnectors(unittest.TestCase):

    def test_empty_inputs(self):
        result = match_connectors([], [], mat4_identity())
        self.assertEqual(result["matches"], [])
        self.assertEqual(result["rejected"], [])

    def test_compatible_pair_matched(self):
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
        result = match_connectors([source], [target], mat4_identity())
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(len(result["rejected"]), 0)
        match = result["matches"][0]
        self.assertEqual(match["source_connector_id"], "left_edge")
        self.assertEqual(match["target_connector_id"], "right_edge")
        self.assertTrue(match["compatible"])
        self.assertIn("recommended_transform", match)
        self.assertTrue(match["recommended_transform"]["success"])

    def test_incompatible_type_rejected(self):
        source = make_connector(
            connector_id="wall_1",
            type="wall_edge",
            position=[0, 0, 0],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="floor_1",
            type="floor_edge",
            position=[0, 0, 0],
            rotation=[0, -90, 0],
        )
        result = match_connectors([source], [target], mat4_identity())
        self.assertEqual(len(result["matches"]), 0)
        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["rejected"][0]["reject_reason"], "type_incompatible")

    def test_incompatible_direction_rejected(self):
        """两个 wall_edge 但法线方向不相反"""
        source = make_connector(
            connector_id="wall_left",
            type="wall_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="wall_left2",
            type="wall_edge",
            position=[2, 0, 1.5],
            rotation=[0, 90, 0],  # 同方向，不是相反
        )
        result = match_connectors([source], [target], mat4_identity())
        self.assertEqual(len(result["matches"]), 0)
        self.assertEqual(len(result["rejected"]), 1)

    def test_multiple_pairs_sorted_by_score(self):
        """多个匹配按 match_score 降序排序"""
        # 高分匹配：完全一致的 profile + manual provenance
        source1 = make_connector(
            connector_id="src_perfect",
            type="wall_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
            tags=["exterior"],
            provenance="manual",
            confidence=1.0,
        )
        # 低分匹配：generic_attach + ai_suggested
        source2 = make_connector(
            connector_id="src_generic",
            type="generic_attach",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
            provenance="ai_suggested",
            confidence=0.4,
        )
        target = make_connector(
            connector_id="tgt",
            type="wall_edge",
            position=[2, 0, 1.5],
            rotation=[0, -90, 0],
            profile={"width_m": 4.0, "height_m": 3.0, "depth_m": 0.25},
            tags=["exterior"],
            provenance="manual",
            confidence=1.0,
        )
        result = match_connectors([source1, source2], [target], mat4_identity())
        self.assertEqual(len(result["matches"]), 2)
        # 高分在前
        self.assertGreaterEqual(
            result["matches"][0]["match_score"],
            result["matches"][1]["match_score"]
        )
        self.assertEqual(result["matches"][0]["source_connector_id"], "src_perfect")

    def test_generic_attach_matches_all(self):
        """generic_attach 与所有类型兼容"""
        source = make_connector(
            connector_id="gen",
            type="generic_attach",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        targets = [
            make_connector(connector_id="t1", type="wall_edge",
                           position=[0, 0, 0], rotation=[0, 180, 0]),
            make_connector(connector_id="t2", type="floor_edge",
                           position=[0, 0, 0], rotation=[0, 180, 0]),
            make_connector(connector_id="t3", type="door_opening",
                           position=[0, 0, 0], rotation=[0, 180, 0]),
        ]
        result = match_connectors([source], targets, mat4_identity())
        self.assertEqual(len(result["matches"]), 3)

    def test_mixed_matches_and_rejections(self):
        """部分匹配部分拒绝"""
        source = make_connector(
            connector_id="wall_edge_1",
            type="wall_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        targets = [
            # 兼容
            make_connector(connector_id="compatible_1",
                           type="wall_edge",
                           position=[2, 0, 1.5],
                           rotation=[0, -90, 0]),
            # 类型不兼容
            make_connector(connector_id="incompatible_type",
                           type="floor_edge",
                           position=[2, 0, 1.5],
                           rotation=[0, -90, 0]),
        ]
        result = match_connectors([source], targets, mat4_identity())
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(len(result["rejected"]), 1)

    def test_match_has_reasons(self):
        """匹配结果包含 match_reasons"""
        source = make_connector(
            connector_id="src",
            type="wall_edge",
            position=[-2, 0, 1.5],
            rotation=[0, 90, 0],
        )
        target = make_connector(
            connector_id="tgt",
            type="wall_edge",
            position=[2, 0, 1.5],
            rotation=[0, -90, 0],
        )
        result = match_connectors([source], [target], mat4_identity())
        match = result["matches"][0]
        self.assertTrue(len(match["match_reasons"]) > 0)
        self.assertIn("type_ok", match["match_reasons"])
        self.assertIn("direction_ok", match["match_reasons"])


if __name__ == "__main__":
    unittest.main()
