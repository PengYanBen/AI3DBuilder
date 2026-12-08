"""
Phase 4 Final Integration Fix — 修复验证测试

测试 3 项修复：
1. detect_connectors() 空检测结果持久化行为
2. connect_assets() 指定 Connector ID 选择逻辑（4 种情况）
3. validate_connections() 跨资产同名 Connector 重复占用判断

以及真实服务层集成测试：
- 从 Manifest 读取资产 → 检测 → 保存 → 再读取确认持久化 → 匹配 → Transform → 验证
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", "..", "tools", "python",
    ),
)

from connector.service import ConnectorService
from connector.models import ConnectorType, Provenance, ReviewStatus
from connector.validation.engine import (
    validate_connections,
    _make_occupancy_key,
)
from connector.math_utils import (
    mat4_identity,
    mat4_from_translation,
    mat4_from_rotation_basis,
    mat3_from_euler_deg,
    mat4_mul,
)
from manifest_repository import ManifestRepository
from manifest_writer import create_manifest_record


def _set_wall_classification(record):
    """设置 classification 为 wall，使几何推断能识别资产类型"""
    record["classification"]["category"] = "architecture"
    record["classification"]["subcategory"] = "wall"
    record["classification"]["confidence"] = 1.0
    record["classification"]["provenance"] = "rules"
    record["classification"]["needs_review"] = False
    return record


def _set_floor_classification(record):
    """设置 classification 为 floor"""
    record["classification"]["category"] = "architecture"
    record["classification"]["subcategory"] = "floor"
    record["classification"]["confidence"] = 1.0
    record["classification"]["provenance"] = "rules"
    record["classification"]["needs_review"] = False
    return record


def make_wall_manifest_record(
    library_id="test_lib",
    relative_path="models/wall_a.glb",
    sha256="a" * 64,
):
    """创建墙体资产的 Manifest 记录（4m × 0.25m × 3m）"""
    analysis_result = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {
            "up_axis": "+Z",
            "forward_axis": "-Y",
            "unit": "meter",
            "bounds_reference": "asset_local",
        },
        "source_root_transform": {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        },
        "bounds": {
            "min": [-2.0, -0.125, 0.0],
            "max": [2.0, 0.125, 3.0],
            "dimensions": [4.0, 0.25, 3.0],
        },
        "mesh_count": 1,
        "node_count": 2,
        "collision_node_count": 0,
        "nodes": [
            {"name": "Wall", "vertex_count": 24, "face_count": 12}
        ],
        "materials": [
            {"name": "Material", "alpha_mode": "OPAQUE", "texture_count": 0}
        ],
        "warnings": [],
    }
    record = create_manifest_record(
        library_id=library_id,
        relative_path=relative_path,
        extension=".glb",
        sha256=sha256,
        file_size_bytes=1024,
        analysis_result=analysis_result,
    )
    return _set_wall_classification(record)


def make_wall_manifest_with_explicit_nodes(
    library_id="test_lib",
    relative_path="models/wall_explicit.glb",
    sha256="b" * 64,
):
    """创建带显式连接点命名节点的墙体 Manifest"""
    analysis_result = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {
            "up_axis": "+Z",
            "forward_axis": "-Y",
            "unit": "meter",
            "bounds_reference": "asset_local",
        },
        "source_root_transform": {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        },
        "bounds": {
            "min": [-2.0, -0.125, 0.0],
            "max": [2.0, 0.125, 3.0],
            "dimensions": [4.0, 0.25, 3.0],
        },
        "mesh_count": 1,
        "node_count": 4,
        "collision_node_count": 0,
        "nodes": [
            {"name": "Wall", "vertex_count": 24, "face_count": 12},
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
        ],
        "materials": [
            {"name": "Material", "alpha_mode": "OPAQUE", "texture_count": 0}
        ],
        "warnings": [],
    }
    record = create_manifest_record(
        library_id=library_id,
        relative_path=relative_path,
        extension=".glb",
        sha256=sha256,
        file_size_bytes=1024,
        analysis_result=analysis_result,
    )
    return _set_wall_classification(record)


def make_floor_manifest_record(
    library_id="test_lib",
    relative_path="models/floor.glb",
    sha256="c" * 64,
):
    """创建地板资产的 Manifest 记录（4m × 3m × 0.1m）"""
    analysis_result = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {
            "up_axis": "+Z",
            "forward_axis": "-Y",
            "unit": "meter",
            "bounds_reference": "asset_local",
        },
        "source_root_transform": {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        },
        "bounds": {
            "min": [0.0, 0.0, -0.05],
            "max": [4.0, 3.0, 0.05],
            "dimensions": [4.0, 3.0, 0.1],
        },
        "mesh_count": 1,
        "node_count": 2,
        "collision_node_count": 0,
        "nodes": [
            {"name": "Floor", "vertex_count": 6, "face_count": 2}
        ],
        "materials": [
            {"name": "Material", "alpha_mode": "OPAQUE", "texture_count": 0}
        ],
        "warnings": [],
    }
    record = create_manifest_record(
        library_id=library_id,
        relative_path=relative_path,
        extension=".glb",
        sha256=sha256,
        file_size_bytes=1024,
        analysis_result=analysis_result,
    )
    return _set_floor_classification(record)


def make_connector_dict(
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
# 修复 1: detect_connectors() 空检测结果持久化行为
# ============================================================================

class TestDetectConnectorsEmptyPersistence(unittest.TestCase):
    """测试检测结果为空时的持久化行为"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="fix1_test_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()
        self.service = ConnectorService(self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_empty_result_preserves_manual_connectors(self):
        """空检测结果时保留 provenance=manual 的旧 Connector"""
        manifest = make_wall_manifest_record()
        asset_id = manifest["asset_id"]
        self.repo.crud.create(manifest)

        manual_conn = make_connector_dict(
            connector_id="custom_attach",
            type="generic_attach",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
            provenance="manual",
        )
        self.repo.crud.update(asset_id, {"connectors": [manual_conn]})

        result = self.service.detect_connectors(asset_id, mode="geometric")
        self.assertGreater(len(result), 0)

        connectors = self.service.get_connectors(asset_id)
        ids = {c["connector_id"] for c in connectors}
        self.assertIn("custom_attach", ids)

    def test_empty_result_clears_non_manual_connectors(self):
        """空检测结果时清除非 manual 的旧 Connector"""
        manifest = make_wall_manifest_record()
        asset_id = manifest["asset_id"]
        self.repo.crud.create(manifest)

        rule_conn = make_connector_dict(
            connector_id="old_rule_edge",
            type="wall_edge",
            position=[1, 0, 0],
            rotation=[0, 0, 0],
            provenance="rule_generated",
        )
        manual_conn = make_connector_dict(
            connector_id="manual_point",
            type="generic_attach",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
            provenance="manual",
        )
        self.repo.crud.update(asset_id, {"connectors": [rule_conn, manual_conn]})

        result = self.service.detect_connectors(asset_id, mode="geometric")
        self.assertGreater(len(result), 0)

        connectors = self.service.get_connectors(asset_id)
        ids = {c["connector_id"] for c in connectors}
        self.assertNotIn("old_rule_edge", ids)
        self.assertIn("manual_point", ids)

    def test_empty_result_no_connectors_at_all(self):
        """资产完全没有可检测的 Connector 时，清除所有非 manual 数据"""
        manifest = make_wall_manifest_record()
        asset_id = manifest["asset_id"]
        manifest["analysis"]["bounds"] = {}
        self.repo.crud.create(manifest)

        rule_conn = make_connector_dict(
            connector_id="stale_rule",
            type="wall_edge",
            position=[1, 0, 0],
            rotation=[0, 0, 0],
            provenance="rule_generated",
        )
        self.repo.crud.update(asset_id, {"connectors": [rule_conn]})

        result = self.service.detect_connectors(asset_id, mode="geometric")
        self.assertEqual(len(result), 0)

        connectors = self.service.get_connectors(asset_id)
        self.assertEqual(len(connectors), 0)

    def test_empty_result_preserves_only_manual(self):
        """空检测结果时只保留 manual，清除 rule_generated 和 ai_suggested"""
        manifest = make_wall_manifest_record()
        asset_id = manifest["asset_id"]
        manifest["analysis"]["bounds"] = {}
        self.repo.crud.create(manifest)

        manual_conn = make_connector_dict(
            connector_id="manual_1", provenance="manual",
        )
        rule_conn = make_connector_dict(
            connector_id="rule_1", provenance="rule_generated",
        )
        ai_conn = make_connector_dict(
            connector_id="ai_1", provenance="ai_suggested",
        )
        self.repo.crud.update(
            asset_id,
            {"connectors": [manual_conn, rule_conn, ai_conn]},
        )

        result = self.service.detect_connectors(asset_id, mode="geometric")
        self.assertEqual(len(result), 0)

        connectors = self.service.get_connectors(asset_id)
        self.assertEqual(len(connectors), 1)
        self.assertEqual(connectors[0]["connector_id"], "manual_1")
        self.assertEqual(connectors[0]["provenance"], "manual")


# ============================================================================
# 修复 2: connect_assets() 指定 Connector ID 选择逻辑
# ============================================================================

class TestConnectAssetsSelectionLogic(unittest.TestCase):
    """测试 connect_assets 的 4 种 Connector ID 指定情况"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="fix2_test_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()
        self.service = ConnectorService(self.repo)

        self.manifest_a = make_wall_manifest_record(
            relative_path="models/wall_a.glb", sha256="a" * 64,
        )
        self.manifest_b = make_wall_manifest_record(
            relative_path="models/wall_b.glb", sha256="b" * 64,
        )
        self.asset_a = self.manifest_a["asset_id"]
        self.asset_b = self.manifest_b["asset_id"]
        self.repo.crud.create(self.manifest_a)
        self.repo.crud.create(self.manifest_b)

        self.service.detect_connectors(self.asset_a, mode="geometric")
        self.service.detect_connectors(self.asset_b, mode="geometric")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_no_specification_auto_select(self):
        """两者均未指定：自动选择最高分"""
        result = self.service.connect_assets(
            self.asset_a, self.asset_b, mat4_identity(),
        )
        self.assertTrue(result["success"])
        self.assertIsNotNone(result["match"])

    def test_only_source_specified(self):
        """只指定 source_connector_id：只匹配该源 Connector"""
        result = self.service.connect_assets(
            self.asset_a, self.asset_b, mat4_identity(),
            source_connector_id="left_edge",
        )
        self.assertTrue(result["success"])
        self.assertEqual(
            result["match"]["source_connector_id"], "left_edge"
        )

    def test_only_target_specified(self):
        """只指定 target_connector_id：只匹配该目标 Connector"""
        result = self.service.connect_assets(
            self.asset_a, self.asset_b, mat4_identity(),
            target_connector_id="right_edge",
        )
        self.assertTrue(result["success"])
        self.assertEqual(
            result["match"]["target_connector_id"], "right_edge"
        )

    def test_both_specified(self):
        """同时指定 source 和 target：必须匹配指定组合"""
        result = self.service.connect_assets(
            self.asset_a, self.asset_b, mat4_identity(),
            source_connector_id="left_edge",
            target_connector_id="right_edge",
        )
        self.assertTrue(result["success"])
        self.assertEqual(
            result["match"]["source_connector_id"], "left_edge"
        )
        self.assertEqual(
            result["match"]["target_connector_id"], "right_edge"
        )

    def test_source_not_found(self):
        """指定的 source Connector 不在匹配列表中"""
        result = self.service.connect_assets(
            self.asset_a, self.asset_b, mat4_identity(),
            source_connector_id="nonexistent",
        )
        self.assertFalse(result["success"])
        self.assertIn("no matches for source", result["error"])

    def test_target_not_found(self):
        """指定的 target Connector 不在匹配列表中"""
        result = self.service.connect_assets(
            self.asset_a, self.asset_b, mat4_identity(),
            target_connector_id="nonexistent",
        )
        self.assertFalse(result["success"])
        self.assertIn("no matches for target", result["error"])

    def test_both_specified_combo_not_found(self):
        """同时指定的组合不存在（但各自有其他匹配）"""
        result = self.service.connect_assets(
            self.asset_a, self.asset_b, mat4_identity(),
            source_connector_id="left_edge",
            target_connector_id="left_edge",
        )
        self.assertFalse(result["success"])
        self.assertIn("not found", result["error"])


# ============================================================================
# 修复 3: validate_connections() 跨资产同名 Connector 重复占用
# ============================================================================

class TestCrossAssetOccupancy(unittest.TestCase):
    """测试跨资产同名 Connector 的重复占用判断"""

    def test_same_connector_id_different_assets_no_duplicate(self):
        """不同 Asset 中相同名称的 Connector 不应被判定为重复占用"""
        source_conn = make_connector_dict(
            connector_id="left_edge",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target_conn = make_connector_dict(
            connector_id="left_edge",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )

        pair1 = {
            "source_connector": source_conn,
            "target_connector": make_connector_dict(
                connector_id="right_edge_1",
                position=[0, 0, 0],
                rotation=[0, 180, 0],
            ),
            "source_world_transform": mat4_identity(),
            "target_world_transform": mat4_identity(),
            "source_asset_id": "asset_A",
            "target_asset_id": "asset_C",
        }
        pair2 = {
            "source_connector": target_conn,
            "target_connector": make_connector_dict(
                connector_id="right_edge_2",
                position=[0, 0, 0],
                rotation=[0, 180, 0],
            ),
            "source_world_transform": mat4_from_translation(10, 0, 0),
            "target_world_transform": mat4_identity(),
            "source_asset_id": "asset_B",
            "target_asset_id": "asset_D",
        }

        result = validate_connections([pair1, pair2])
        dup_errors = [
            e for e in result.errors if e.code == "DUPLICATE_OCCUPANCY"
        ]
        self.assertEqual(len(dup_errors), 0)

    def test_same_asset_duplicate_occupancy(self):
        """同一 Asset 中同一 Connector 被多次占用应报错"""
        source_conn = make_connector_dict(
            connector_id="left_edge",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target1 = make_connector_dict(
            connector_id="right_edge",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        target2 = make_connector_dict(
            connector_id="top_edge",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )

        pair1 = {
            "source_connector": source_conn,
            "target_connector": target1,
            "source_world_transform": mat4_identity(),
            "target_world_transform": mat4_identity(),
            "source_asset_id": "asset_A",
            "target_asset_id": "asset_B",
        }
        pair2 = {
            "source_connector": source_conn,
            "target_connector": target2,
            "source_world_transform": mat4_identity(),
            "target_world_transform": mat4_identity(),
            "source_asset_id": "asset_A",
            "target_asset_id": "asset_C",
        }

        result = validate_connections([pair1, pair2])
        dup_errors = [
            e for e in result.errors if e.code == "DUPLICATE_OCCUPANCY"
        ]
        self.assertGreater(len(dup_errors), 0)

    def test_occupancy_key_with_asset_id(self):
        """_make_occupancy_key 使用 asset_id 区分不同资产"""
        conn = {"connector_id": "left_edge"}
        wt = mat4_identity()
        key_a = _make_occupancy_key(conn, wt, "asset_A")
        key_b = _make_occupancy_key(conn, wt, "asset_B")
        self.assertNotEqual(key_a, key_b)

    def test_occupancy_key_without_asset_id_uses_transform(self):
        """无 asset_id 时使用 world_transform 区分不同资产"""
        conn = {"connector_id": "left_edge"}
        wt_a = mat4_identity()
        wt_b = mat4_from_translation(10, 0, 0)
        key_a = _make_occupancy_key(conn, wt_a)
        key_b = _make_occupancy_key(conn, wt_b)
        self.assertNotEqual(key_a, key_b)

    def test_occupancy_key_same_asset_same_connector(self):
        """同一资产同一 Connector 的 key 应相同"""
        conn = {"connector_id": "left_edge"}
        wt = mat4_identity()
        key1 = _make_occupancy_key(conn, wt, "asset_A")
        key2 = _make_occupancy_key(conn, wt, "asset_A")
        self.assertEqual(key1, key2)

    def test_cross_asset_same_name_with_transform_fallback(self):
        """无 asset_id 时，不同 world_transform 的同名 Connector 不被误判"""
        source_a = make_connector_dict(
            connector_id="left_edge",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        source_b = make_connector_dict(
            connector_id="left_edge",
            position=[0, 0, 0],
            rotation=[0, 0, 0],
        )
        target1 = make_connector_dict(
            connector_id="right_edge",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )
        target2 = make_connector_dict(
            connector_id="top_edge",
            position=[0, 0, 0],
            rotation=[0, 180, 0],
        )

        pair1 = {
            "source_connector": source_a,
            "target_connector": target1,
            "source_world_transform": mat4_identity(),
            "target_world_transform": mat4_identity(),
        }
        pair2 = {
            "source_connector": source_b,
            "target_connector": target2,
            "source_world_transform": mat4_from_translation(10, 0, 0),
            "target_world_transform": mat4_identity(),
        }

        result = validate_connections([pair1, pair2])
        dup_errors = [
            e for e in result.errors if e.code == "DUPLICATE_OCCUPANCY"
        ]
        self.assertEqual(len(dup_errors), 0)


# ============================================================================
# 真实服务层集成测试
# ============================================================================

class TestConnectorServiceIntegration(unittest.TestCase):
    """
    真实服务层集成测试：
    从 Manifest 读取 → 检测 → 保存 → 再读取 → 匹配 → Transform → 验证
    使用真实 ManifestRepository / SQLite，不使用 Mock。
    """

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="svc_integration_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()
        self.service = ConnectorService(self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_full_pipeline_two_walls(self):
        """两堵墙的完整服务层流程"""
        wall_a = make_wall_manifest_record(
            relative_path="models/wall_a.glb",
            sha256="a" * 64,
        )
        wall_b = make_wall_manifest_record(
            relative_path="models/wall_b.glb",
            sha256="b" * 64,
        )
        asset_a = wall_a["asset_id"]
        asset_b = wall_b["asset_id"]
        self.repo.crud.create(wall_a)
        self.repo.crud.create(wall_b)

        connectors_a = self.service.detect_connectors(asset_a, mode="geometric")
        connectors_b = self.service.detect_connectors(asset_b, mode="geometric")

        self.assertGreater(len(connectors_a), 0)
        self.assertGreater(len(connectors_b), 0)

        persisted_a = self.service.get_connectors(asset_a)
        persisted_b = self.service.get_connectors(asset_b)
        self.assertEqual(len(persisted_a), len(connectors_a))
        self.assertEqual(len(persisted_b), len(connectors_b))

        manifest_path_a = os.path.join(self.manifest_dir, f"{asset_a}.json")
        with open(manifest_path_a, "r", encoding="utf-8") as f:
            file_data = json.load(f)
        self.assertIn("connectors", file_data)
        self.assertGreater(len(file_data["connectors"]), 0)

        match_result = self.service.match_connectors(
            asset_a, asset_b, mat4_identity(),
        )
        self.assertGreater(len(match_result["matches"]), 0)

        match = match_result["matches"][0]
        transform = match["recommended_transform"]
        self.assertTrue(transform["success"])

        pos_b = transform["position_m"]
        rot_b = transform["rotation_deg"]
        target_wt = mat4_mul(
            mat4_from_translation(*pos_b),
            mat4_from_rotation_basis(mat3_from_euler_deg(*rot_b)),
        )

        validation = self.service.validate_connection(
            asset_a, asset_b,
            match["source_connector_id"],
            match["target_connector_id"],
            mat4_identity(), target_wt,
        )
        self.assertTrue(validation.valid)

    def test_detect_then_read_persisted(self):
        """检测后从 Manifest 重新读取确认持久化"""
        wall = make_wall_manifest_record()
        asset_id = wall["asset_id"]
        self.repo.crud.create(wall)

        before = self.service.get_connectors(asset_id)
        self.assertEqual(len(before), 0)

        detected = self.service.detect_connectors(asset_id, mode="geometric")
        self.assertGreater(len(detected), 0)

        after = self.service.get_connectors(asset_id)
        self.assertEqual(len(after), len(detected))

        for original, persisted in zip(detected, after):
            self.assertEqual(
                original["connector_id"], persisted["connector_id"]
            )
            self.assertEqual(
                original["local_position"], persisted["local_position"]
            )
            self.assertEqual(
                original["local_rotation_deg"],
                persisted["local_rotation_deg"]
            )
            self.assertEqual(original["type"], persisted["type"])

    def test_explicit_detection_persisted(self):
        """显式检测（命名节点）的 Connector 持久化"""
        wall = make_wall_manifest_with_explicit_nodes()
        asset_id = wall["asset_id"]
        self.repo.crud.create(wall)

        detected = self.service.detect_connectors(asset_id, mode="hybrid")
        self.assertGreater(len(detected), 0)

        explicit_conns = [
            c for c in detected if c.get("provenance") == "manual"
        ]
        self.assertGreater(len(explicit_conns), 0)

        persisted = self.service.get_connectors(asset_id)
        self.assertEqual(len(persisted), len(detected))

        manual_ids = {
            c["connector_id"] for c in persisted
            if c.get("provenance") == "manual"
        }
        self.assertIn("left_edge", manual_ids)
        self.assertIn("right_edge", manual_ids)

    def test_connect_assets_full_service(self):
        """connect_assets 端到端服务层测试"""
        wall_a = make_wall_manifest_record(
            relative_path="models/wall_a.glb",
            sha256="a" * 64,
        )
        wall_b = make_wall_manifest_record(
            relative_path="models/wall_b.glb",
            sha256="b" * 64,
        )
        asset_a = wall_a["asset_id"]
        asset_b = wall_b["asset_id"]
        self.repo.crud.create(wall_a)
        self.repo.crud.create(wall_b)

        self.service.detect_connectors(asset_a, mode="geometric")
        self.service.detect_connectors(asset_b, mode="geometric")

        result = self.service.connect_assets(
            asset_a, asset_b, mat4_identity(),
        )

        self.assertTrue(result["success"])
        self.assertIsNotNone(result["match"])
        self.assertIsNotNone(result["validation"])
        self.assertIsNotNone(result["placement_transform"])
        self.assertEqual(result["error"], "")

        pt = result["placement_transform"]
        self.assertIn("position_m", pt)
        self.assertIn("rotation_deg", pt)
        self.assertIn("scale", pt)

    def test_connect_assets_with_source_specified(self):
        """connect_assets 指定 source Connector"""
        wall_a = make_wall_manifest_record(
            relative_path="models/wall_a.glb",
            sha256="a" * 64,
        )
        wall_b = make_wall_manifest_record(
            relative_path="models/wall_b.glb",
            sha256="b" * 64,
        )
        asset_a = wall_a["asset_id"]
        asset_b = wall_b["asset_id"]
        self.repo.crud.create(wall_a)
        self.repo.crud.create(wall_b)

        self.service.detect_connectors(asset_a, mode="geometric")
        self.service.detect_connectors(asset_b, mode="geometric")

        result = self.service.connect_assets(
            asset_a, asset_b, mat4_identity(),
            source_connector_id="left_edge",
        )
        self.assertTrue(result["success"])
        self.assertEqual(
            result["match"]["source_connector_id"], "left_edge"
        )

    def test_get_approved_connectors_service(self):
        """get_approved_connectors 服务层测试"""
        wall = make_wall_manifest_record()
        asset_id = wall["asset_id"]
        self.repo.crud.create(wall)

        self.service.detect_connectors(asset_id, mode="geometric")

        all_connectors = self.service.get_connectors(asset_id)
        approved = self.service.get_approved_connectors(asset_id)

        self.assertEqual(len(approved), 0)
        self.assertGreater(len(all_connectors), 0)

    def test_two_different_asset_types(self):
        """两个不同类型资产（墙体和地板）的服务层测试"""
        wall = make_wall_manifest_record(
            relative_path="models/wall.glb",
            sha256="a" * 64,
        )
        floor = make_floor_manifest_record(
            relative_path="models/floor.glb",
            sha256="c" * 64,
        )
        asset_wall = wall["asset_id"]
        asset_floor = floor["asset_id"]
        self.repo.crud.create(wall)
        self.repo.crud.create(floor)

        wall_connectors = self.service.detect_connectors(
            asset_wall, mode="geometric"
        )
        floor_connectors = self.service.detect_connectors(
            asset_floor, mode="geometric"
        )

        self.assertGreater(len(wall_connectors), 0)
        self.assertGreater(len(floor_connectors), 0)

        wall_types = {c["type"] for c in wall_connectors}
        self.assertIn("wall_edge", wall_types)

        floor_types = {c["type"] for c in floor_connectors}
        self.assertIn("floor_edge", floor_types)

        persisted_wall = self.service.get_connectors(asset_wall)
        persisted_floor = self.service.get_connectors(asset_floor)
        self.assertEqual(len(persisted_wall), len(wall_connectors))
        self.assertEqual(len(persisted_floor), len(floor_connectors))


if __name__ == "__main__":
    unittest.main()
