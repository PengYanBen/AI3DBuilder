"""
Phase 2A — Manifest Repository 单元测试

测试覆盖：
- 数据库初始化和迁移
- AssetRepository CRUD
- ManifestSync 同步
- AssetSearch 搜索
- AnnotationStore 标注
- ScanStatusTracker 扫描状态
- AssetVersionManager 版本管理
- ManifestRepository 统一入口
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))

from database import (
    DatabaseConnection, DatabaseMigration, generate_asset_key,
    init_database, DB_SCHEMA_VERSION
)
from manifest_writer import (
    compute_sha256, create_manifest_record, generate_asset_id,
    save_manifest, load_manifest
)
from manifest_repository import (
    AssetRepository, ManifestSync, AssetSearch, AnnotationStore,
    ScanStatusTracker, AssetVersionManager, ManifestRepository
)


def make_test_manifest(library_id="test_lib", relative_path="models/cube.glb",
                       sha256="a" * 64, file_size=1024):
    """创建测试用 manifest 记录"""
    analysis_result = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {
            "up_axis": "+Z",
            "forward_axis": "-Y",
            "unit": "meter",
            "bounds_reference": "asset_local"
        },
        "source_root_transform": {
            "position": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0]
        },
        "bounds": {
            "min": [-1.0, -1.0, -1.0],
            "max": [1.0, 1.0, 1.0],
            "dimensions": [2.0, 2.0, 2.0]
        },
        "mesh_count": 1,
        "node_count": 2,
        "collision_node_count": 0,
        "nodes": [
            {"name": "Cube", "vertex_count": 24, "face_count": 12}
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


class TestDatabaseInit(unittest.TestCase):
    """测试数据库初始化和迁移"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, "test.db")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_init_creates_all_tables(self):
        """初始化后应创建所有 4 张表 + _meta 表"""
        version = init_database(self.db_path)
        self.assertEqual(version, DB_SCHEMA_VERSION)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in cursor.fetchall()}
        conn.close()

        self.assertIn("assets", tables)
        self.assertIn("asset_versions", tables)
        self.assertIn("annotations", tables)
        self.assertIn("scan_history", tables)
        self.assertIn("_meta", tables)

    def test_migration_idempotent(self):
        """多次运行迁移应无副作用"""
        init_database(self.db_path)
        version2 = init_database(self.db_path)
        self.assertEqual(version2, DB_SCHEMA_VERSION)

    def test_get_version(self):
        """get_version 应返回当前 schema 版本"""
        init_database(self.db_path)
        migration = DatabaseMigration(self.db_path)
        self.assertEqual(migration.get_version(), DB_SCHEMA_VERSION)

    def test_get_version_before_init(self):
        """未初始化时 get_version 应返回 0"""
        migration = DatabaseMigration(self.db_path)
        self.assertEqual(migration.get_version(), 0)

    def test_wal_journal_mode(self):
        """连接应使用 WAL 模式"""
        init_database(self.db_path)
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")

    def test_foreign_keys_enabled(self):
        """连接应启用外键约束"""
        init_database(self.db_path)
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        self.assertEqual(fk, 1)


