"""
Phase 5 Final Hardening — 6 项修复的测试覆盖

测试覆盖：
1. 修复1: connector_constraints 多目标模块处理
2. 修复2: 缺失资产不能生成 Placement
3. 修复3: Scale 变换参与世界变换
4. 修复4: Recipe Schema 验证完整性
5. 修复5: Composition ID 稳定性
6. 修复6: Connector 占用身份用 module_id+connector_id
"""

import json
import os
import sys
import tempfile
import shutil
import math
import unittest

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", "..", "tools", "python",
    ),
)

from recipe.models import (
    Recipe, RecipeModule, Placement, ConnectorConstraint,
    PlacementMode, ModuleRole,
)
from recipe.exceptions import RecipeValidationError
from recipe.schema import validate_recipe_data
from recipe.repository import RecipeRepository
from recipe.composer import SceneComposer
from recipe.composition_result import (
    CompositionResult, CompositionStatus, ConnectionStatus,
)
from connector.math_utils import mat4_from_scale, mat4_identity, mat4_mul
from manifest_repository import ManifestRepository
from manifest_writer import create_manifest_record


# ========================================================================
# 复用 test_recipe_composer 的辅助函数
# ========================================================================

def _set_classification(record, subcategory):
    record["classification"]["category"] = "architecture"
    record["classification"]["subcategory"] = subcategory
    record["classification"]["confidence"] = 1.0
    record["classification"]["provenance"] = "rules"
    record["classification"]["needs_review"] = False
    return record


def make_wall_manifest(manifest_repo, suffix="a", sha_prefix="a",
                       dimensions=(4.0, 0.25, 3.0)):
    dx, dy, dz = dimensions
    analysis = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {
            "up_axis": "+Z", "forward_axis": "-Y",
            "unit": "meter", "bounds_reference": "asset_local",
        },
        "source_root_transform": {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        },
        "bounds": {
            "min": [-dx / 2, -dy / 2, 0.0],
            "max": [dx / 2, dy / 2, dz],
            "dimensions": [dx, dy, dz],
        },
        "mesh_count": 1, "node_count": 2, "collision_node_count": 0,
        "nodes": [{"name": "Wall", "vertex_count": 24, "face_count": 12}],
        "materials": [{"name": "Material", "alpha_mode": "OPAQUE", "texture_count": 0}],
        "warnings": [],
    }
    record = create_manifest_record(
        library_id="test_lib",
        relative_path=f"models/wall_{suffix}.glb",
        extension=".glb",
        sha256=sha_prefix * 64,
        file_size_bytes=1024,
        analysis_result=analysis,
    )
    _set_classification(record, "wall")
    manifest_repo.crud.create(record)
    return record["asset_id"]


def make_wall_connectors(dimensions=(4.0, 0.25, 3.0)):
    dx, dy, dz = dimensions
    return [
        {
            "connector_id": "left_edge",
            "type": "wall_edge",
            "local_position": [-dx / 2, 0.0, dz / 2],
            "local_rotation_deg": [0.0, 90.0, 0.0],
            "provenance": "manual", "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["wall"],
            "profile": {"width_m": dy, "height_m": dz, "depth_m": 0.2},
        },
        {
            "connector_id": "right_edge",
            "type": "wall_edge",
            "local_position": [dx / 2, 0.0, dz / 2],
            "local_rotation_deg": [0.0, -90.0, 0.0],
            "provenance": "manual", "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["wall"],
            "profile": {"width_m": dy, "height_m": dz, "depth_m": 0.2},
        },
        {
            "connector_id": "bottom_edge",
            "type": "wall_bottom",
            "local_position": [0.0, 0.0, 0.0],
            "local_rotation_deg": [0.0, 0.0, 0.0],
            "provenance": "manual", "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["wall"],
            "profile": {"width_m": dx, "height_m": dy, "depth_m": 0.2},
        },
    ]


def add_connectors(manifest_repo, asset_id, connectors):
    manifest_repo.crud.update(asset_id, {"connectors": connectors})


