"""
Phase 4 Task 2-5 — Connector Compatibility Engine 测试

测试类型兼容矩阵、方向兼容判断、尺寸兼容判断、标签兼容判断、综合兼容性判断。
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from connector.compatibility.engine import (
    check_type_compatibility,
    check_direction_compatibility,
    check_size_compatibility,
    check_tag_compatibility,
    check_compatibility,
    CompatibilityResult,
    _euler_to_normal,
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


class TestTypeCompatibility(unittest.TestCase):

    def test_wall_edge_with_wall_edge(self):
        self.assertTrue(check_type_compatibility("wall_edge", "wall_edge"))

    def test_wall_edge_with_wall_top(self):
        self.assertFalse(check_type_compatibility("wall_edge", "wall_top"))

    def test_wall_edge_with_wall_bottom(self):
        self.assertFalse(check_type_compatibility("wall_edge", "wall_bottom"))

    def test_wall_top_with_floor_edge(self):
        self.assertTrue(check_type_compatibility("wall_top", "floor_edge"))

    def test_wall_top_with_roof_edge(self):
        self.assertTrue(check_type_compatibility("wall_top", "roof_edge"))

    def test_wall_bottom_with_floor_edge(self):
        self.assertTrue(check_type_compatibility("wall_bottom", "floor_edge"))

    def test_door_opening_with_door_opening(self):
        self.assertTrue(check_type_compatibility("door_opening", "door_opening"))

    def test_door_opening_with_wall_edge(self):
        self.assertFalse(check_type_compatibility("door_opening", "wall_edge"))

    def test_generic_attach_with_all(self):
        for t in ["wall_edge", "wall_top", "wall_bottom", "door_opening",
                  "window_opening", "floor_edge", "roof_edge", "road_edge",
                  "generic_attach"]:
            self.assertTrue(check_type_compatibility("generic_attach", t))

    def test_all_with_generic_attach(self):
        for t in ["wall_edge", "wall_top", "wall_bottom", "door_opening",
                  "window_opening", "floor_edge", "roof_edge", "road_edge"]:
            self.assertTrue(check_type_compatibility(t, "generic_attach"))

    def test_unknown_type(self):
        self.assertFalse(check_type_compatibility("unknown", "wall_edge"))
        self.assertFalse(check_type_compatibility("wall_edge", "unknown"))


class TestDirectionCompatibility(unittest.TestCase):

    def test_opposite_normals_compatible(self):
        self.assertTrue(check_direction_compatibility([0, 90, 0], [0, -90, 0]))

    def test_same_normals_incompatible(self):
        self.assertFalse(check_direction_compatibility([0, 90, 0], [0, 90, 0]))

    def test_wall_top_wall_bottom_compatible(self):
        self.assertTrue(check_direction_compatibility([180, 0, 0], [0, 0, 0]))

    def test_within_tolerance(self):
        self.assertTrue(check_direction_compatibility([0, 89, 0], [0, -90, 0]))

    def test_beyond_tolerance(self):
        self.assertFalse(check_direction_compatibility([0, 85, 0], [0, -90, 0]))

    def test_zero_rotation_both(self):
        self.assertFalse(check_direction_compatibility([0, 0, 0], [0, 0, 0]))


class TestSizeCompatibility(unittest.TestCase):

    def test_both_no_profile(self):
        ok, _ = check_size_compatibility(None, None)
        self.assertTrue(ok)

    def test_one_no_profile(self):
        ok, _ = check_size_compatibility({"width_m": 0.25}, None)
        self.assertTrue(ok)

    def test_exact_match(self):
        ok, _ = check_size_compatibility(
            {"width_m": 0.25, "height_m": 3.0},
            {"width_m": 0.25, "height_m": 3.0},
        )
        self.assertTrue(ok)

    def test_within_tolerance(self):
        ok, _ = check_size_compatibility(
            {"width_m": 0.25},
            {"width_m": 0.28},
        )
        self.assertTrue(ok)

    def test_exceeds_tolerance(self):
        ok, reason = check_size_compatibility(
            {"width_m": 0.25},
            {"width_m": 0.35},
        )
        self.assertFalse(ok)
        self.assertIn("size mismatch", reason)

    def test_missing_dimension_skipped(self):
        ok, _ = check_size_compatibility(
            {"width_m": 0.25},
            {"height_m": 3.0},
        )
        self.assertTrue(ok)


class TestTagCompatibility(unittest.TestCase):

    def test_both_no_tags(self):
        ok, _ = check_tag_compatibility(None, None)
        self.assertTrue(ok)

    def test_one_no_tags(self):
        ok, _ = check_tag_compatibility(["wall"], None)
        self.assertTrue(ok)

    def test_common_tag(self):
        ok, _ = check_tag_compatibility(["wall", "exterior"], ["wall", "interior"])
        self.assertTrue(ok)

    def test_no_common_tag(self):
        ok, reason = check_tag_compatibility(["exterior"], ["interior"])
        self.assertFalse(ok)
        self.assertIn("no common", reason)


class TestFullCompatibility(unittest.TestCase):

    def test_compatible_pair(self):
        source = make_connector("left", "wall_edge", rotation=[0, 90, 0], tags=["wall"])
        target = make_connector("right", "wall_edge", rotation=[0, -90, 0], tags=["wall"])
        result = check_compatibility(source, target)
        self.assertTrue(result.compatible)
        self.assertEqual(result.reason, "all checks passed")

    def test_type_incompatible(self):
        source = make_connector("left", "wall_edge")
        target = make_connector("top", "wall_top")
        result = check_compatibility(source, target)
        self.assertFalse(result.compatible)
        self.assertEqual(result.reason, "type_incompatible")

    def test_direction_incompatible(self):
        source = make_connector("left", "wall_edge", rotation=[0, 90, 0])
        target = make_connector("right", "wall_edge", rotation=[0, 90, 0])
        result = check_compatibility(source, target)
        self.assertFalse(result.compatible)
        self.assertEqual(result.reason, "direction_incompatible")

    def test_size_incompatible(self):
        source = make_connector("left", "wall_edge", rotation=[0, 90, 0],
                                profile={"width_m": 0.25})
        target = make_connector("right", "wall_edge", rotation=[0, -90, 0],
                                profile={"width_m": 0.50})
        result = check_compatibility(source, target)
        self.assertFalse(result.compatible)
        self.assertEqual(result.reason, "size_incompatible")

    def test_tag_incompatible(self):
        source = make_connector("left", "wall_edge", rotation=[0, 90, 0], tags=["exterior"])
        target = make_connector("right", "wall_edge", rotation=[0, -90, 0], tags=["interior"])
        result = check_compatibility(source, target)
        self.assertFalse(result.compatible)
        self.assertEqual(result.reason, "tag_incompatible")

    def test_generic_attach_compatible(self):
        source = make_connector("attach", "generic_attach", rotation=[0, 90, 0])
        target = make_connector("edge", "wall_edge", rotation=[0, -90, 0])
        result = check_compatibility(source, target)
        self.assertTrue(result.compatible)


class TestEulerToNormal(unittest.TestCase):

    def test_zero_rotation(self):
        n = _euler_to_normal([0, 0, 0])
        self.assertAlmostEqual(n[0], 0, places=6)
        self.assertAlmostEqual(n[1], 0, places=6)
        self.assertAlmostEqual(n[2], -1, places=6)

    def test_y_90(self):
        n = _euler_to_normal([0, 90, 0])
        self.assertAlmostEqual(n[0], -1, places=6)
        self.assertAlmostEqual(n[1], 0, places=6)
        self.assertAlmostEqual(n[2], 0, places=6)

    def test_y_neg_90(self):
        n = _euler_to_normal([0, -90, 0])
        self.assertAlmostEqual(n[0], 1, places=6)
        self.assertAlmostEqual(n[1], 0, places=6)
        self.assertAlmostEqual(n[2], 0, places=6)

    def test_x_180(self):
        n = _euler_to_normal([180, 0, 0])
        self.assertAlmostEqual(n[0], 0, places=6)
        self.assertAlmostEqual(n[1], 0, places=6)
        self.assertAlmostEqual(n[2], 1, places=6)


if __name__ == "__main__":
    unittest.main()