class TestAssetKey(unittest.TestCase):
    """测试 asset_key 生成"""

    def test_asset_key_stable_for_same_path(self):
        """同一路径的 asset_key 应保持不变"""
        key1 = generate_asset_key("lib1", "models/cube.glb")
        key2 = generate_asset_key("lib1", "models/cube.glb")
        self.assertEqual(key1, key2)

    def test_asset_key_differs_for_different_path(self):
        """不同路径的 asset_key 应不同"""
        key1 = generate_asset_key("lib1", "models/cube.glb")
        key2 = generate_asset_key("lib1", "models/sphere.glb")
        self.assertNotEqual(key1, key2)

    def test_asset_key_differs_for_different_library(self):
        """不同库的 asset_key 应不同"""
        key1 = generate_asset_key("lib1", "models/cube.glb")
        key2 = generate_asset_key("lib2", "models/cube.glb")
        self.assertNotEqual(key1, key2)

    def test_asset_key_format(self):
        """asset_key 应以 key_ 前缀开头"""
        key = generate_asset_key("lib1", "models/cube.glb")
        self.assertTrue(key.startswith("key_"))

    def test_asset_key_vs_asset_id(self):
        """asset_key 和 asset_id 应不同（asset_id 包含 sha256）"""
        sha256 = "a" * 64
        key = generate_asset_key("lib1", "models/cube.glb")
        asset_id = generate_asset_id("lib1", "models/cube.glb", sha256)
        self.assertNotEqual(key, asset_id)

    def test_asset_key_stable_across_content_change(self):
        """同一路径不同内容（sha256）的 asset_key 应相同"""
        key1 = generate_asset_key("lib1", "models/cube.glb")
        key2 = generate_asset_key("lib1", "models/cube.glb")
        # asset_key 不依赖 sha256，所以内容变化时 asset_key 不变
        self.assertEqual(key1, key2)


