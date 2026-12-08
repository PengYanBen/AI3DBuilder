"""
Phase 5 — Recipe / Scene Composer 完整测试

测试覆盖：
- Recipe Schema 校验
- Recipe Repository CRUD
- Recipe 持久化与重新读取
- 两个资产组合
- 多个资产连续组合
- 不同资产类型组合
- Connector 匹配失败
- 资产缺失
- 循环依赖
- 重复 Connector 占用
- Transform 计算
- 最终 Composition Result
"""

import json
import os
import sys
import tempfile
import shutil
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
    PlacementMode, ModuleRole, RecipeCategory,
)
from recipe.exceptions import (
    RecipeValidationError, RecipeNotFoundError, RecipeDuplicateError,
    CircularDependencyError, NoMatchingConnectorError,
)
from recipe.schema import validate_recipe_data
from recipe.repository import RecipeRepository
from recipe.composer import SceneComposer
from recipe.composition_result import (
    CompositionResult, CompositionStatus, ConnectionStatus,
    Placement as ResultPlacement,
)
from manifest_repository import ManifestRepository
from manifest_writer import create_manifest_record


# ========================================================================
# 测试辅助函数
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


def make_floor_manifest(manifest_repo, suffix="a", sha_prefix="c",
                        dimensions=(4.0, 3.0, 0.1)):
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
            "min": [0.0, 0.0, -dz / 2],
            "max": [dx, dy, dz / 2],
            "dimensions": [dx, dy, dz],
        },
        "mesh_count": 1, "node_count": 2, "collision_node_count": 0,
        "nodes": [{"name": "Floor", "vertex_count": 6, "face_count": 2}],
        "materials": [{"name": "Material", "alpha_mode": "OPAQUE", "texture_count": 0}],
        "warnings": [],
    }
    record = create_manifest_record(
        library_id="test_lib",
        relative_path=f"models/floor_{suffix}.glb",
        extension=".glb",
        sha256=sha_prefix * 64,
        file_size_bytes=1024,
        analysis_result=analysis,
    )
    _set_classification(record, "floor")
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


def make_floor_connectors(dimensions=(4.0, 3.0, 0.1)):
    dx, dy, dz = dimensions
    return [
        {
            "connector_id": "edge_y0",
            "type": "floor_edge",
            "local_position": [dx / 2, 0.0, 0.0],
            "local_rotation_deg": [0.0, 0.0, 0.0],
            "provenance": "manual", "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["floor"],
            "profile": {"width_m": dx, "height_m": dz, "depth_m": 0.2},
        },
        {
            "connector_id": "top_surface",
            "type": "generic_attach",
            "local_position": [dx / 2, dy / 2, dz / 2],
            "local_rotation_deg": [180.0, 0.0, 0.0],
            "provenance": "manual", "confidence": 1.0,
            "review_status": "approved",
            "compatibility_tags": ["floor", "wall"],
        },
    ]


def add_connectors(manifest_repo, asset_id, connectors):
    manifest_repo.crud.update(asset_id, {"connectors": connectors})


