"""
Phase 3 Task 6 — Classification Repository Integration 测试

测试 Manifest Repository 与 v2 classification 字段的集成：
- _upsert_db_entry 写入 role/facade_orientation
- search 按 category/subcategory 过滤
- DB schema version 4 migration（role/facade_orientation 列存在）
- category='unknown' → 'other' 的 migration 4
"""

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from database import DatabaseConnection, DB_SCHEMA_VERSION, init_database
from manifest_repository import ManifestRepository
from manifest_writer import create_manifest_record, save_manifest


def make_test_record(**classification_overrides):
    """创建测试 manifest record"""
    record = create_manifest_record(
        library_id="test_lib",
        relative_path="models/test.glb",
        extension=".glb",
        sha256="a" * 64,
        file_size_bytes=1024,
        analysis_result={
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y"},
            "source_root_transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
            "bounds": {"min": [-1, -1, -1], "max": [1, 1, 1], "dimensions": [2, 2, 2]},
            "mesh_count": 1,
            "node_count": 1,
            "nodes": [],
            "materials": [],
            "warnings": [],
        },
    )
    if classification_overrides:
        record["classification"].update(classification_overrides)
    return record


class TestDBSchemaVersion(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, "test.db")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_db_schema_version_is_4(self):
        """DB_SCHEMA_VERSION 应为 4"""
        self.assertEqual(DB_SCHEMA_VERSION, 4)

    def test_init_database_creates_role_column(self):
        """init_database 后 assets 表应有 role 列"""
        init_database(self.db_path)
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            columns = [row["name"] for row in c.execute("PRAGMA table_info(assets)").fetchall()]
        self.assertIn("role", columns)

    def test_init_database_creates_facade_orientation_column(self):
        """init_database 后 assets 表应有 facade_orientation 列"""
        init_database(self.db_path)
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            columns = [row["name"] for row in c.execute("PRAGMA table_info(assets)").fetchall()]
        self.assertIn("facade_orientation", columns)

    def test_default_category_is_other(self):
        """新 DB 中 category 默认值应为 'other'"""
        init_database(self.db_path)
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            # 插入一条不指定 category 的记录（manifest_path 是 NOT NULL）
            c.execute("""
                INSERT INTO assets (asset_id, asset_key, library_id, relative_path,
                                    extension, sha256, file_size_bytes, status, scan_status,
                                    manifest_path)
                VALUES ('test', 'test_key', 'lib', 'path', '.glb', 'a', 0, 'active', 'pending',
                        '/fake/path.json')
            """)
            row = c.execute("SELECT category FROM assets WHERE asset_id = 'test'").fetchone()
        self.assertEqual(row["category"], "other")


class TestUpsertDbEntryWithV2Fields(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir)
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_role_written_to_db(self):
        """_upsert_db_entry 应将 role 写入 SQLite"""
        record = make_test_record(role="wall")
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)
        self.repo.crud._upsert_db_entry(record, manifest_path)

        results = self.repo.search.search(status="active")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["role"], "wall")

    def test_facade_orientation_written_to_db(self):
        """_upsert_db_entry 应将 facade_orientation 写入 SQLite"""
        record = make_test_record(facade_orientation="north")
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)
        self.repo.crud._upsert_db_entry(record, manifest_path)

        results = self.repo.search.search(status="active")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["facade_orientation"], "north")

    def test_default_role_is_none(self):
        """默认 role 应为 'none'"""
        record = make_test_record()
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)
        self.repo.crud._upsert_db_entry(record, manifest_path)

        results = self.repo.search.search(status="active")
        self.assertEqual(results[0]["role"], "none")

    def test_default_facade_orientation_is_unknown(self):
        """默认 facade_orientation 应为 'unknown'"""
        record = make_test_record()
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)
        self.repo.crud._upsert_db_entry(record, manifest_path)

        results = self.repo.search.search(status="active")
        self.assertEqual(results[0]["facade_orientation"], "unknown")


class TestSearchByClassification(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir)
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _add_asset(self, asset_id, category, subcategory):
        record = make_test_record(category=category, subcategory=subcategory)
        record["asset_id"] = asset_id
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        save_manifest(record, manifest_path)
        self.repo.crud._upsert_db_entry(record, manifest_path)

    def test_search_by_category(self):
        """按 category 搜索应返回正确结果"""
        self._add_asset("asset_a", "architecture", "wall")
        self._add_asset("asset_b", "prop", "furniture")
        self._add_asset("asset_c", "architecture", "door")

        results = self.repo.search.search(category="architecture")
        self.assertEqual(len(results), 2)
        categories = {r["category"] for r in results}
        self.assertEqual(categories, {"architecture"})

    def test_search_by_subcategory(self):
        """按 subcategory 搜索应返回正确结果"""
        self._add_asset("asset_a", "architecture", "wall")
        self._add_asset("asset_b", "architecture", "door")

        results = self.repo.search.search(subcategory="wall")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["subcategory"], "wall")


class TestMigration4CategoryFix(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmpdir, "test.db")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_migration_4_changes_unknown_to_other(self):
        """Migration 4 应将 category='unknown' 更新为 'other'"""
        # 先用旧 schema (version 3) 创建 DB
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            # 创建 _meta 表和旧版 assets 表
            c.execute("CREATE TABLE _meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            c.execute("INSERT INTO _meta (key, value) VALUES ('schema_version', '3')")
            c.execute("""
                CREATE TABLE assets (
                    asset_id TEXT PRIMARY KEY,
                    asset_key TEXT NOT NULL,
                    category TEXT DEFAULT 'unknown',
                    status TEXT DEFAULT 'active',
                    manifest_path TEXT NOT NULL
                )
            """)
            c.execute("INSERT INTO assets (asset_id, asset_key, category, manifest_path) VALUES ('old', 'key', 'unknown', '/fake.json')")

        # 运行 migration（会升级到 version 4）
        from database import DatabaseMigration
        migration = DatabaseMigration(self.db_path)
        migration.migrate()

        # 验证 category 已从 'unknown' 更新为 'other'
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            row = c.execute("SELECT category FROM assets WHERE asset_id = 'old'").fetchone()
        self.assertEqual(row["category"], "other")


if __name__ == "__main__":
    unittest.main()