class TestAssetRepository(unittest.TestCase):
    """测试 AssetRepository CRUD"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        init_database(self.db_path)
        self.repo = AssetRepository(self.manifest_dir, self.db_path)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_create_and_read(self):
        """创建 manifest + DB 条目，然后读取"""
        record = make_test_manifest()
        asset_id = self.repo.create(record)

        self.assertEqual(asset_id, record["asset_id"])

        # manifest JSON 文件应存在
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        self.assertTrue(os.path.isfile(manifest_path))

        # 读取应返回相同记录
        read_record = self.repo.read(asset_id)
        self.assertIsNotNone(read_record)
        self.assertEqual(read_record["asset_id"], asset_id)

    def test_read_nonexistent(self):
        """读取不存在的 asset_id 应返回 None"""
        result = self.repo.read("nonexistent_id")
        self.assertIsNone(result)

    def test_update_syncs_db(self):
        """更新 manifest JSON 后，DB 索引应同步更新"""
        record = make_test_manifest()
        asset_id = self.repo.create(record)

        # 更新分类
        updated = self.repo.update(asset_id, {
            "classification": {
                "category": "prop",
                "subcategory": "furniture",
                "confidence": 0.9,
                "provenance": "human",
                "needs_review": False
            }
        })

        self.assertIsNotNone(updated)
        self.assertEqual(updated["classification"]["category"], "prop")

        # DB 中应反映更新
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT category, subcategory FROM assets WHERE asset_id = ?",
                (asset_id,)
            ).fetchone()

        self.assertEqual(row["category"], "prop")
        self.assertEqual(row["subcategory"], "furniture")

    def test_soft_delete(self):
        """软删除应标记 status=deleted，保留 manifest JSON"""
        record = make_test_manifest()
        asset_id = self.repo.create(record)

        result = self.repo.delete(asset_id, hard_delete=False)
        self.assertTrue(result)

        # manifest JSON 应仍存在
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        self.assertTrue(os.path.isfile(manifest_path))

        # DB 中 status 应为 deleted
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT status FROM assets WHERE asset_id = ?", (asset_id,)
            ).fetchone()

        self.assertEqual(row["status"], "deleted")

    def test_hard_delete(self):
        """硬删除应移除 manifest JSON 和 DB 条目"""
        record = make_test_manifest()
        asset_id = self.repo.create(record)

        result = self.repo.delete(asset_id, hard_delete=True)
        self.assertTrue(result)

        # manifest JSON 应不存在
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        self.assertFalse(os.path.isfile(manifest_path))

        # DB 中应无此条目
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT COUNT(*) as c FROM assets WHERE asset_id = ?", (asset_id,)
            ).fetchone()

        self.assertEqual(row["c"], 0)

    def test_db_entry_has_correct_geometry_summary(self):
        """DB 条目应正确提取几何摘要"""
        record = make_test_manifest()
        asset_id = self.repo.create(record)

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT mesh_count, node_count, vertex_count, face_count, "
                "dimensions_x, dimensions_y, dimensions_z "
                "FROM assets WHERE asset_id = ?", (asset_id,)
            ).fetchone()

        self.assertEqual(row["mesh_count"], 1)
        self.assertEqual(row["node_count"], 2)
        self.assertEqual(row["vertex_count"], 24)
        self.assertEqual(row["face_count"], 12)
        self.assertAlmostEqual(row["dimensions_x"], 2.0)
        self.assertAlmostEqual(row["dimensions_y"], 2.0)
        self.assertAlmostEqual(row["dimensions_z"], 2.0)

    def test_db_entry_has_asset_key(self):
        """DB 条目应包含 asset_key"""
        record = make_test_manifest()
        asset_id = self.repo.create(record)

        expected_key = generate_asset_key("test_lib", "models/cube.glb")

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT asset_key FROM assets WHERE asset_id = ?", (asset_id,)
            ).fetchone()

        self.assertEqual(row["asset_key"], expected_key)


class TestManifestSync(unittest.TestCase):
    """测试 ManifestSync 同步"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        init_database(self.db_path)
        self.sync = ManifestSync(self.manifest_dir, self.db_path)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_sync_manifest_to_db(self):
        """同步单个 manifest 到 DB"""
        record = make_test_manifest()
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)

        result = self.sync.sync_manifest_to_db(manifest_path)
        self.assertEqual(result, record["asset_id"])

        # DB 中应有此条目
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT asset_id FROM assets WHERE asset_id = ?",
                (record["asset_id"],)
            ).fetchone()

        self.assertIsNotNone(row)

    def test_sync_all_manifests(self):
        """同步所有 manifest 到 DB"""
        # 创建 3 个 manifest
        for i in range(3):
            record = make_test_manifest(
                relative_path=f"models/item_{i}.glb",
                sha256=chr(ord('a') + i) * 64
            )
            manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
            save_manifest(record, manifest_path)

        result = self.sync.sync_all_manifests()
        self.assertEqual(result["synced"], 3)
        self.assertEqual(result["failed"], 0)

    def test_detect_missing_manifests(self):
        """检测 DB 条目中 manifest JSON 已不存在的"""
        record = make_test_manifest()
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)
        self.sync.sync_manifest_to_db(manifest_path)

        # 删除 manifest 文件
        os.remove(manifest_path)

        missing = self.sync.detect_missing_manifests()
        self.assertIn(record["asset_id"], missing)

    def test_mark_deleted_in_db(self):
        """将丢失 manifest 的 DB 条目标记为 deleted"""
        record = make_test_manifest()
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)
        self.sync.sync_manifest_to_db(manifest_path)

        count = self.sync.mark_deleted_in_db([record["asset_id"]])
        self.assertEqual(count, 1)

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT status FROM assets WHERE asset_id = ?",
                (record["asset_id"],)
            ).fetchone()

        self.assertEqual(row["status"], "deleted")