def make_two_wall_recipe(wall_a_id, wall_b_id):
    return {
        "schema_version": "1.0",
        "recipe_id": "test_two_walls_v1",
        "display_name": "Two Walls Test",
        "description": "Two walls connected via right_edge → left_edge",
        "category": "building",
        "version": "1.0.0",
        "coordinate_frame": "godot_y_up_meters",
        "root_module_id": "wall_a",
        "modules": [
            {
                "module_id": "wall_a",
                "asset_id": wall_a_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [0.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                    "scale": [1.0, 1.0, 1.0],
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


def make_four_wall_recipe(wall_ids):
    modules = [{
        "module_id": "wall_a",
        "asset_id": wall_ids[0],
        "placement": {
            "mode": "explicit",
            "position_m": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        },
        "role": "wall",
    }]
    for i in range(1, 4):
        prev_id = chr(ord("a") + i - 1)
        curr_id = chr(ord("a") + i)
        modules.append({
            "module_id": f"wall_{curr_id}",
            "asset_id": wall_ids[i],
            "placement": {
                "mode": "connector_attach",
                "source_connector_id": "left_edge",
                "target_connector_id": "right_edge",
            },
            "role": "wall",
            "connector_constraints": [{
                "source_connector_id": "left_edge",
                "target_module_id": f"wall_{prev_id}",
                "target_connector_id": "right_edge",
            }],
        })
    return {
        "schema_version": "1.0",
        "recipe_id": "test_four_walls_v1",
        "display_name": "Four Walls Test",
        "category": "building",
        "version": "1.0.0",
        "coordinate_frame": "godot_y_up_meters",
        "root_module_id": "wall_a",
        "modules": modules,
    }


def make_wall_floor_recipe(floor_id, wall_id):
    return {
        "schema_version": "1.0",
        "recipe_id": "test_wall_floor_v1",
        "display_name": "Wall + Floor Test",
        "category": "building",
        "version": "1.0.0",
        "coordinate_frame": "godot_y_up_meters",
        "root_module_id": "floor",
        "modules": [
            {
                "module_id": "floor",
                "asset_id": floor_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [0.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                    "scale": [1.0, 1.0, 1.0],
                },
                "role": "floor",
            },
            {
                "module_id": "wall",
                "asset_id": wall_id,
                "placement": {
                    "mode": "connector_attach",
                    "source_connector_id": "bottom_edge",
                    "target_connector_id": "top_surface",
                },
                "role": "wall",
                "connector_constraints": [{
                    "source_connector_id": "bottom_edge",
                    "target_module_id": "floor",
                    "target_connector_id": "top_surface",
                }],
            },
        ],
    }


class TestEnvironment:
    """测试环境：临时目录 + Repositories"""

    def __init__(self):
        self.tmpdir = tempfile.mkdtemp(prefix="phase5_test_")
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

    def create_floor(self, suffix="a", sha_prefix="c"):
        fid = make_floor_manifest(self.manifest_repo, suffix, sha_prefix)
        add_connectors(self.manifest_repo, fid, make_floor_connectors())
        return fid


# ========================================================================
# Recipe Schema 校验测试
# ========================================================================

class TestRecipeSchemaValidation(unittest.TestCase):

    def test_valid_recipe_data(self):
        """有效的 Recipe 数据通过验证"""
        data = {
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
        validate_recipe_data(data)

    def test_missing_required_field(self):
        """缺少必填字段时抛出 RecipeValidationError"""
        data = {"schema_version": "1.0", "recipe_id": "test_recipe_001"}
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_invalid_schema_version(self):
        """schema_version 不是 1.0 时抛出异常"""
        data = {
            "schema_version": "2.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_recipe_id_too_short(self):
        """recipe_id 太短时抛出异常"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "short",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_invalid_category(self):
        """无效的 category 值"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "category": "invalid_category",
            "modules": [],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_invalid_version_format(self):
        """version 格式不符合 X.Y.Z"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "version": "v1",
            "modules": [],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_duplicate_module_id(self):
        """重复的 module_id"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [
                {"module_id": "m1", "asset_id": "asset_001",
                 "placement": {"mode": "explicit", "position_m": [0, 0, 0]},
                 "role": "wall"},
                {"module_id": "m1", "asset_id": "asset_002",
                 "placement": {"mode": "explicit", "position_m": [1, 0, 0]},
                 "role": "wall"},
            ],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_explicit_mode_requires_position(self):
        """explicit 模式必须有 position_m"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [{
                "module_id": "m1", "asset_id": "asset_001",
                "placement": {"mode": "explicit"},
                "role": "wall",
            }],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_connector_attach_requires_connectors(self):
        """connector_attach 模式必须有 source 和 target connector_id"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [{
                "module_id": "m1", "asset_id": "asset_001",
                "placement": {"mode": "connector_attach"},
                "role": "wall",
            }],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_invalid_role(self):
        """无效的 role 值"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [{
                "module_id": "m1", "asset_id": "asset_001",
                "placement": {"mode": "explicit", "position_m": [0, 0, 0]},
                "role": "invalid_role",
            }],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_root_module_id_not_in_modules(self):
        """root_module_id 不在 modules 中"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "nonexistent",
            "modules": [{
                "module_id": "m1", "asset_id": "asset_001",
                "placement": {"mode": "explicit", "position_m": [0, 0, 0]},
                "role": "wall",
            }],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)

    def test_empty_modules(self):
        """modules 为空数组"""
        data = {
            "schema_version": "1.0",
            "recipe_id": "test_recipe_001",
            "display_name": "Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [],
        }
        with self.assertRaises(RecipeValidationError):
            validate_recipe_data(data)


# ========================================================================
# Recipe Repository CRUD 测试
# ========================================================================

class TestRecipeRepository(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_create_recipe(self):
        """创建 Recipe 并验证返回 recipe_id"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        recipe_id = self.env.recipe_repo.create(recipe_data)
        self.assertEqual(recipe_id, "test_two_walls_v1")

    def test_read_recipe(self):
        """读取 Recipe 数据"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        read_data = self.env.recipe_repo.read("test_two_walls_v1")
        self.assertIsNotNone(read_data)
        self.assertEqual(read_data["recipe_id"], "test_two_walls_v1")
        self.assertEqual(read_data["display_name"], "Two Walls Test")

    def test_read_recipe_not_found(self):
        """读取不存在的 Recipe 返回 None"""
        result = self.env.recipe_repo.read("nonexistent_recipe")
        self.assertIsNone(result)

    def test_create_duplicate_recipe(self):
        """创建重复 Recipe 抛出异常"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)
        with self.assertRaises(RecipeDuplicateError):
            self.env.recipe_repo.create(recipe_data)

    def test_update_recipe(self):
        """更新 Recipe"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        updated = self.env.recipe_repo.update(
            "test_two_walls_v1",
            {"display_name": "Updated Name"},
        )
        self.assertEqual(updated["display_name"], "Updated Name")

        # 验证持久化
        read_data = self.env.recipe_repo.read("test_two_walls_v1")
        self.assertEqual(read_data["display_name"], "Updated Name")

    def test_update_recipe_not_found(self):
        """更新不存在的 Recipe 抛出异常"""
        with self.assertRaises(RecipeNotFoundError):
            self.env.recipe_repo.update("nonexistent", {"display_name": "X"})

    def test_delete_recipe_soft(self):
        """软删除 Recipe"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.recipe_repo.delete("test_two_walls_v1")
        self.assertTrue(result)

        # JSON 文件仍然存在
        json_path = os.path.join(self.env.recipe_dir, "test_two_walls_v1.json")
        self.assertTrue(os.path.exists(json_path))

        # SQLite 中标记为 deleted
        recipes = self.env.recipe_repo.list_recipes()
        self.assertEqual(len(recipes), 0)  # 默认不包含 deleted

    def test_delete_recipe_hard(self):
        """硬删除 Recipe"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.recipe_repo.delete("test_two_walls_v1", hard_delete=True)
        self.assertTrue(result)

        # JSON 文件被删除
        json_path = os.path.join(self.env.recipe_dir, "test_two_walls_v1.json")
        self.assertFalse(os.path.exists(json_path))

    def test_list_recipes(self):
        """列出所有 Recipe"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        recipes = self.env.recipe_repo.list_recipes()
        self.assertEqual(len(recipes), 1)
        self.assertEqual(recipes[0]["recipe_id"], "test_two_walls_v1")

    def test_list_recipes_by_category(self):
        """按分类过滤 Recipe"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        recipes = self.env.recipe_repo.list_recipes(category="building")
        self.assertEqual(len(recipes), 1)

        recipes = self.env.recipe_repo.list_recipes(category="interior")
        self.assertEqual(len(recipes), 0)

    def test_find_by_asset(self):
        """查找使用了指定资产的 Recipe"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        results = self.env.recipe_repo.find_by_asset(wall_id)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["recipe_id"], "test_two_walls_v1")

    def test_recipe_persistence_and_reload(self):
        """Recipe 持久化后重新读取数据一致"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        # 重新读取
        read_data = self.env.recipe_repo.read("test_two_walls_v1")
        self.assertEqual(read_data["modules"][0]["module_id"], "wall_a")
        self.assertEqual(read_data["modules"][1]["module_id"], "wall_b")
        self.assertEqual(read_data["modules"][1]["placement"]["mode"], "connector_attach")

    def test_reconcile(self):
        """从 JSON 文件重建 SQLite 索引"""
        wall_id = self.env.create_wall()
        recipe_data = make_two_wall_recipe(wall_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        # 删除 SQLite 索引（模拟损坏）
        import sqlite3
        conn = sqlite3.connect(self.env.db_path)
        conn.execute("DELETE FROM recipes")
        conn.execute("DELETE FROM recipe_modules")
        conn.commit()
        conn.close()

        # 重建
        result = self.env.recipe_repo.reconcile()
        self.assertEqual(result["added"], 1)

        # 验证重建后能正常查询
        recipes = self.env.recipe_repo.list_recipes()
        self.assertEqual(len(recipes), 1)


# ========================================================================
# Recipe 数据模型测试
# ========================================================================

class TestRecipeModels(unittest.TestCase):

    def test_recipe_to_dict_and_from_dict(self):
        """Recipe to_dict / from_dict 往返转换"""
        recipe = Recipe(
            recipe_id="test_recipe_001",
            display_name="Test",
            modules=[
                RecipeModule(
                    module_id="m1",
                    asset_id="asset_001",
                    placement=Placement(
                        mode=PlacementMode.EXPLICIT,
                        position_m=[0.0, 0.0, 0.0],
                    ),
                    role=ModuleRole.WALL,
                ),
            ],
        )
        d = recipe.to_dict()
        self.assertEqual(d["schema_version"], "1.0")
        self.assertEqual(d["recipe_id"], "test_recipe_001")

        recipe2 = Recipe.from_dict(d)
        self.assertEqual(recipe2.recipe_id, recipe.recipe_id)
        self.assertEqual(len(recipe2.modules), 1)
        self.assertEqual(recipe2.modules[0].module_id, "m1")

    def test_placement_to_dict(self):
        """Placement to_dict 只包含有值的字段"""
        p = Placement(mode=PlacementMode.EXPLICIT, position_m=[1.0, 2.0, 3.0])
        d = p.to_dict()
        self.assertEqual(d["mode"], "explicit")
        self.assertEqual(d["position_m"], [1.0, 2.0, 3.0])
        self.assertNotIn("rotation_deg", d)
        self.assertNotIn("source_connector_id", d)

    def test_connector_constraint_to_dict(self):
        """ConnectorConstraint to_dict / from_dict"""
        cc = ConnectorConstraint(
            source_connector_id="left_edge",
            target_module_id="wall_a",
            target_connector_id="right_edge",
        )
        d = cc.to_dict()
        self.assertEqual(d["source_connector_id"], "left_edge")
        cc2 = ConnectorConstraint.from_dict(d)
        self.assertEqual(cc2.source_connector_id, "left_edge")

    def test_recipe_get_root_module(self):
        """get_root_module 优先使用 root_module_id"""
        recipe = Recipe(
            recipe_id="test_recipe_001",
            display_name="Test",
            root_module_id="m2",
            modules=[
                RecipeModule(
                    module_id="m1", asset_id="a1",
                    placement=Placement(mode=PlacementMode.EXPLICIT, position_m=[0, 0, 0]),
                ),
                RecipeModule(
                    module_id="m2", asset_id="a2",
                    placement=Placement(mode=PlacementMode.EXPLICIT, position_m=[1, 0, 0]),
                ),
            ],
        )
        root = recipe.get_root_module()
        self.assertEqual(root.module_id, "m2")

    def test_recipe_get_root_module_auto_infer(self):
        """get_root_module 自动推断（第一个 explicit）"""
        recipe = Recipe(
            recipe_id="test_recipe_001",
            display_name="Test",
            modules=[
                RecipeModule(
                    module_id="m1", asset_id="a1",
                    placement=Placement(
                        mode=PlacementMode.CONNECTOR_ATTACH,
                        source_connector_id="x",
                        target_connector_id="y",
                    ),
                ),
                RecipeModule(
                    module_id="m2", asset_id="a2",
                    placement=Placement(mode=PlacementMode.EXPLICIT, position_m=[0, 0, 0]),
                ),
            ],
        )
        root = recipe.get_root_module()
        self.assertEqual(root.module_id, "m2")


# ========================================================================
# Composition Result 测试
# ========================================================================

class TestCompositionResult(unittest.TestCase):

    def test_composition_result_to_dict(self):
        """CompositionResult to_dict 包含完整数据"""
        result = CompositionResult(recipe_id="test_recipe")
        result.placements.append(
            ResultPlacement(
                module_id="m1", asset_id="a1", role="wall",
                position=[0, 0, 0], rotation=[0, 0, 0], scale=[1, 1, 1],
            )
        )
        d = result.to_dict()
        self.assertEqual(d["recipe_id"], "test_recipe")
        self.assertEqual(d["status"], "success")
        self.assertEqual(len(d["placements"]), 1)
        self.assertIn("statistics", d)
        self.assertIn("composition_id", d)

    def test_add_error_changes_status(self):
        """添加 error 会改变状态为 failed"""
        result = CompositionResult(recipe_id="test")
        self.assertEqual(result.status, CompositionStatus.SUCCESS)
        result.add_error("TEST_ERROR", "Something went wrong")
        self.assertEqual(result.status, CompositionStatus.FAILED)

    def test_add_warning_changes_status(self):
        """添加 warning 会改变状态为 partial"""
        result = CompositionResult(recipe_id="test")
        self.assertEqual(result.status, CompositionStatus.SUCCESS)
        result.add_warning("TEST_WARN", "Minor issue")
        self.assertEqual(result.status, CompositionStatus.PARTIAL)


# ========================================================================
# Scene Composer — 两个资产组合测试
# ========================================================================

class TestTwoAssetComposition(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_two_walls_compose_success(self):
        """两段墙体连接成功"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")

        self.assertEqual(result.status, CompositionStatus.SUCCESS)
        self.assertEqual(len(result.placements), 2)
        self.assertEqual(len(result.connections), 1)
        self.assertEqual(result.connections[0].status, ConnectionStatus.CONNECTED)

    def test_two_walls_placement_positions(self):
        """Wall B 的位置应在 Wall A 右侧"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")

        # Wall A 在原点
        self.assertAlmostEqual(result.placements[0].position[0], 0.0, places=2)
        # Wall B 应在 X=4 附近（墙宽 4m）
        self.assertAlmostEqual(result.placements[1].position[0], 4.0, places=1)

    def test_composition_result_contains_world_transform(self):
        """Placement 包含 world_transform 4x4 矩阵"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")

        for p in result.placements:
            self.assertIsNotNone(p.world_transform)
            self.assertEqual(len(p.world_transform), 4)
            self.assertEqual(len(p.world_transform[0]), 4)


# ========================================================================
# Scene Composer — 多个资产连续组合测试
# ========================================================================

class TestMultiAssetComposition(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_four_walls_compose_success(self):
        """四面墙连续组合成功"""
        wall_ids = []
        for i in range(4):
            wid = self.env.create_wall(chr(ord("a") + i), chr(ord("a") + i))
            wall_ids.append(wid)

        recipe_data = make_four_wall_recipe(wall_ids)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_four_walls_v1")

        self.assertEqual(result.status, CompositionStatus.SUCCESS)
        self.assertEqual(len(result.placements), 4)
        self.assertEqual(len(result.connections), 3)
        for conn in result.connections:
            self.assertEqual(conn.status, ConnectionStatus.CONNECTED)

    def test_four_walls_progressive_positions(self):
        """四面墙的位置应沿 X 轴递进"""
        wall_ids = []
        for i in range(4):
            wid = self.env.create_wall(chr(ord("a") + i), chr(ord("a") + i))
            wall_ids.append(wid)

        recipe_data = make_four_wall_recipe(wall_ids)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_four_walls_v1")

        # 每堵墙应在 X 轴上间隔约 4m
        for i in range(4):
            self.assertAlmostEqual(
                result.placements[i].position[0],
                i * 4.0,
                places=0,
            )


# ========================================================================
# Scene Composer — 不同资产类型组合测试
# ========================================================================

class TestDifferentAssetComposition(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_wall_and_floor_compose_success(self):
        """墙体 + 地板组合成功"""
        floor_id = self.env.create_floor()
        wall_id = self.env.create_wall()

        recipe_data = make_wall_floor_recipe(floor_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_wall_floor_v1")

        self.assertEqual(result.status, CompositionStatus.SUCCESS)
        self.assertEqual(len(result.placements), 2)
        self.assertEqual(len(result.connections), 1)
        self.assertEqual(result.connections[0].status, ConnectionStatus.CONNECTED)

    def test_wall_and_floor_different_roles(self):
        """墙体和地板在 Placement 中有不同角色"""
        floor_id = self.env.create_floor()
        wall_id = self.env.create_wall()

        recipe_data = make_wall_floor_recipe(floor_id, wall_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_wall_floor_v1")

        roles = {p.module_id: p.role for p in result.placements}
        self.assertEqual(roles.get("floor"), "floor")
        self.assertEqual(roles.get("wall"), "wall")


# ========================================================================
# Scene Composer — 失败场景测试
# ========================================================================

class TestCompositionFailures(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_recipe_not_found(self):
        """Recipe 不存在时抛出异常"""
        with self.assertRaises(RecipeNotFoundError):
            self.env.composer.compose("nonexistent_recipe")

    def test_asset_not_found(self):
        """Recipe 引用的资产不存在"""
        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_missing_asset",
            "display_name": "Missing Asset Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "m1",
            "modules": [{
                "module_id": "m1",
                "asset_id": "nonexistent_asset_id_001",
                "placement": {
                    "mode": "explicit",
                    "position_m": [0.0, 0.0, 0.0],
                },
                "role": "wall",
            }],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_missing_asset")

        self.assertEqual(result.status, CompositionStatus.FAILED)
        self.assertTrue(any(i.code == "ASSET_NOT_FOUND" for i in result.issues))

    def test_no_matching_connector(self):
        """Connector 匹配失败"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        # 使用不存在的 Connector ID
        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_no_match",
            "display_name": "No Match Test",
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
                        "source_connector_id": "nonexistent_connector",
                        "target_connector_id": "nonexistent_connector",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "nonexistent_connector",
                        "target_module_id": "wall_a",
                        "target_connector_id": "nonexistent_connector",
                    }],
                },
            ],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_no_match")

        # Wall A 应该被放置（explicit），Wall B 失败
        self.assertEqual(len(result.placements), 1)
        self.assertTrue(any(
            i.code == "NO_MATCHING_CONNECTOR" for i in result.issues
        ))

    def test_circular_dependency(self):
        """循环依赖检测"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        # A → B, B → A（循环）
        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_circular",
            "display_name": "Circular Dependency Test",
            "coordinate_frame": "godot_y_up_meters",
            "modules": [
                {
                    "module_id": "wall_a",
                    "asset_id": wall_a_id,
                    "placement": {
                        "mode": "connector_attach",
                        "source_connector_id": "left_edge",
                        "target_connector_id": "right_edge",
                    },
                    "role": "wall",
                    "connector_constraints": [{
                        "source_connector_id": "left_edge",
                        "target_module_id": "wall_b",
                        "target_connector_id": "right_edge",
                    }],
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

        with self.assertRaises(CircularDependencyError):
            self.env.composer.compose("test_circular")

    def test_connector_occupied(self):
        """Connector 重复占用"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")
        wall_c_id = self.env.create_wall("c", "c")

        # Wall B 和 Wall C 都连接到 Wall A 的 right_edge
        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_occupied",
            "display_name": "Connector Occupied Test",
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

        result = self.env.composer.compose("test_occupied")

        # Wall A 和 Wall B 应该成功，Wall C 失败（right_edge 已被占用）
        self.assertEqual(len(result.placements), 2)
        self.assertTrue(any(
            i.code == "CONNECTOR_OCCUPIED" for i in result.issues
        ))


