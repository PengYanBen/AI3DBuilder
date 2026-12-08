"""
Phase 4 Task 1 — Connector Repository CRUD 和持久化测试

测试覆盖：
- 有效 Connector 创建和 Schema 验证
- 无效和不完整 Connector 被拒绝
- 重复 Connector ID 处理
- Create / Read / Update / Delete 行为
- 实际 Manifest 文件持久化和重载
- 外部 Connector JSON 文件读取和验证
- 失败处理（不产生假成功）
- 多 Connector 管理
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

from connector.exceptions import (
    ConnectorDuplicateError,
    ConnectorNotFoundError,
    ConnectorValidationError,
)
from connector.models import ConnectorType, Provenance, ReviewStatus
from connector.repository import (
    ConnectorRepository,
    validate_connector_data,
    validate_connectors_unique,
)
from manifest_repository import ManifestRepository
from manifest_writer import (
    create_manifest_record, generate_asset_id, load_manifest, save_manifest,
    validate_manifest_record,
)


def make_test_manifest(
    library_id="test_lib",
    relative_path="models/wall.glb",
    sha256="a" * 64,
    file_size=1024,
):
    """创建测试用 manifest 记录"""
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
    return create_manifest_record(
        library_id=library_id,
        relative_path=relative_path,
        extension=".glb",
        sha256=sha256,
        file_size_bytes=file_size,
        analysis_result=analysis_result,
    )


def make_valid_connector_data(connector_id="left_edge"):
    """创建有效的 Connector 数据字典"""
    return {
        "connector_id": connector_id,
        "type": "wall_edge",
        "local_position": [-2.0, 0.0, 1.5],
        "local_rotation_deg": [0.0, 90.0, 0.0],
        "compatibility_tags": ["wall"],
        "profile": {"width_m": 0.25, "height_m": 3.0, "depth_m": 0.25},
        "provenance": "manual",
        "confidence": 1.0,
        "review_status": "approved",
        "notes": "",
    }


class TestValidateConnectorData(unittest.TestCase):
    """validate_connector_data 验证函数测试"""

    def test_valid_connector_passes_validation(self):
        """T1: 有效 Connector 通过验证"""
        data = make_valid_connector_data()
        validate_connector_data(data)  # 不抛异常即通过

    def test_missing_required_field_rejected(self):
        """T2: 缺少必需字段被拒绝"""
        data = make_valid_connector_data()
        del data["connector_id"]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("connector_id", str(ctx.exception))

    def test_invalid_type_rejected(self):
        """T3: 无效 type 被拒绝"""
        data = make_valid_connector_data()
        data["type"] = "invalid_type"
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("Invalid type", str(ctx.exception))

    def test_invalid_provenance_rejected(self):
        """T4: 无效 provenance 被拒绝"""
        data = make_valid_connector_data()
        data["provenance"] = "invalid"
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("provenance", str(ctx.exception))

    def test_confidence_out_of_range_rejected(self):
        """T5: confidence 超出范围被拒绝"""
        data = make_valid_connector_data()
        data["confidence"] = 1.5
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("confidence", str(ctx.exception))

    def test_profile_depth_m_zero_rejected(self):
        """T6: profile.depth_m=0 被 Schema exclusiveMinimum:0 拒绝"""
        data = make_valid_connector_data()
        data["profile"]["depth_m"] = 0.0
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("exclusiveMinimum", str(ctx.exception))

    def test_profile_invalid_key_rejected(self):
        """T7: profile 中无效键被拒绝"""
        data = make_valid_connector_data()
        data["profile"]["invalid_key"] = 1.0
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("Invalid profile key", str(ctx.exception))

    def test_local_position_not_array_rejected(self):
        """T8: local_position 不是数组被拒绝"""
        data = make_valid_connector_data()
        data["local_position"] = "not_array"
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("local_position", str(ctx.exception))

    def test_local_rotation_deg_wrong_length_rejected(self):
        """T9: local_rotation_deg 长度错误被拒绝"""
        data = make_valid_connector_data()
        data["local_rotation_deg"] = [0, 0]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("local_rotation_deg", str(ctx.exception))

    def test_notes_too_long_rejected(self):
        """T10: notes 超过 1000 字符被拒绝"""
        data = make_valid_connector_data()
        data["notes"] = "x" * 1001
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("notes", str(ctx.exception))

    def test_duplicate_compatibility_tags_rejected(self):
        """T11: compatibility_tags 中重复值被拒绝"""
        data = make_valid_connector_data()
        data["compatibility_tags"] = ["wall", "wall"]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("unique", str(ctx.exception))


class TestValidateConnectorsUnique(unittest.TestCase):
    """validate_connectors_unique 唯一性验证"""

    def test_unique_ids_pass(self):
        """T12: 唯一 ID 通过验证"""
        connectors = [
            {"connector_id": "left_edge"},
            {"connector_id": "right_edge"},
        ]
        validate_connectors_unique(connectors)  # 不抛异常即通过

    def test_duplicate_ids_rejected(self):
        """T13: 重复 ID 被拒绝"""
        connectors = [
            {"connector_id": "left_edge"},
            {"connector_id": "left_edge"},
        ]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connectors_unique(connectors)
        self.assertIn("Duplicate", str(ctx.exception))


class TestConnectorRepositoryCRUD(unittest.TestCase):
    """ConnectorRepository CRUD 操作 + Manifest 持久化"""

    def setUp(self):
        """每个测试创建独立的临时目录和数据库"""
        self.tmpdir = tempfile.mkdtemp(prefix="connector_test_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

        # 创建一个测试资产
        self.manifest = make_test_manifest()
        self.asset_id = self.manifest["asset_id"]
        self.repo.crud.create(self.manifest)

        self.conn_repo = ConnectorRepository(self.repo)

    def tearDown(self):
        """清理临时目录"""
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_add_connector_and_persist(self):
        """T14: 添加 Connector 并验证 Manifest 文件持久化"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        # 从 Manifest 文件直接读取验证持久化
        manifest_path = os.path.join(
            self.manifest_dir, f"{self.asset_id}.json"
        )
        with open(manifest_path, "r", encoding="utf-8") as f:
            persisted = json.load(f)

        self.assertIn("connectors", persisted)
        self.assertEqual(len(persisted["connectors"]), 1)
        self.assertEqual(
            persisted["connectors"][0]["connector_id"], "left_edge"
        )

    def test_get_connectors(self):
        """T15: 读取资产的所有 Connector"""
        conn1 = make_valid_connector_data("left_edge")
        conn2 = make_valid_connector_data("right_edge")
        self.conn_repo.add_connector(self.asset_id, conn1)
        self.conn_repo.add_connector(self.asset_id, conn2)

        connectors = self.conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 2)
        ids = {c["connector_id"] for c in connectors}
        self.assertEqual(ids, {"left_edge", "right_edge"})

    def test_get_single_connector(self):
        """T16: 获取单个 Connector"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        result = self.conn_repo.get_connector(self.asset_id, "left_edge")
        self.assertIsNotNone(result)
        self.assertEqual(result["connector_id"], "left_edge")

        # 不存在的 Connector
        result = self.conn_repo.get_connector(self.asset_id, "nonexistent")
        self.assertIsNone(result)

    def test_update_connector(self):
        """T17: 更新 Connector 字段"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        updated = self.conn_repo.update_connector(
            self.asset_id, "left_edge",
            {"confidence": 0.8, "review_status": "approved"},
        )
        self.assertEqual(updated["confidence"], 0.8)
        self.assertEqual(updated["review_status"], "approved")
        # connector_id 不变
        self.assertEqual(updated["connector_id"], "left_edge")

        # 验证持久化
        result = self.conn_repo.get_connector(self.asset_id, "left_edge")
        self.assertEqual(result["confidence"], 0.8)

    def test_delete_connector(self):
        """T18: 删除 Connector 并验证持久化"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        result = self.conn_repo.delete_connector(self.asset_id, "left_edge")
        self.assertTrue(result)

        # 验证已删除
        result = self.conn_repo.get_connector(self.asset_id, "left_edge")
        self.assertIsNone(result)

        # 验证 Manifest 文件持久化
        connectors = self.conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 0)

    def test_delete_nonexistent_connector(self):
        """T19: 删除不存在的 Connector 返回 False"""
        result = self.conn_repo.delete_connector(self.asset_id, "nonexistent")
        self.assertFalse(result)

    def test_duplicate_connector_id_rejected(self):
        """T20: 重复 Connector ID 被拒绝"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        with self.assertRaises(ConnectorDuplicateError) as ctx:
            self.conn_repo.add_connector(self.asset_id, conn_data)
        self.assertIn("left_edge", str(ctx.exception))

    def test_invalid_connector_data_rejected(self):
        """T21: 无效 Connector 数据被拒绝"""
        bad_data = make_valid_connector_data()
        bad_data["type"] = "invalid_type"
        with self.assertRaises(ConnectorValidationError):
            self.conn_repo.add_connector(self.asset_id, bad_data)

    def test_add_connector_to_nonexistent_asset(self):
        """T22: 向不存在的资产添加 Connector 抛出异常"""
        conn_data = make_valid_connector_data()
        with self.assertRaises(ConnectorNotFoundError):
            self.conn_repo.add_connector("nonexistent_asset", conn_data)

    def test_multiple_connectors_management(self):
        """T23: 一个资产多个 Connector 管理"""
        connectors_to_add = [
            make_valid_connector_data("left_edge"),
            make_valid_connector_data("right_edge"),
            {
                "connector_id": "top",
                "type": "wall_top",
                "local_position": [0.0, 0.0, 3.0],
                "local_rotation_deg": [180.0, 0.0, 0.0],
                "provenance": "rule_generated",
                "confidence": 0.7,
                "review_status": "needs_review",
            },
            {
                "connector_id": "bottom",
                "type": "wall_bottom",
                "local_position": [0.0, 0.0, 0.0],
                "local_rotation_deg": [0.0, 0.0, 0.0],
                "provenance": "rule_generated",
                "confidence": 0.7,
                "review_status": "needs_review",
            },
        ]

        for conn in connectors_to_add:
            self.conn_repo.add_connector(self.asset_id, conn)

        all_connectors = self.conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(all_connectors), 4)

        # 删除一个
        self.conn_repo.delete_connector(self.asset_id, "top")
        all_connectors = self.conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(all_connectors), 3)

        # 更新一个
        self.conn_repo.update_connector(
            self.asset_id, "bottom",
            {"review_status": "approved", "confidence": 0.9},
        )
        bottom = self.conn_repo.get_connector(self.asset_id, "bottom")
        self.assertEqual(bottom["review_status"], "approved")
        self.assertEqual(bottom["confidence"], 0.9)

    def test_manifest_reload_after_connector_ops(self):
        """T24: Connector 操作后 Manifest 重载数据一致"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        # 创建新的 ManifestRepository 实例（模拟重启）
        new_repo = ManifestRepository(self.manifest_dir, self.db_path)
        new_conn_repo = ConnectorRepository(new_repo)

        connectors = new_conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 1)
        self.assertEqual(connectors[0]["connector_id"], "left_edge")

    def test_update_nonexistent_connector(self):
        """T25: 更新不存在的 Connector 抛出异常"""
        with self.assertRaises(ConnectorNotFoundError):
            self.conn_repo.update_connector(
                self.asset_id, "nonexistent", {"confidence": 0.9}
            )


class TestExternalConnectorJSON(unittest.TestCase):
    """外部 Connector JSON 文件读取和验证"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="connector_ext_test_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

        self.manifest = make_test_manifest()
        self.asset_id = self.manifest["asset_id"]
        self.repo.crud.create(self.manifest)

        self.conn_repo = ConnectorRepository(self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_load_valid_external_json(self):
        """T26: 读取有效的外部 Connector JSON 文件"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [
                make_valid_connector_data("left_edge"),
                make_valid_connector_data("right_edge"),
            ],
        }
        ext_path = os.path.join(self.tmpdir, "wall.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        result = self.conn_repo.load_external_json(ext_path)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["connector_id"], "left_edge")
        self.assertEqual(result[1]["connector_id"], "right_edge")

    def test_load_external_json_invalid_schema_version(self):
        """T27: 外部 JSON schema_version 不正确被拒绝"""
        ext_data = {
            "schema_version": "2.0",
            "asset_id": self.asset_id,
            "connectors": [],
        }
        ext_path = os.path.join(self.tmpdir, "bad.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(ext_path)
        self.assertIn("schema_version", str(ctx.exception))

    def test_load_external_json_missing_key(self):
        """T28: 外部 JSON 缺少必需键被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            # 缺少 connectors
        }
        ext_path = os.path.join(self.tmpdir, "bad.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(ext_path)
        self.assertIn("connectors", str(ctx.exception))

    def test_load_external_json_duplicate_ids(self):
        """T29: 外部 JSON 中重复 Connector ID 被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [
                make_valid_connector_data("left_edge"),
                make_valid_connector_data("left_edge"),
            ],
        }
        ext_path = os.path.join(self.tmpdir, "dup.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(ext_path)
        self.assertIn("Duplicate", str(ctx.exception))

    def test_import_external_json_to_manifest(self):
        """T30: 导入外部 JSON Connector 到 Manifest"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [
                make_valid_connector_data("left_edge"),
                make_valid_connector_data("right_edge"),
            ],
        }
        ext_path = os.path.join(self.tmpdir, "wall.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        imported = self.conn_repo.import_external_json(ext_path)
        self.assertEqual(len(imported), 2)

        # 验证 Manifest 中已有 Connector
        connectors = self.conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 2)

    def test_import_external_json_id_conflict(self):
        """T31: 导入外部 JSON 时与现有 Connector ID 冲突"""
        # 先添加一个 Connector
        self.conn_repo.add_connector(
            self.asset_id, make_valid_connector_data("left_edge")
        )

        # 外部文件中也有 left_edge
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [
                make_valid_connector_data("left_edge"),
            ],
        }
        ext_path = os.path.join(self.tmpdir, "conflict.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        with self.assertRaises(ConnectorDuplicateError) as ctx:
            self.conn_repo.import_external_json(ext_path)
        self.assertIn("left_edge", str(ctx.exception))

    def test_import_external_json_nonexistent_asset(self):
        """T32: 导入外部 JSON 时 asset_id 不存在"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": "nonexistent_asset",
            "connectors": [make_valid_connector_data("left_edge")],
        }
        ext_path = os.path.join(self.tmpdir, "bad_asset.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        with self.assertRaises(ConnectorNotFoundError):
            self.conn_repo.import_external_json(ext_path)


class TestPhase3Regression(unittest.TestCase):
    """Phase 3 回归兼容性：现有 Manifest 不受 Connector 模块影响"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="connector_regress_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_manifest_without_connectors_still_works(self):
        """T33: 没有 connectors 字段的 Manifest 仍然正常工作"""
        manifest = make_test_manifest()
        self.repo.crud.create(manifest)

        # 读取正常
        record = self.repo.crud.read(manifest["asset_id"])
        self.assertIsNotNone(record)
        self.assertNotIn("connectors", record)

        # ConnectorRepository 返回空列表
        conn_repo = ConnectorRepository(self.repo)
        connectors = conn_repo.get_connectors(manifest["asset_id"])
        self.assertEqual(connectors, [])

    def test_manifest_with_connectors_field_validates(self):
        """T34: 有 connectors 字段的 Manifest 通过 Manifest 验证"""
        manifest = make_test_manifest()
        manifest["connectors"] = [make_valid_connector_data("left_edge")]
        self.repo.crud.create(manifest)

        # 读取正常
        record = self.repo.crud.read(manifest["asset_id"])
        self.assertIsNotNone(record)
        self.assertIn("connectors", record)
        self.assertEqual(len(record["connectors"]), 1)

    def test_existing_manifest_search_still_works(self):
        """T35: 现有搜索功能不受 Connector 影响"""
        manifest = make_test_manifest()
        self.repo.crud.create(manifest)

        results = self.repo.search.search(category="other")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], manifest["asset_id"])