class TestAssetSearch(unittest.TestCase):
    """测试 AssetSearch 搜索 API"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        init_database(self.db_path)
        self.repo = AssetRepository(self.manifest_dir, self.db_path)
        self.search = AssetSearch(self.db_path)

        # 创建多个测试资产
        self._populate_test_data()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _populate_test_data(self):
        """填充测试数据"""
        # 资产 1: prop/furniture
        r1 = make_test_manifest(relative_path="models/chair.glb", sha256="a" * 64)
        r1["classification"]["category"] = "prop"
        r1["classification"]["subcategory"] = "furniture"
        r1["classification"]["needs_review"] = False
        self.repo.create(r1)
        self.asset_id_1 = r1["asset_id"]

        # 资产 2: prop/weapon
        r2 = make_test_manifest(relative_path="models/sword.glb", sha256="b" * 64)
        r2["classification"]["category"] = "prop"
        r2["classification"]["subcategory"] = "weapon"
        self.repo.create(r2)
        self.asset_id_2 = r2["asset_id"]

        # 资产 3: environment/building
        r3 = make_test_manifest(relative_path="models/house.glb", sha256="c" * 64)
        r3["classification"]["category"] = "environment"
        r3["classification"]["subcategory"] = "building"
        self.repo.create(r3)
        self.asset_id_3 = r3["asset_id"]

    def test_search_by_category(self):
        """按 category 搜索"""
        results = self.search.search(category="prop")
        self.assertEqual(len(results), 2)

    def test_search_by_subcategory(self):
        """按 subcategory 搜索"""
        results = self.search.search(subcategory="furniture")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], self.asset_id_1)

    def test_search_by_extension(self):
        """按 extension 搜索"""
        results = self.search.search(extension=".glb")
        self.assertEqual(len(results), 3)

    def test_search_by_status(self):
        """按 status 搜索"""
        results = self.search.search(status="active")
        self.assertEqual(len(results), 3)

    def test_search_by_needs_review(self):
        """按 needs_review 搜索"""
        results = self.search.search(needs_review=0)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], self.asset_id_1)

    def test_search_multiple_filters(self):
        """多条件组合搜索"""
        results = self.search.search(category="prop", subcategory="weapon")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], self.asset_id_2)

    def test_search_no_results(self):
        """搜索无结果"""
        results = self.search.search(category="nonexistent")
        self.assertEqual(len(results), 0)

    def test_find_similar_dimensions(self):
        """查找尺寸相似的资产"""
        # 测试数据中所有资产尺寸都是 2x2x2
        results = self.search.find_similar_dimensions((2.0, 2.0, 2.0), tolerance=0.1)
        self.assertEqual(len(results), 3)

        # 不匹配的尺寸
        results = self.search.find_similar_dimensions((10.0, 10.0, 10.0), tolerance=0.1)
        self.assertEqual(len(results), 0)

    def test_find_by_path(self):
        """通过精确路径查找"""
        result = self.search.find_by_path("test_lib", "models/chair.glb")
        self.assertIsNotNone(result)
        self.assertEqual(result["asset_id"], self.asset_id_1)

    def test_find_by_path_nonexistent(self):
        """路径不存在时返回 None"""
        result = self.search.find_by_path("test_lib", "nonexistent.glb")
        self.assertIsNone(result)

    def test_find_by_asset_key(self):
        """通过 asset_key 查找所有版本"""
        key = generate_asset_key("test_lib", "models/chair.glb")
        results = self.search.find_by_asset_key(key)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], self.asset_id_1)


class TestAnnotationStore(unittest.TestCase):
    """测试 AnnotationStore 标注存储"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        init_database(self.db_path)
        self.repo = AssetRepository(self.manifest_dir, self.db_path)
        self.annotations = AnnotationStore(self.db_path, self.manifest_dir)

        # 创建一个测试资产
        record = make_test_manifest()
        self.asset_id = self.repo.create(record)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_set_and_get_annotation(self):
        """设置和获取标注"""
        self.annotations.set_annotation(self.asset_id, "purpose", "decoration", "user1")

        value = self.annotations.get_annotation(self.asset_id, "purpose")
        self.assertEqual(value, "decoration")

    def test_get_all_annotations(self):
        """获取所有标注"""
        self.annotations.set_annotation(self.asset_id, "purpose", "decoration", "user1")
        self.annotations.set_annotation(self.asset_id, "tags", "wooden,chair", "user2")

        annotations = self.annotations.get_annotations(self.asset_id)
        self.assertIn("purpose", annotations)
        self.assertIn("tags", annotations)

    def test_update_annotation(self):
        """更新标注值"""
        self.annotations.set_annotation(self.asset_id, "purpose", "decoration", "user1")
        self.annotations.set_annotation(self.asset_id, "purpose", "gameplay", "user2")

        value = self.annotations.get_annotation(self.asset_id, "purpose")
        self.assertEqual(value, "gameplay")

    def test_delete_annotation(self):
        """删除标注"""
        self.annotations.set_annotation(self.asset_id, "purpose", "decoration", "user1")
        result = self.annotations.delete_annotation(self.asset_id, "purpose")
        self.assertTrue(result)

        # 标注应已删除
        value = self.annotations.get_annotation(self.asset_id, "purpose")
        self.assertIsNone(value)

    def test_annotation_persisted_in_manifest_json(self):
        """标注应同时写入 Manifest JSON（权威源）"""
        self.annotations.set_annotation(self.asset_id, "purpose", "decoration", "user1")

        manifest_path = os.path.join(self.manifest_dir, f"{self.asset_id}.json")
        record = load_manifest(manifest_path)
        self.assertIn("annotations", record)
        self.assertIn("purpose", record["annotations"])

    def test_annotation_in_sqlite(self):
        """标注应同时写入 SQLite（搜索用）"""
        self.annotations.set_annotation(self.asset_id, "purpose", "decoration", "user1")

        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT value FROM annotations WHERE asset_id = ? AND key = ?",
                (self.asset_id, "purpose")
            ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row["value"], "decoration")