class TestEnvironment:
    """测试环境：临时目录 + Repositories"""

    def __init__(self):
        self.tmpdir = tempfile.mkdtemp(prefix="phase5_hardening_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.recipe_dir = os.path.join(self.tmpdir, "recipes")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        os.makedirs(self.recipe_dir, exist_ok=True)
        self.manifest_repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.manifest_repo.init()
        self.recipe_repo = RecipeRepository(self.recipe_dir, self.db_path)
        self.recipe_repo.init()
        self.composer = SceneComposer(self.recipe_repo, self.manifest_repo)

    def cleanup(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def create_wall(self, suffix="a", sha_prefix="a"):
        wid = make_wall_manifest(self.manifest_repo, suffix, sha_prefix)
        add_connectors(self.manifest_repo, wid, make_wall_connectors())
        return wid


# ========================================================================
# 修复1: connector_constraints 多目标模块处理
# ========================================================================

class TestFix1MultiTargetModule(unittest.TestCase):
    """修复1: 每个 connector_constraint 使用自己的 target_module_id"""

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_multi_target_constraints_use_own_world_transform(self):
        """
        模块 C 有两个 constraints：
        - constraint 1 → target_module_id=wall_a
        - constraint 2 → target_module_id=wall_b

        每个 constraint 应使用自己 target_module 的世界变换，
        而不是统一使用第一个 constraint 的 target_module。
        """
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")
        wall_c_id = self.env.create_wall("c", "c")

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_multi_target_v1",
            "display_name": "Multi Target Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "wall_a",
            "modules": [
                {
                    "module_id": "wall_a",
                    "asset_id": wall_a_id,
                    "placement": {
                        "mode": "explicit",
                        "position_m": [0.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
                {
                    "module_id": "wall_b",
                    "asset_id": wall_b_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_a",
                        "target_connector_id": "right_edge",
                    }],
                },
                {
                    "module_id": "wall_c",
                    "asset_id": wall_c_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [
                        {
                            "source_connector_id": "left_edge",
                            "target_module_id": "wall_b",
                            "target_connector_id": "right_edge",
                        },
                    ],
                },
            ],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_multi_target_v1")

        # Wall C 应通过 wall_b 的 right_edge 连接，位置在 wall_b 右侧
        self.assertEqual(result.status, CompositionStatus.SUCCESS)
        self.assertEqual(len(result.placements), 3)
        # Wall C 的 X 位置应约为 8.0（wall_a at 0, wall_b at 4, wall_c at 8）
        self.assertAlmostEqual(result.placements[2].position[0], 8.0, places=0)

    def test_constraint_fallback_to_next_target(self):
        """
        如果第一个 constraint 的 target module 的 Connector 已被占用，
        应尝试下一个 constraint（指向不同的 target module）。
        """
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")
        wall_c_id = self.env.create_wall("c", "c")
        wall_d_id = self.env.create_wall("d", "d")

        # wall_b 连接到 wall_a 的 right_edge（占用 wall_a.right_edge）
        # wall_c 也想连接到 wall_a 的 right_edge（已被占用）
        # 但 wall_c 还有第二个 constraint 指向 wall_b 的 right_edge
        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_fallback_v1",
            "display_name": "Fallback Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "wall_a",
            "modules": [
                {
                    "module_id": "wall_a",
                    "asset_id": wall_a_id,
                    "placement": {
                        "mode": "explicit",
                        "position_m": [0.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
                {
                    "module_id": "wall_b",
                    "asset_id": wall_b_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_a",
                        "target_connector_id": "right_edge",
                    }],
                },
                {
                    "module_id": "wall_c",
                    "asset_id": wall_c_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [
                        {
                            # 第一个 constraint: wall_a.right_edge 已被 wall_b 占用
                            "source_connector_id": "left_edge",
                            "target_module_id": "wall_a",
                            "target_connector_id": "right_edge",
                        },
                        {
                            # 第二个 constraint: wall_b.right_edge 可用
                            "source_connector_id": "left_edge",
                            "target_module_id": "wall_b",
                            "target_connector_id": "right_edge",
                        },
                    ],
                },
            ],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_fallback_v1")

        # Wall C 应通过第二个 constraint 成功连接到 wall_b
        self.assertEqual(len(result.placements), 3)
        self.assertEqual(result.placements[2].module_id, "wall_c")
        # Wall C 的位置应在 wall_b 右侧 (X ≈ 8)
        self.assertAlmostEqual(result.placements[2].position[0], 8.0, places=0)


# ========================================================================
# 修复2: 缺失资产不能生成 Placement
# ========================================================================

class TestFix2MissingAssetNoPlacement(unittest.TestCase):
    """修复2: 缺失资产的模块不生成 Placement"""

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_missing_asset_module_skipped(self):
        """缺失资产的模块被跳过，不生成 Placement"""
        wall_a_id = self.env.create_wall("a", "a")

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_missing_skip_v1",
            "display_name": "Missing Asset Skip Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "wall_a",
            "modules": [
                {
                    "module_id": "wall_a",
                    "asset_id": wall_a_id,
                    "placement": {
                        "mode": "explicit",
                        "position_m": [0.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
                {
                    "module_id": "wall_missing",
                    "asset_id": "nonexistent_asset_id_001",
                    "placement": {
                        "mode": "explicit",
                        "position_m": [5.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
            ],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_missing_skip_v1")

        # 只有 wall_a 被放置，wall_missing 被跳过
        self.assertEqual(len(result.placements), 1)
        self.assertEqual(result.placements[0].module_id, "wall_a")
        # 应有 ASSET_NOT_FOUND 错误
        self.assertTrue(any(i.code == "ASSET_NOT_FOUND" for i in result.issues))

    def test_missing_asset_does_not_block_other_modules(self):
        """缺失资产的模块不影响其他模块的组合"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_missing_noblock_v1",
            "display_name": "Missing Asset No Block Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "wall_a",
            "modules": [
                {
                    "module_id": "wall_a",
                    "asset_id": wall_a_id,
                    "placement": {
                        "mode": "explicit",
                        "position_m": [0.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
                {
                    "module_id": "wall_missing",
                    "asset_id": "nonexistent_asset_id_002",
                    "placement": {
                        "mode": "explicit",
                        "position_m": [10.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
                {
                    "module_id": "wall_b",
                    "asset_id": wall_b_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_a",
                        "target_connector_id": "right_edge",
                    }],
                },
            ],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_missing_noblock_v1")

        # wall_a 和 wall_b 应成功组合，wall_missing 被跳过
        self.assertEqual(len(result.placements), 2)
        placed_ids = {p.module_id for p in result.placements}
        self.assertIn("wall_a", placed_ids)
        self.assertIn("wall_b", placed_ids)
        self.assertNotIn("wall_missing", placed_ids)


# ========================================================================
# 修复3: Scale 变换参与世界变换
# ========================================================================

class TestFix3ScaleTransform(unittest.TestCase):
    """修复3: Scale 变换参与世界变换矩阵"""

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_mat4_from_scale_function(self):
        """mat4_from_scale 函数生成正确的缩放矩阵"""
        s = mat4_from_scale(2.0, 3.0, 4.0)
        self.assertEqual(s[0][0], 2.0)
        self.assertEqual(s[1][1], 3.0)
        self.assertEqual(s[2][2], 4.0)
        self.assertEqual(s[3][3], 1.0)
        # 非对角元素应为 0
        self.assertEqual(s[0][1], 0.0)
        self.assertEqual(s[1][0], 0.0)

    def test_explicit_scale_in_world_transform(self):
        """explicit placement 的 scale 出现在 world_transform 中"""
        wall_id = self.env.create_wall()

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_scale_explicit_v1",
            "display_name": "Scale Explicit Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "m1",
            "modules": [{
                "module_id": "m1",
                "asset_id": wall_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [0.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                    "scale": [2.0, 3.0, 4.0],
                },
                "role": "wall",
            }],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_scale_explicit_v1")

        self.assertEqual(len(result.placements), 1)
        wt = result.placements[0].world_transform
        self.assertIsNotNone(wt)

        # world_transform = T * R * S = I * I * S = S
        # 对角元素应反映 scale
        self.assertAlmostEqual(wt[0][0], 2.0, places=5)
        self.assertAlmostEqual(wt[1][1], 3.0, places=5)
        self.assertAlmostEqual(wt[2][2], 4.0, places=5)

    def test_explicit_scale_with_translation(self):
        """scale + translation 的组合变换"""
        wall_id = self.env.create_wall()

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_scale_trans_v1",
            "display_name": "Scale + Translation Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "m1",
            "modules": [{
                "module_id": "m1",
                "asset_id": wall_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [5.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                    "scale": [2.0, 1.0, 1.0],
                },
                "role": "wall",
            }],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_scale_trans_v1")

        wt = result.placements[0].world_transform
        # T * R * S = T * S (no rotation)
        # [2 0 0 5]
        # [0 1 0 0]
        # [0 0 1 0]
        # [0 0 0 1]
        self.assertAlmostEqual(wt[0][0], 2.0, places=5)
        self.assertAlmostEqual(wt[0][3], 5.0, places=5)
        self.assertAlmostEqual(wt[1][1], 1.0, places=5)

    def test_default_scale_is_identity(self):
        """不指定 scale 时，world_transform 不含缩放"""
        wall_id = self.env.create_wall()

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_no_scale_v1",
            "display_name": "No Scale Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "m1",
            "modules": [{
                "module_id": "m1",
                "asset_id": wall_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [0.0, 0.0, 0.0],
                },
                "role": "wall",
            }],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_no_scale_v1")

        wt = result.placements[0].world_transform
        # 无 scale 时应为单位矩阵
        self.assertAlmostEqual(wt[0][0], 1.0, places=5)
        self.assertAlmostEqual(wt[1][1], 1.0, places=5)
        self.assertAlmostEqual(wt[2][2], 1.0, places=5)


# ========================================================================
# 修复4: Recipe Schema 验证完整性
# ========================================================================

class TestFix4SchemaValidation(unittest.TestCase):
    """修复4: Schema 验证完整性"""

    def _base_valid_data(self):
        return {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test Recipe",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [{
                "module_id": "m1",
                "asset_id": "asset_001",
                "placement": {"mode": "explicit", "position_m": [0, 0, 0]},
                "role": "wall",
            }],
        }

    def test_additional_properties_top_level(self):
        """顶层不允许未知字段"""
        data = self._base_valid_data()
        data["unknown_field"] = "value"
        with self.assertRaises(RecipeValidationError) as ctx:
            validate_recipe_data(data)
        self.assertIn("unknown_field", str(ctx.exception))

    def test_additional_properties_module(self):
        """module_entry 不允许未知字段"""
        data = self._base_valid_data()
        data["modules"][0]["unknown_field"] = "value"
        with self.assertRaises(RecipeValidationError) as ctx:
            validate_recipe_data(data)
        self.assertIn("unknown_field", str(ctx.exception))

    def test_additional_properties_placement(self):
        """placement 不允许未知字段"""
        data = self._base_valid_data()
        data["modules"][0]["placement"]["unknown_field"] = "value"
        with self.assertRaises(RecipeValidationError) as ctx:
            validate_recipe_data(data)
        self.assertIn("unknown_field", str(ctx.exception))

    def test_additional_properties_connector_constraint(self):
        """connector_constraint 不允许未知字段"""
        data = self._base_valid_data()
        data["modules"].append({
            "module_id": "m2",
            "asset_id": "asset_002",
            "placement": {
                "mode": "connector_attach",
                "source_connector_id": "left",
                "target_connector_id": "right",
            },
            "role": "wall",
            "connector_constraints": [{
                "source_connector_id": "left",
                "target_module_id": "m1",
                "target_connector_id": "right",
                "unknown_field": "value",
            }],
        })
        with self.assertRaises(RecipeValidationError) as ctx:
            validate_recipe_data(data)
        self.assertIn("unknown_field", str(ctx.exception))

    def test_nan_in_vector3_rejected(self):
        """NaN 在 vector3 中被拒绝"""
        data = self._base_valid_data()
        data["modules"][0]["placement"]["position_m"] = [float("nan"), 0, 0]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_infinity_in_vector3_rejected(self):
        """Infinity 在 vector3 中被拒绝"""
        data = self._base_valid_data()
        data["modules"][0]["placement"]["position_m"] = [float("inf"), 0, 0]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_bool_in_vector3_rejected(self):
        """布尔值在 vector3 中被拒绝（Python 中 True isinstance int）"""
        data = self._base_valid_data()
        data["modules"][0]["placement"]["position_m"] = [True, 0, 0]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_description_too_long(self):
        """description 超过 2000 字符"""
        data = self._base_valid_data()
        data["description"] = "x" * 2001
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_description_within_limit(self):
        """description 2000 字符以内通过"""
        data = self._base_valid_data()
        data["description"] = "x" * 2000
        validate_recipe_data(data)  # 不抛出异常

    def test_footprint_m_valid(self):
        """footprint_m 2个正数"""
        data = self._base_valid_data()
        data["footprint_m"] = [4.0, 3.0]
        validate_recipe_data(data)

    def test_footprint_m_wrong_length(self):
        """footprint_m 不是2个元素"""
        data = self._base_valid_data()
        data["footprint_m"] = [4.0]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_footprint_m_non_positive(self):
        """footprint_m 包含非正数"""
        data = self._base_valid_data()
        data["footprint_m"] = [4.0, 0.0]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_floor_count_valid(self):
        """floor_count 在 1-100 范围内"""
        data = self._base_valid_data()
        data["floor_count"] = 3
        validate_recipe_data(data)

    def test_floor_count_zero_rejected(self):
        """floor_count = 0 被拒绝"""
        data = self._base_valid_data()
        data["floor_count"] = 0
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_floor_count_bool_rejected(self):
        """floor_count 不能是布尔值"""
        data = self._base_valid_data()
        data["floor_count"] = True
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_floor_height_m_valid(self):
        """floor_height_m 正数"""
        data = self._base_valid_data()
        data["floor_height_m"] = 2.8
        validate_recipe_data(data)

    def test_floor_height_m_zero_rejected(self):
        """floor_height_m = 0 被拒绝"""
        data = self._base_valid_data()
        data["floor_height_m"] = 0.0
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_parameters_values_must_be_strings(self):
        """parameters 的值必须是字符串"""
        data = self._base_valid_data()
        data["parameters"] = {"key": "value"}
        validate_recipe_data(data)

        data["parameters"] = {"key": 123}
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_material_overrides_valid(self):
        """material_overrides 有效数据"""
        data = self._base_valid_data()
        data["material_overrides"] = [{
            "module_id": "m1",
            "slot_index": 0,
            "material_resource_path": "res://materials/brick.tres",
        }]
        validate_recipe_data(data)

    def test_material_overrides_missing_field(self):
        """material_overrides 缺少必填字段"""
        data = self._base_valid_data()
        data["material_overrides"] = [{
            "module_id": "m1",
            "slot_index": 0,
            # 缺少 material_resource_path
        }]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_material_overrides_additional_properties(self):
        """material_overrides 不允许未知字段"""
        data = self._base_valid_data()
        data["material_overrides"] = [{
            "module_id": "m1",
            "slot_index": 0,
            "material_resource_path": "res://mat.tres",
            "unknown_field": "value",
        }]
        with self.assertRaises(RecipeValidationError) as ctx:
            validate_recipe_data(data)
        self.assertIn("unknown_field", str(ctx.exception))

    def test_material_overrides_slot_index_negative(self):
        """material_overrides slot_index 不能为负"""
        data = self._base_valid_data()
        data["material_overrides"] = [{
            "module_id": "m1",
            "slot_index": -1,
            "material_resource_path": "res://mat.tres",
        }]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_material_overrides_slot_index_bool(self):
        """material_overrides slot_index 不能是布尔值"""
        data = self._base_valid_data()
        data["material_overrides"] = [{
            "module_id": "m1",
            "slot_index": True,
            "material_resource_path": "res://mat.tres",
        }]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_constraints_valid(self):
        """constraints 有效数据"""
        data = self._base_valid_data()
        data["constraints"] = [{"type": "max_height", "description": "Max 3m"}]
        validate_recipe_data(data)

    def test_constraints_missing_field(self):
        """constraints 缺少必填字段"""
        data = self._base_valid_data()
        data["constraints"] = [{"type": "max_height"}]  # 缺少 description
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_constraints_additional_properties(self):
        """constraints 不允许未知字段"""
        data = self._base_valid_data()
        data["constraints"] = [{
            "type": "max_height",
            "description": "Max 3m",
            "unknown_field": "value",
        }]
        with self.assertRaises(RecipeValidationError) as ctx:
            validate_recipe_data(data)
        self.assertIn("unknown_field", str(ctx.exception))

    def test_recipe_id_pattern_valid(self):
        """recipe_id 符合 pattern"""
        data = self._base_valid_data()
        data["recipe_id"] = "test_recipe_001"
        validate_recipe_data(data)

    def test_recipe_id_pattern_invalid_start(self):
        """recipe_id 不以字母数字开头"""
        data = self._base_valid_data()
        data["recipe_id"] = "_test_recipe_001"
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_validation_requirements_strings(self):
        """validation_requirements 必须是字符串数组"""
        data = self._base_valid_data()
        data["validation_requirements"] = ["check_height", "check_overlap"]
        validate_recipe_data(data)

        data["validation_requirements"] = ["check_height", 123]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_scale_zero_rejected(self):
        """scale 包含 0 被拒绝（positive_vector3）"""
        data = self._base_valid_data()
        data["modules"][0]["placement"]["scale"] = [0.0, 1.0, 1.0]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_scale_negative_rejected(self):
        """scale 包含负数被拒绝"""
        data = self._base_valid_data()
        data["modules"][0]["placement"]["scale"] = [-1.0, 1.0, 1.0]
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)


# ========================================================================
# 修复5: Composition ID 稳定性
# ========================================================================

class TestFix5CompositionIdStability(unittest.TestCase):
    """修复5: Composition ID 在创建后保持稳定"""

    def test_composition_id_stable_across_accesses(self):
        """多次访问 composition_id 返回相同值"""
        result = CompositionResult(recipe_id="test_recipe")
        id1 = result.composition_id
        id2 = result.composition_id
        id3 = result.composition_id
        self.assertEqual(id1, id2)
        self.assertEqual(id2, id3)

    def test_composition_id_in_to_dict(self):
        """to_dict() 中的 composition_id 与属性一致"""
        result = CompositionResult(recipe_id="test_recipe")
        d = result.to_dict()
        self.assertEqual(d["composition_id"], result.composition_id)

    def test_composition_id_format(self):
        """composition_id 格式为 comp_{recipe_id}_{8hex}"""
        result = CompositionResult(recipe_id="my_recipe")
        cid = result.composition_id
        self.assertTrue(cid.startswith("comp_my_recipe_"))
        # 后缀应为 8 个十六进制字符
        suffix = cid[len("comp_my_recipe_"):]
        self.assertEqual(len(suffix), 8)
        int(suffix, 16)  # 验证是有效的十六进制

    def test_composition_id_unique_per_instance(self):
        """不同 CompositionResult 实例有不同的 composition_id"""
        r1 = CompositionResult(recipe_id="recipe_a")
        r2 = CompositionResult(recipe_id="recipe_a")
        self.assertNotEqual(r1.composition_id, r2.composition_id)

    def test_composition_id_preserved_when_set(self):
        """显式设置 composition_id 时保持不变"""
        result = CompositionResult(
            recipe_id="test",
            composition_id="custom_id_123",
        )
        self.assertEqual(result.composition_id, "custom_id_123")


# ========================================================================
# 修复6: Connector 占用身份用 module_id+connector_id
# ========================================================================

class TestFix6ConnectorOccupancyByIdentity(unittest.TestCase):
    """修复6: Connector 占用使用 (module_id, connector_id) 而非 (asset_id, connector_id)"""

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_same_asset_different_modules_no_conflict(self):
        """
        两个模块使用相同 asset_id 但不同 module_id，
        各自的 Connector 不应互相冲突。
        """
        # 只创建一个 wall asset，两个模块都引用它
        wall_id = self.env.create_wall("a", "a")

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_same_asset_v1",
            "display_name": "Same Asset Different Modules",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "wall_a",
            "modules": [
                {
                    "module_id": "wall_a",
                    "asset_id": wall_id,
                    "placement": {
                        "mode": "explicit",
                        "position_m": [0.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
                {
                    "module_id": "wall_b",
                    "asset_id": wall_id,  # 同一个 asset_id
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_a",
                        "target_connector_id": "right_edge",
                    }],
                },
            ],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_same_asset_v1")

        # 两个模块都应成功放置
        self.assertEqual(len(result.placements), 2)
        self.assertEqual(result.placements[0].module_id, "wall_a")
        self.assertEqual(result.placements[1].module_id, "wall_b")

    def test_same_module_connector_still_occupied(self):
        """
        同一模块的同一 Connector 仍不能被重复占用。
        Wall B 和 Wall C 都连接到 Wall A 的 right_edge → Wall C 应失败。
        """
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")
        wall_c_id = self.env.create_wall("c", "c")

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_same_module_occupied_v1",
            "display_name": "Same Module Occupied",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "wall_a",
            "modules": [
                {
                    "module_id": "wall_a",
                    "asset_id": wall_a_id,
                    "placement": {
                        "mode": "explicit",
                        "position_m": [0.0, 0.0, 0.0],
                    },
                    "role": "wall",
                },
                {
                    "module_id": "wall_b",
                    "asset_id": wall_b_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_a",
                        "target_connector_id": "right_edge",
                    }],
                },
                {
                    "module_id": "wall_c",
                    "asset_id": wall_c_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_a",
                        "target_connector_id": "right_edge",
                    }],
                },
            ],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_same_module_occupied_v1")

        # Wall A 和 Wall B 成功，Wall C 失败（同一模块的 Connector 已占用）
        self.assertEqual(len(result.placements), 2)
        self.assertTrue(any(
            i.code == "CONNECTOR_OCCUPIED" for i in result.issues
        ))


if __name__ == "__main__":
    unittest.main()