# ========================================================================
# Scene Composer — Transform 计算测试
# ========================================================================

class TestTransformCalculation(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_explicit_placement_position(self):
        """explicit placement 使用指定位置"""
        wall_id = self.env.create_wall()

        recipe_data = {
            "schema_version": "1.0",
            "recipe_id": "test_explicit_pos",
            "display_name": "Explicit Position Test",
            "coordinate_frame": "godot_y_up_meters",
            "root_module_id": "m1",
            "modules": [{
                "module_id": "m1",
                "asset_id": wall_id,
                "placement": {
                    "mode": "explicit",
                    "position_m": [5.0, 3.0, 1.0],
                    "rotation_deg": [0.0, 90.0, 0.0],
                },
                "role": "wall",
            }],
        }
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_explicit_pos")

        self.assertEqual(len(result.placements), 1)
        self.assertAlmostEqual(result.placements[0].position[0], 5.0, places=2)
        self.assertAlmostEqual(result.placements[0].position[1], 3.0, places=2)
        self.assertAlmostEqual(result.placements[0].position[2], 1.0, places=2)
        self.assertAlmostEqual(result.placements[0].rotation[1], 90.0, places=2)

    def test_connector_attach_transform_calculated(self):
        """connector_attach 的 Transform 由 Solver 计算"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")

        # Wall B 的位置应由 Transform Solver 计算
        self.assertEqual(len(result.placements), 2)
        # Wall B 应在 Wall A 的右侧（X ≈ 4m）
        self.assertAlmostEqual(result.placements[1].position[0], 4.0, places=1)


# ========================================================================
# Scene Composer — Composition Result 完整性测试
# ========================================================================

class TestCompositionResultCompleteness(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_result_contains_all_required_fields(self):
        """CompositionResult 包含所有必需字段"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")
        d = result.to_dict()

        self.assertIn("composition_id", d)
        self.assertIn("recipe_id", d)
        self.assertIn("status", d)
        self.assertIn("placements", d)
        self.assertIn("connections", d)
        self.assertIn("issues", d)
        self.assertIn("statistics", d)

    def test_placement_contains_all_required_fields(self):
        """每个 Placement 包含所有必需字段"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")
        d = result.to_dict()

        for p in d["placements"]:
            self.assertIn("module_id", p)
            self.assertIn("asset_id", p)
            self.assertIn("role", p)
            self.assertIn("position", p)
            self.assertIn("rotation", p)
            self.assertIn("scale", p)

    def test_connection_contains_all_required_fields(self):
        """每条 Connection 包含所有必需字段"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")
        d = result.to_dict()

        for c in d["connections"]:
            self.assertIn("source_module_id", c)
            self.assertIn("target_module_id", c)
            self.assertIn("source_asset_id", c)
            self.assertIn("target_asset_id", c)
            self.assertIn("source_connector_id", c)
            self.assertIn("target_connector_id", c)
            self.assertIn("status", c)

    def test_statistics_correct(self):
        """统计数据正确"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")
        d = result.to_dict()

        stats = d["statistics"]
        self.assertEqual(stats["total_modules"], 2)
        self.assertEqual(stats["placed_modules"], 2)
        self.assertEqual(stats["total_connections"], 1)
        self.assertEqual(stats["connected"], 1)
        self.assertEqual(stats["failed"], 0)


# ========================================================================
# Scene Composer — 拓扑排序测试
# ========================================================================

class TestTopologicalSort(unittest.TestCase):

    def setUp(self):
        self.env = TestEnvironment()

    def tearDown(self):
        self.env.cleanup()

    def test_root_module_first(self):
        """根模块在拓扑排序中排在第一位"""
        wall_a_id = self.env.create_wall("a", "a")
        wall_b_id = self.env.create_wall("b", "b")

        recipe_data = make_two_wall_recipe(wall_a_id, wall_b_id)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_two_walls_v1")

        # 第一个 Placement 应该是 wall_a（根模块）
        self.assertEqual(result.placements[0].module_id, "wall_a")

    def test_chain_order_preserved(self):
        """链式依赖的顺序被保持"""
        wall_ids = []
        for i in range(4):
            wid = self.env.create_wall(chr(ord("a") + i), chr(ord("a") + i))
            wall_ids.append(wid)

        recipe_data = make_four_wall_recipe(wall_ids)
        self.env.recipe_repo.create(recipe_data)

        result = self.env.composer.compose("test_four_walls_v1")

        order = [p.module_id for p in result.placements]
        self.assertEqual(order, ["wall_a", "wall_b", "wall_c", "wall_d"])


if __name__ == "__main__":
    unittest.main()