class TestScanStatusTracker(unittest.TestCase):
    """测试 ScanStatusTracker 扫描状态跟踪"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, "test.db")
        init_database(self.db_path)
        self.tracker = ScanStatusTracker(self.db_path)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_start_and_complete_scan(self):
        """开始和完成扫描"""
        scan_id = self.tracker.start_scan()
        self.assertIsInstance(scan_id, int)
        self.assertGreater(scan_id, 0)

        self.tracker.complete_scan(scan_id, {
            "total_files": 10,
            "succeeded": 8,
            "failed": 1,
            "reused": 5,
            "skipped": 1,
            "orphaned_cleaned": 0,
            "report_path": "/tmp/report.json"
        })

        history = self.tracker.get_scan_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["total_files"], 10)
        self.assertEqual(history[0]["succeeded"], 8)
        self.assertIsNotNone(history[0]["completed_at"])

    def test_multiple_scans(self):
        """多次扫描历史"""
        for i in range(3):
            scan_id = self.tracker.start_scan()
            self.tracker.complete_scan(scan_id, {"total_files": i + 1})

        history = self.tracker.get_scan_history()
        self.assertEqual(len(history), 3)

    def test_get_scan_history_limit(self):
        """get_scan_history 应尊重 limit 参数"""
        for i in range(5):
            scan_id = self.tracker.start_scan()
            self.tracker.complete_scan(scan_id, {"total_files": i + 1})

        history = self.tracker.get_scan_history(limit=2)
        self.assertEqual(len(history), 2)


class TestAssetVersionManager(unittest.TestCase):
    """测试 AssetVersionManager 版本管理"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        init_database(self.db_path)
        self.repo = AssetRepository(self.manifest_dir, self.db_path)
        self.versions = AssetVersionManager(self.db_path)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_record_version(self):
        """记录新版本"""
        record = make_test_manifest()
        asset_id = self.repo.create(record)
        asset_key = generate_asset_key("test_lib", "models/cube.glb")

        version_num = self.versions.record_version(
            asset_id, asset_key, "a" * 64
        )
        self.assertEqual(version_num, 1)

    def test_version_chain(self):
        """版本链：同一路径文件被替换"""
        # 版本 1
        record1 = make_test_manifest(sha256="a" * 64)
        asset_id_1 = self.repo.create(record1)
        asset_key = generate_asset_key("test_lib", "models/cube.glb")
        self.versions.record_version(asset_id_1, asset_key, "a" * 64)

        # 版本 2（同一路径，不同内容）
        record2 = make_test_manifest(sha256="b" * 64)
        asset_id_2 = self.repo.create(record2)
        self.versions.record_version(
            asset_id_2, asset_key, "b" * 64, supersedes=asset_id_1
        )

        chain = self.versions.get_version_chain(asset_key)
        self.assertEqual(len(chain), 2)
        self.assertEqual(chain[0]["version_number"], 1)
        self.assertEqual(chain[1]["version_number"], 2)
        self.assertEqual(chain[1]["supersedes"], asset_id_1)

    def test_superseded_status(self):
        """被取代的版本应标记为 superseded"""
        record1 = make_test_manifest(sha256="a" * 64)
        asset_id_1 = self.repo.create(record1)
        asset_key = generate_asset_key("test_lib", "models/cube.glb")
        self.versions.record_version(asset_id_1, asset_key, "a" * 64)

        record2 = make_test_manifest(sha256="b" * 64)
        asset_id_2 = self.repo.create(record2)
        self.versions.record_version(
            asset_id_2, asset_key, "b" * 64, supersedes=asset_id_1
        )

        # asset_id_1 应被标记为 superseded
        superseded = self.versions.get_superseded_versions(asset_key)
        self.assertEqual(len(superseded), 1)
        self.assertEqual(superseded[0]["asset_id"], asset_id_1)

    def test_current_version(self):
        """获取当前版本（status=active）"""
        record1 = make_test_manifest(sha256="a" * 64)
        asset_id_1 = self.repo.create(record1)
        asset_key = generate_asset_key("test_lib", "models/cube.glb")
        self.versions.record_version(asset_id_1, asset_key, "a" * 64)

        current = self.versions.get_current_version(asset_key)
        self.assertIsNotNone(current)
        self.assertEqual(current["asset_id"], asset_id_1)