class TestSchemaCompatibilityRegression(unittest.TestCase):
    """
    P0 Contract Compatibility 回归测试。

    验证 Connector 实现严格遵循 asset_manifest_v2.json $defs.connector 定义。
    """

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="connector_schema_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

        self.manifest = make_test_manifest()
        self.asset_id = self.manifest["asset_id"]
        self.repo.crud.create(self.manifest)

        self.conn_repo = ConnectorRepository(self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    # ---- Test 1: 有效 Connector 匹配 $defs.connector ----

    def test_r1_valid_connector_matches_schema(self):
        """R1: 有效 Connector 序列化结果匹配 $defs.connector 所有约束"""
        conn = make_valid_connector_data("left_edge")
        validate_connector_data(conn)  # 不抛异常即通过

        # 验证所有 required 字段存在
        required = ["connector_id", "type", "local_position",
                    "local_rotation_deg", "provenance", "confidence",
                    "review_status"]
        for field in required:
            self.assertIn(field, conn)

        # 验证 type 是合法枚举
        self.assertIn(conn["type"], ConnectorType.ALL)

        # 验证 provenance 是合法枚举
        self.assertIn(conn["provenance"], Provenance.ALL)

        # 验证 review_status 是合法枚举
        self.assertIn(conn["review_status"], ReviewStatus.ALL)

        # 验证 confidence 在 [0, 1]
        self.assertTrue(0 <= conn["confidence"] <= 1)

        # 验证 local_position / local_rotation_deg 是 3 元素数组
        self.assertEqual(len(conn["local_position"]), 3)
        self.assertEqual(len(conn["local_rotation_deg"]), 3)

        # 验证 profile 只有 width_m/height_m/depth_m 且都 > 0
        if "profile" in conn:
            for key in conn["profile"]:
                self.assertIn(key, {"width_m", "height_m", "depth_m"})
                self.assertTrue(conn["profile"][key] > 0)

    # ---- Test 2: 每个无效枚举值被拒绝 ----

    def test_r2_all_invalid_type_enums_rejected(self):
        """R2: 所有非法 type 枚举值被拒绝"""
        invalid_types = [
            "wall_corner", "ceiling_edge", "pillar_top", "pillar_bottom",
            "door_frame", "window_frame", "open_slot",
            "auto_detected", "imported", "pending", "reviewed",
            "invalid_type", "", "WALL_EDGE",
        ]
        for bad_type in invalid_types:
            data = make_valid_connector_data()
            data["type"] = bad_type
            with self.assertRaises(ConnectorValidationError,
                                   msg=f"type='{bad_type}' should be rejected"):
                validate_connector_data(data)

    def test_r2b_all_valid_type_enums_accepted(self):
        """R2b: 所有合法 type 枚举值通过验证"""
        valid_types = [
            "wall_edge", "wall_top", "wall_bottom", "door_opening",
            "window_opening", "floor_edge", "roof_edge", "road_edge",
            "generic_attach",
        ]
        for good_type in valid_types:
            data = make_valid_connector_data()
            data["type"] = good_type
            validate_connector_data(data)  # 不抛异常即通过

    def test_r2c_all_invalid_provenance_enums_rejected(self):
        """R2c: 所有非法 provenance 枚举值被拒绝"""
        invalid_provenances = [
            "auto_detected", "imported", "unknown", "ai", "rules",
            "", "MANUAL",
        ]
        for bad_prov in invalid_provenances:
            data = make_valid_connector_data()
            data["provenance"] = bad_prov
            with self.assertRaises(ConnectorValidationError,
                                   msg=f"provenance='{bad_prov}' should be rejected"):
                validate_connector_data(data)

    def test_r2d_all_valid_provenance_enums_accepted(self):
        """R2d: 所有合法 provenance 枚举值通过验证"""
        for good_prov in Provenance.ALL:
            data = make_valid_connector_data()
            data["provenance"] = good_prov
            validate_connector_data(data)

    def test_r2e_all_invalid_review_status_enums_rejected(self):
        """R2e: 所有非法 review_status 枚举值被拒绝"""
        invalid_statuses = [
            "pending", "reviewed", "unknown", "ok", "done",
            "", "APPROVED",
        ]
        for bad_status in invalid_statuses:
            data = make_valid_connector_data()
            data["review_status"] = bad_status
            with self.assertRaises(ConnectorValidationError,
                                   msg=f"review_status='{bad_status}' should be rejected"):
                validate_connector_data(data)

    def test_r2f_all_valid_review_status_enums_accepted(self):
        """R2f: 所有合法 review_status 枚举值通过验证"""
        for good_status in ReviewStatus.ALL:
            data = make_valid_connector_data()
            data["review_status"] = good_status
            validate_connector_data(data)

    # ---- Test 3: 缺少 confidence 被拒绝 ----

    def test_r3_missing_confidence_rejected(self):
        """R3: 缺少 confidence 字段被拒绝"""
        data = make_valid_connector_data()
        del data["confidence"]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("confidence", str(ctx.exception))

    # ---- Test 4: connector_type 不被静默接受为 type 的替代 ----

    def test_r4_connector_type_field_rejected(self):
        """R4: connector_type 字段不被静默接受（additionalProperties: false）"""
        data = make_valid_connector_data()
        # 添加 connector_type（错误字段名）
        data["connector_type"] = "wall_edge"
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("Unknown fields", str(ctx.exception))
        self.assertIn("connector_type", str(ctx.exception))

    def test_r4b_connector_type_without_type_rejected(self):
        """R4b: 只有 connector_type 没有 type 被拒绝（不会静默接受）"""
        data = make_valid_connector_data()
        data["connector_type"] = data.pop("type")
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        # 应该报告缺少 type 和未知字段 connector_type
        self.assertIn("Unknown fields", str(ctx.exception))

    # ---- Test 5: profile.type 被拒绝 ----

    def test_r5_profile_type_rejected(self):
        """R5: profile.type 字段被拒绝（profile 只有 width_m/height_m/depth_m）"""
        data = make_valid_connector_data()
        data["profile"]["type"] = "rectangular"
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("Invalid profile key", str(ctx.exception))
        self.assertIn("type", str(ctx.exception))

    # ---- Test 6: 所有 provenance 和 review_status 值被强制执行 ----

    def test_r6_all_provenance_values_enforced(self):
        """R6: 所有 3 种 provenance 值被强制执行（合法通过，非法拒绝）"""
        # 合法值通过
        for prov in Provenance.ALL:
            data = make_valid_connector_data()
            data["provenance"] = prov
            validate_connector_data(data)

        # 非法值拒绝
        for prov in ["auto_detected", "imported", "unknown", ""]:
            data = make_valid_connector_data()
            data["provenance"] = prov
            with self.assertRaises(ConnectorValidationError):
                validate_connector_data(data)

    def test_r6b_all_review_status_values_enforced(self):
        """R6b: 所有 4 种 review_status 值被强制执行（合法通过，非法拒绝）"""
        # 合法值通过
        for status in ReviewStatus.ALL:
            data = make_valid_connector_data()
            data["review_status"] = status
            validate_connector_data(data)

        # 非法值拒绝
        for status in ["pending", "reviewed", "unknown", ""]:
            data = make_valid_connector_data()
            data["review_status"] = status
            with self.assertRaises(ConnectorValidationError):
                validate_connector_data(data)

    # ---- Test 7: 完整 Manifest 包含有效 connectors 通过验证 ----

    def test_r7_manifest_with_valid_connectors_passes_validation(self):
        """R7: 完整 Manifest 包含有效 connectors 通过 validate_manifest_record"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            make_valid_connector_data("left_edge"),
            make_valid_connector_data("right_edge"),
        ]
        # validate_manifest_record 应通过
        result = validate_manifest_record(manifest)
        self.assertTrue(result)

    # ---- Test 8: 完整 Manifest 包含无效 connectors 被拒绝 ----

    def test_r8_manifest_with_invalid_connectors_rejected(self):
        """R8: 完整 Manifest 包含无效 connectors 被 validate_manifest_record 拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "bad",
                "type": "wall_corner",  # 不在枚举中
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                "confidence": 0.5,
                "review_status": "unreviewed",
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("invalid type", str(ctx.exception).lower())

    def test_r8b_manifest_with_missing_confidence_rejected(self):
        """R8b: Manifest 中 connector 缺少 confidence 被 validate_manifest_record 拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "bad",
                "type": "wall_edge",
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                # 缺少 confidence
                "review_status": "unreviewed",
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("confidence", str(ctx.exception).lower())

    def test_r8c_manifest_with_invalid_provenance_rejected(self):
        """R8c: Manifest 中 connector 有非法 provenance 被 validate_manifest_record 拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "bad",
                "type": "wall_edge",
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "auto_detected",  # 不在枚举中
                "confidence": 0.5,
                "review_status": "unreviewed",
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("provenance", str(ctx.exception).lower())

    # ---- Test 9: CRUD 持久化和重载保持精确的 Schema 兼容表示 ----

    def test_r9_crud_persistence_preserves_schema_representation(self):
        """R9: CRUD 持久化和重载保持精确的 Schema 兼容表示"""
        # 添加 Connector
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        # 从 Manifest 文件直接读取
        manifest_path = os.path.join(
            self.manifest_dir, f"{self.asset_id}.json"
        )
        with open(manifest_path, "r", encoding="utf-8") as f:
            persisted = json.load(f)

        # 验证 connectors 在持久化 JSON 中
        self.assertIn("connectors", persisted)
        self.assertEqual(len(persisted["connectors"]), 1)

        # 验证持久化的 connector 精确匹配 Schema
        persisted_conn = persisted["connectors"][0]
        validate_connector_data(persisted_conn)  # 不抛异常即通过

        # 验证所有 required 字段存在且值正确
        self.assertEqual(persisted_conn["connector_id"], "left_edge")
        self.assertEqual(persisted_conn["type"], "wall_edge")
        self.assertEqual(persisted_conn["local_position"], [-2.0, 0.0, 1.5])
        self.assertEqual(persisted_conn["local_rotation_deg"], [0.0, 90.0, 0.0])
        self.assertEqual(persisted_conn["provenance"], "manual")
        self.assertEqual(persisted_conn["confidence"], 1.0)
        self.assertEqual(persisted_conn["review_status"], "approved")

        # 验证可选字段也正确持久化
        self.assertEqual(persisted_conn["compatibility_tags"], ["wall"])
        self.assertEqual(
            persisted_conn["profile"],
            {"width_m": 0.25, "height_m": 3.0, "depth_m": 0.25}
        )

        # 验证现有 Manifest 字段未被破坏
        self.assertEqual(persisted_conn["connector_id"], "left_edge")
        self.assertIn("schema_version", persisted)
        self.assertIn("asset_id", persisted)
        self.assertIn("source", persisted)
        self.assertIn("analysis", persisted)
        self.assertIn("classification", persisted)
        self.assertIn("review", persisted)

    def test_r9b_reload_after_update_preserves_schema(self):
        """R9b: 更新后重载保持 Schema 兼容表示"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        # 更新
        self.conn_repo.update_connector(
            self.asset_id, "left_edge",
            {"confidence": 0.8, "review_status": "needs_review"},
        )

        # 创建新 ManifestRepository 实例（模拟重启）
        new_repo = ManifestRepository(self.manifest_dir, self.db_path)
        new_conn_repo = ConnectorRepository(new_repo)

        connectors = new_conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 1)

        # 验证重载的 connector 仍然通过 Schema 验证
        validate_connector_data(connectors[0])
        self.assertEqual(connectors[0]["confidence"], 0.8)
        self.assertEqual(connectors[0]["review_status"], "needs_review")

    def test_r9c_delete_preserves_other_connectors_and_manifest(self):
        """R9c: 删除一个 Connector 保持其他 Connector 和 Manifest 字段完整"""
        conn1 = make_valid_connector_data("left_edge")
        conn2 = make_valid_connector_data("right_edge")
        self.conn_repo.add_connector(self.asset_id, conn1)
        self.conn_repo.add_connector(self.asset_id, conn2)

        # 删除 left_edge
        self.conn_repo.delete_connector(self.asset_id, "left_edge")

        # 重载验证
        new_repo = ManifestRepository(self.manifest_dir, self.db_path)
        new_conn_repo = ConnectorRepository(new_repo)
        connectors = new_conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 1)
        self.assertEqual(connectors[0]["connector_id"], "right_edge")
        validate_connector_data(connectors[0])  # 不抛异常即通过

        # 验证 Manifest 其他字段完整
        record = new_repo.crud.read(self.asset_id)
        self.assertIn("schema_version", record)
        self.assertIn("source", record)
        self.assertIn("analysis", record)
        self.assertIn("classification", record)
        self.assertIn("review", record)

    def test_r9d_invalid_connector_cannot_be_persisted(self):
        """R9d: 无效 Connector 数据不能被持久化到 Manifest"""
        bad_data = make_valid_connector_data()
        bad_data["type"] = "wall_corner"  # 不在枚举中

        with self.assertRaises(ConnectorValidationError):
            self.conn_repo.add_connector(self.asset_id, bad_data)

        # 验证 Manifest 中没有 connectors（因为添加失败）
        record = self.repo.crud.read(self.asset_id)
        self.assertNotIn("connectors", record)


class TestNumericValidationHardening(unittest.TestCase):
    """
    Task 1 — 数值验证加固：拒绝布尔值、NaN、Infinity。

    JSON Schema type:number 不接受布尔值（Python isinstance(True, int) == True）
    和 NaN/Infinity（JSON 标准不支持非有限数值）。
    """

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="connector_numeric_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

        self.manifest = make_test_manifest()
        self.asset_id = self.manifest["asset_id"]
        self.repo.crud.create(self.manifest)

        self.conn_repo = ConnectorRepository(self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    # ---- 布尔值被拒绝 ----

    def test_h1_boolean_in_local_position_rejected(self):
        """H1: local_position 中布尔值被拒绝"""
        data = make_valid_connector_data()
        data["local_position"] = [True, 0.0, 0.0]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("boolean", str(ctx.exception))

    def test_h2_boolean_in_local_rotation_deg_rejected(self):
        """H2: local_rotation_deg 中布尔值被拒绝"""
        data = make_valid_connector_data()
        data["local_rotation_deg"] = [0.0, False, 0.0]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("boolean", str(ctx.exception))

    def test_h3_boolean_confidence_rejected(self):
        """H3: confidence 为布尔值被拒绝"""
        data = make_valid_connector_data()
        data["confidence"] = True
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("boolean", str(ctx.exception))

    def test_h4_boolean_in_profile_rejected(self):
        """H4: profile 中布尔值被拒绝"""
        data = make_valid_connector_data()
        data["profile"]["width_m"] = True
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("boolean", str(ctx.exception))

    # ---- NaN 被拒绝 ----

    def test_h5_nan_in_local_position_rejected(self):
        """H5: local_position 中 NaN 被拒绝"""
        data = make_valid_connector_data()
        data["local_position"] = [float("nan"), 0.0, 0.0]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    def test_h6_nan_in_local_rotation_deg_rejected(self):
        """H6: local_rotation_deg 中 NaN 被拒绝"""
        data = make_valid_connector_data()
        data["local_rotation_deg"] = [0.0, float("nan"), 0.0]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    def test_h7_nan_confidence_rejected(self):
        """H7: confidence 为 NaN 被拒绝"""
        data = make_valid_connector_data()
        data["confidence"] = float("nan")
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    def test_h8_nan_in_profile_rejected(self):
        """H8: profile 中 NaN 被拒绝"""
        data = make_valid_connector_data()
        data["profile"]["height_m"] = float("nan")
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    # ---- Infinity 被拒绝 ----

    def test_h9_infinity_in_local_position_rejected(self):
        """H9: local_position 中 Infinity 被拒绝"""
        data = make_valid_connector_data()
        data["local_position"] = [float("inf"), 0.0, 0.0]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    def test_h10_infinity_in_local_rotation_deg_rejected(self):
        """H10: local_rotation_deg 中 Infinity 被拒绝"""
        data = make_valid_connector_data()
        data["local_rotation_deg"] = [0.0, float("inf"), 0.0]
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    def test_h11_infinity_confidence_rejected(self):
        """H11: confidence 为 Infinity 被拒绝"""
        data = make_valid_connector_data()
        data["confidence"] = float("inf")
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    def test_h12_neg_infinity_in_profile_rejected(self):
        """H12: profile 中 -Infinity 被拒绝"""
        data = make_valid_connector_data()
        data["profile"]["depth_m"] = float("-inf")
        with self.assertRaises(ConnectorValidationError) as ctx:
            validate_connector_data(data)
        self.assertIn("finite", str(ctx.exception))

    # ---- 合法数值仍然通过 ----

    def test_h13_integer_values_accepted(self):
        """H13: 整数值通过验证（int 是合法 number）"""
        data = make_valid_connector_data()
        data["local_position"] = [1, 2, 3]
        data["local_rotation_deg"] = [0, 90, 0]
        data["confidence"] = 1
        validate_connector_data(data)  # 不抛异常即通过

    def test_h14_float_zero_confidence_accepted(self):
        """H14: confidence=0.0 通过验证（minimum:0 允许 0）"""
        data = make_valid_connector_data()
        data["confidence"] = 0.0
        validate_connector_data(data)


class TestExternalJSONErrorHandling(unittest.TestCase):
    """
    Task 2 — 外部 JSON 错误处理加固。
    """

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="connector_ext_harden_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

        self.manifest = make_test_manifest()
        self.asset_id = self.manifest["asset_id"]
        self.repo.crud.create(self.manifest)

        self.conn_repo = ConnectorRepository(self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _write_ext_json(self, data, filename="test.connectors.json"):
        """写入外部 JSON 文件并返回路径"""
        path = os.path.join(self.tmpdir, filename)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def test_h15_non_object_connector_element_rejected(self):
        """H15: connectors 数组中非对象元素被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": ["not_an_object"],
        }
        path = self._write_ext_json(ext_data)
        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(path)
        self.assertIn("must be object", str(ctx.exception))

    def test_h16_non_object_connector_null_rejected(self):
        """H16: connectors 数组中 null 元素被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [None],
        }
        path = self._write_ext_json(ext_data)
        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(path)
        self.assertIn("must be object", str(ctx.exception))

    def test_h17_non_object_connector_number_rejected(self):
        """H17: connectors 数组中数字元素被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [42],
        }
        path = self._write_ext_json(ext_data)
        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(path)
        self.assertIn("must be object", str(ctx.exception))

    def test_h18_unknown_top_level_field_rejected(self):
        """H18: 外部 JSON 中未知顶层字段被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [],
            "unknown_field": "bad",
        }
        path = self._write_ext_json(ext_data)
        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(path)
        self.assertIn("Unknown top-level fields", str(ctx.exception))
        self.assertIn("unknown_field", str(ctx.exception))

    def test_h19_empty_asset_id_rejected(self):
        """H19: 外部 JSON 中空 asset_id 被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": "",
            "connectors": [],
        }
        path = self._write_ext_json(ext_data)
        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(path)
        self.assertIn("asset_id", str(ctx.exception))

    def test_h20_non_string_asset_id_rejected(self):
        """H20: 外部 JSON 中非字符串 asset_id 被拒绝"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": 12345,
            "connectors": [],
        }
        path = self._write_ext_json(ext_data)
        with self.assertRaises(ConnectorValidationError) as ctx:
            self.conn_repo.load_external_json(path)
        self.assertIn("asset_id", str(ctx.exception))

    def test_h21_valid_external_json_still_works(self):
        """H21: 有效外部 JSON 仍然正常加载"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [make_valid_connector_data("left_edge")],
        }
        path = self._write_ext_json(ext_data)
        result = self.conn_repo.load_external_json(path)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["connector_id"], "left_edge")


class TestManifestValidationHardening(unittest.TestCase):
    """
    Task 3 — Manifest 验证加固：validate_manifest_record 中 Connector 验证差距修复。
    """

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="connector_manifest_harden_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_h22_manifest_connector_additional_properties_rejected(self):
        """H22: Manifest 中 connector 有未知字段被 validate_manifest_record 拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "c1",
                "type": "wall_edge",
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                "confidence": 0.5,
                "review_status": "unreviewed",
                "unknown_field": "bad",
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("unknown", str(ctx.exception).lower())

    def test_h23_manifest_connector_profile_type_rejected(self):
        """H23: Manifest 中 connector profile.type 被 validate_manifest_record 拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "c1",
                "type": "wall_edge",
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                "confidence": 0.5,
                "review_status": "unreviewed",
                "profile": {"width_m": 1.0, "type": "rectangular"},
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("profile", str(ctx.exception).lower())

    def test_h24_manifest_connector_boolean_confidence_rejected(self):
        """H24: Manifest 中 connector confidence 为布尔值被拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "c1",
                "type": "wall_edge",
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                "confidence": True,
                "review_status": "unreviewed",
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("confidence", str(ctx.exception).lower())

    def test_h25_manifest_connector_nan_position_rejected(self):
        """H25: Manifest 中 connector local_position 含 NaN 被拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "c1",
                "type": "wall_edge",
                "local_position": [float("nan"), 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                "confidence": 0.5,
                "review_status": "unreviewed",
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("finite", str(ctx.exception).lower())

    def test_h26_manifest_connector_notes_too_long_rejected(self):
        """H26: Manifest 中 connector notes 超过 1000 字符被拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "c1",
                "type": "wall_edge",
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                "confidence": 0.5,
                "review_status": "unreviewed",
                "notes": "x" * 1001,
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("notes", str(ctx.exception).lower())

    def test_h27_manifest_connector_duplicate_tags_rejected(self):
        """H27: Manifest 中 connector compatibility_tags 有重复被拒绝"""
        manifest = make_test_manifest()
        manifest["connectors"] = [
            {
                "connector_id": "c1",
                "type": "wall_edge",
                "local_position": [0, 0, 0],
                "local_rotation_deg": [0, 0, 0],
                "provenance": "manual",
                "confidence": 0.5,
                "review_status": "unreviewed",
                "compatibility_tags": ["wall", "wall"],
            }
        ]
        with self.assertRaises(Exception) as ctx:
            validate_manifest_record(manifest)
        self.assertIn("unique", str(ctx.exception).lower())

    def test_h28_manifest_valid_connectors_still_pass(self):
        """H28: Manifest 中有效 connectors 仍然通过 validate_manifest_record"""
        manifest = make_test_manifest()
        manifest["connectors"] = [make_valid_connector_data("left_edge")]
        result = validate_manifest_record(manifest)
        self.assertTrue(result)


class TestExistingFunctionalityRegression(unittest.TestCase):
    """
    验证加固后现有功能仍然正常工作。
    """

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="connector_regression_harden_")
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)

        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

        self.manifest = make_test_manifest()
        self.asset_id = self.manifest["asset_id"]
        self.repo.crud.create(self.manifest)

        self.conn_repo = ConnectorRepository(self.repo)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_h29_valid_crud_still_works(self):
        """H29: 有效 Connector CRUD 全流程仍然正常"""
        # Create
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        # Read
        result = self.conn_repo.get_connector(self.asset_id, "left_edge")
        self.assertIsNotNone(result)
        self.assertEqual(result["connector_id"], "left_edge")

        # Update
        updated = self.conn_repo.update_connector(
            self.asset_id, "left_edge",
            {"confidence": 0.9, "review_status": "approved"},
        )
        self.assertEqual(updated["confidence"], 0.9)

        # Delete
        deleted = self.conn_repo.delete_connector(self.asset_id, "left_edge")
        self.assertTrue(deleted)

        # Verify deleted
        self.assertIsNone(
            self.conn_repo.get_connector(self.asset_id, "left_edge")
        )

    def test_h30_manifest_persistence_and_reload(self):
        """H30: Manifest 持久化和重载仍然正常"""
        conn_data = make_valid_connector_data("left_edge")
        self.conn_repo.add_connector(self.asset_id, conn_data)

        # 创建新 ManifestRepository 实例（模拟重启）
        new_repo = ManifestRepository(self.manifest_dir, self.db_path)
        new_conn_repo = ConnectorRepository(new_repo)

        connectors = new_conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 1)
        self.assertEqual(connectors[0]["connector_id"], "left_edge")
        validate_connector_data(connectors[0])  # 不抛异常即通过

    def test_h31_external_json_import_still_works(self):
        """H31: 外部 JSON 导入仍然正常"""
        ext_data = {
            "schema_version": "1.0",
            "asset_id": self.asset_id,
            "connectors": [make_valid_connector_data("left_edge")],
        }
        ext_path = os.path.join(self.tmpdir, "wall.connectors.json")
        with open(ext_path, "w", encoding="utf-8") as f:
            json.dump(ext_data, f)

        imported = self.conn_repo.import_external_json(ext_path)
        self.assertEqual(len(imported), 1)

        connectors = self.conn_repo.get_connectors(self.asset_id)
        self.assertEqual(len(connectors), 1)


if __name__ == "__main__":
    unittest.main()