class TestManifestRepository(unittest.TestCase):
    """测试 ManifestRepository 统一入口"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_init_creates_database(self):
        """init() 应创建数据库和 manifest 目录"""
        version = self.repo.init()
        self.assertEqual(version, DB_SCHEMA_VERSION)
        self.assertTrue(os.path.isdir(self.manifest_dir))
        self.assertTrue(os.path.isfile(self.db_path))

    def test_full_workflow(self):
        """完整工作流：init → create → search → annotate → stats"""
        self.repo.init()

        # 创建资产
        record = make_test_manifest()
        asset_id = self.repo.crud.create(record)

        # 搜索
        results = self.repo.search.search(status="active")
        self.assertEqual(len(results), 1)

        # 标注
        self.repo.annotations.set_annotation(asset_id, "purpose", "test")

        # 统计
        stats = self.repo.get_stats()
        self.assertEqual(stats["total_assets"], 1)
        self.assertEqual(stats["active"], 1)
        self.assertEqual(stats["annotations"], 1)

    def test_get_stats_empty(self):
        """空数据库的统计"""
        self.repo.init()
        stats = self.repo.get_stats()
        self.assertEqual(stats["total_assets"], 0)
        self.assertEqual(stats["active"], 0)


class TestAuditFixes(unittest.TestCase):
    """Phase 2A 审计修复验证测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir, exist_ok=True)
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _make_record(self, lib="lib1", path="models/cube.glb", sha="a" * 64):
        return make_test_manifest(
            library_id=lib, relative_path=path, sha256=sha
        )

    def test_record_version_idempotent(self):
        """同一 asset_id 多次调用 record_version 应幂等"""
        record = self._make_record()
        asset_id = self.repo.crud.create(record)
        asset_key = generate_asset_key("lib1", "models/cube.glb")

        v1 = self.repo.versions.record_version(asset_id, asset_key, "a" * 64)
        v2 = self.repo.versions.record_version(asset_id, asset_key, "a" * 64)
        self.assertEqual(v1, v2, "重复调用 record_version 应返回相同版本号")

        chain = self.repo.versions.get_version_chain(asset_key)
        self.assertEqual(len(chain), 1, "不应创建重复版本记录")

    def test_upsert_preserves_deleted_status(self):
        """_upsert_db_entry 不应覆盖已有的 deleted/superseded 状态"""
        record = self._make_record()
        asset_id = self.repo.crud.create(record)

        # 软删除
        self.repo.crud.delete(asset_id, hard_delete=False)

        # 再次 upsert（模拟重新同步）
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        loaded = load_manifest(manifest_path)
        self.repo.crud._upsert_db_entry(loaded, manifest_path)

        # status 应仍为 deleted，不应被覆盖为 active
        results = self.repo.search.search(status="deleted")
        self.assertEqual(len(results), 1, "deleted 状态应被保留")

    def test_annotation_write_order_manifest_first(self):
        """标注应先写 Manifest JSON（权威源），再写 SQLite"""
        record = self._make_record()
        asset_id = self.repo.crud.create(record)

        self.repo.annotations.set_annotation(asset_id, "purpose", "test")

        # Manifest JSON 应有标注
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        manifest_record = load_manifest(manifest_path)
        self.assertIn("purpose", manifest_record.get("annotations", {}))

        # SQLite 也应有标注
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            row = conn.execute(
                "SELECT value FROM annotations WHERE asset_id = ? AND key = ?",
                (asset_id, "purpose")
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["value"], "test")

    def test_reconcile_rebuilds_from_manifests(self):
        """reconcile() 应从 Manifest JSON 重建 SQLite 索引"""
        record = self._make_record()
        asset_id = self.repo.crud.create(record)
        self.repo.annotations.set_annotation(asset_id, "purpose", "decoration")

        # 删除 DB，模拟数据丢失
        os.remove(self.db_path)
        for ext in ["-wal", "-shm"]:
            p = self.db_path + ext
            if os.path.exists(p):
                os.remove(p)

        # 重新初始化并 reconcile
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()
        result = self.repo.reconcile()

        self.assertEqual(result["synced"], 1)
        self.assertGreaterEqual(result["annotations_restored"], 1)

        # 搜索应能找到资产
        results = self.repo.search.search(status="active")
        self.assertEqual(len(results), 1)

        # 标注应被恢复
        ann = self.repo.annotations.get_annotation(asset_id, "purpose")
        self.assertEqual(ann, "decoration")

    def test_reconcile_marks_missing_as_deleted(self):
        """reconcile() 应将 DB 中有但 manifest 不存在的条目标记为 deleted"""
        record = self._make_record()
        asset_id = self.repo.crud.create(record)

        # 删除 manifest JSON 文件
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        os.remove(manifest_path)

        # reconcile 应检测到缺失并标记为 deleted
        result = self.repo.reconcile()
        self.assertEqual(result["stale_marked"], 1)

        # DB 中应标记为 deleted
        results = self.repo.search.search(status="deleted")
        self.assertEqual(len(results), 1)

    def test_reconcile_cleans_orphan_annotations(self):
        """reconcile() 应清理指向不存在 asset_id 的 annotations"""
        record = self._make_record()
        asset_id = self.repo.crud.create(record)

        # 手动在 SQLite 中插入一个指向不存在 asset_id 的 annotation
        # 需要临时禁用外键约束来模拟数据损坏
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("""
            INSERT INTO annotations (asset_id, key, value, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ("nonexistent_id", "orphan_key", "orphan_value", "", "2024-01-01", "2024-01-01"))
        conn.commit()
        conn.close()

        result = self.repo.reconcile()
        self.assertGreaterEqual(result["orphan_annotations_cleaned"], 1)

    def test_unique_asset_key_version_number(self):
        """UNIQUE(asset_key, version_number) 约束应防止重复版本号"""
        record = self._make_record()
        asset_id = self.repo.crud.create(record)
        asset_key = generate_asset_key("lib1", "models/cube.glb")
        self.repo.versions.record_version(asset_id, asset_key, "a" * 64)

        # 尝试插入相同 asset_key + version_number 的另一条记录
        conn_manager = DatabaseConnection(self.db_path)
        with conn_manager as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO asset_versions
                        (asset_id, asset_key, sha256, version_number, first_seen)
                    VALUES (?, ?, ?, ?, ?)
                """, ("different_id", asset_key, "b" * 64, 1, "2024-01-01"))


if __name__ == "__main__":
    unittest.main()
