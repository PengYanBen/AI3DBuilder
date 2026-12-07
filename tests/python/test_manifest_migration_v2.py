"""
Phase 3 Task 6 — Manifest Migration V2 测试

测试 ClassificationMigrator 的 v1→v2 schema 升级功能：
- v1→v2 schema 升级（schema_version, 新字段, 废弃字段移除）
- dry_run 不修改文件
- migrate 实际迁移
- rollback 从备份恢复
- 重复执行幂等
- generate_report 生成报告
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from classification_migrator import (
    ClassificationMigrator, MIGRATION_VERSION,
    V2_NEW_FIELDS, V1_DEPRECATED_FIELDS,
)
from manifest_writer import save_manifest


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
MIGRATION_DATA_PATH = os.path.join(PROJECT_DIR, "schemas", "classification_migration_v1_data.json")


def make_v1_manifest(asset_id="asset_test001", category="unknown", subcategory="unknown"):
    """创建一个 v1 格式的 manifest record"""
    return {
        "schema_version": "1.0",
        "asset_id": asset_id,
        "source": {
            "library_id": "test_lib",
            "relative_path": "models/test.glb",
            "extension": ".glb",
            "sha256": "a" * 64,
            "file_size_bytes": 1024,
        },
        "analysis": {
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
        "classification": {
            "category": category,
            "subcategory": subcategory,
            "confidence": 0.0,
            "provenance": "unknown",
            "needs_review": True,
            "facade_forward_local": [0.0, 0.0, -1.0],
            "assembly_roles": ["wall"],
        },
        "review": {"status": "unreviewed"},
        "annotations": {},
    }


class TestV2SchemaUpgrade(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _save_v1_manifest(self, asset_id="asset_test001"):
        record = make_v1_manifest(asset_id=asset_id)
        path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        save_manifest(record, path)
        return path

    def test_schema_version_upgraded_to_2_0(self):
        """迁移后 schema_version 应从 1.0 升级到 2.0"""
        self._save_v1_manifest()
        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.migrate(backup_dir=os.path.join(self.tmpdir, "backup"))

        with open(os.path.join(self.manifest_dir, "asset_test001.json")) as f:
            record = json.load(f)
        self.assertEqual(record["schema_version"], "2.0")

    def test_v2_new_fields_added(self):
        """迁移后应添加所有 v2 新增字段"""
        self._save_v1_manifest()
        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.migrate(backup_dir=os.path.join(self.tmpdir, "backup"))

        with open(os.path.join(self.manifest_dir, "asset_test001.json")) as f:
            record = json.load(f)
        cls = record["classification"]
        for field, default_value in V2_NEW_FIELDS.items():
            self.assertIn(field, cls, f"Missing v2 field: {field}")

    def test_v1_deprecated_fields_removed(self):
        """迁移后应移除 v1 废弃字段"""
        self._save_v1_manifest()
        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.migrate(backup_dir=os.path.join(self.tmpdir, "backup"))

        with open(os.path.join(self.manifest_dir, "asset_test001.json")) as f:
            record = json.load(f)
        cls = record["classification"]
        for field in V1_DEPRECATED_FIELDS:
            self.assertNotIn(field, cls, f"Deprecated field still present: {field}")

    def test_migration_metadata_recorded(self):
        """迁移后应记录迁移元数据"""
        self._save_v1_manifest()
        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.migrate(backup_dir=os.path.join(self.tmpdir, "backup"))

        with open(os.path.join(self.manifest_dir, "asset_test001.json")) as f:
            record = json.load(f)
        cls = record["classification"]
        self.assertEqual(cls.get("migration_version"), MIGRATION_VERSION)
        self.assertIn("migration_status", cls)
        self.assertIn("migrated_at", cls)
        self.assertEqual(cls.get("original_category"), "unknown")
        self.assertEqual(cls.get("original_subcategory"), "unknown")


class TestDryRun(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_dry_run_does_not_modify_files(self):
        """dry_run 不应修改任何文件"""
        record = make_v1_manifest()
        path = os.path.join(self.manifest_dir, "asset_test001.json")
        save_manifest(record, path)
        original_content = json.dumps(record, sort_keys=True)

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.dry_run()

        with open(path) as f:
            after_content = json.dumps(json.load(f), sort_keys=True)
        self.assertEqual(original_content, after_content)

    def test_dry_run_returns_results(self):
        """dry_run 应返回迁移结果列表"""
        save_manifest(make_v1_manifest("asset_a"),
                      os.path.join(self.manifest_dir, "asset_a.json"))
        save_manifest(make_v1_manifest("asset_b"),
                      os.path.join(self.manifest_dir, "asset_b.json"))

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        results = migrator.dry_run()
        self.assertEqual(len(results), 2)


class TestMigrateAndRollback(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.backup_dir = os.path.join(self.tmpdir, "backup")
        os.makedirs(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_migrate_changes_category(self):
        """迁移应将 unknown.unknown 改为 other.unknown"""
        save_manifest(make_v1_manifest(category="unknown", subcategory="unknown"),
                      os.path.join(self.manifest_dir, "asset_test001.json"))

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        results = migrator.migrate(backup_dir=self.backup_dir)

        with open(os.path.join(self.manifest_dir, "asset_test001.json")) as f:
            record = json.load(f)
        self.assertEqual(record["classification"]["category"], "other")
        self.assertEqual(record["classification"]["subcategory"], "unknown")

    def test_migrate_creates_backup(self):
        """迁移应自动创建备份目录"""
        save_manifest(make_v1_manifest(),
                      os.path.join(self.manifest_dir, "asset_test001.json"))

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.migrate(backup_dir=self.backup_dir)

        self.assertTrue(os.path.isdir(self.backup_dir))
        self.assertTrue(os.path.isfile(os.path.join(self.backup_dir, "asset_test001.json")))

    def test_rollback_restores_original(self):
        """rollback 应从备份恢复原始文件"""
        save_manifest(make_v1_manifest(),
                      os.path.join(self.manifest_dir, "asset_test001.json"))

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.migrate(backup_dir=self.backup_dir)

        # 验证已迁移
        with open(os.path.join(self.manifest_dir, "asset_test001.json")) as f:
            record = json.load(f)
        self.assertEqual(record["schema_version"], "2.0")

        # 回滚
        results = migrator.rollback(self.backup_dir)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], "restored")

        # 验证已恢复
        with open(os.path.join(self.manifest_dir, "asset_test001.json")) as f:
            record = json.load(f)
        self.assertEqual(record["schema_version"], "1.0")
        self.assertEqual(record["classification"]["category"], "unknown")

    def test_rollback_nonexistent_backup_raises(self):
        """rollback 不存在的备份目录应报错"""
        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        with self.assertRaises(FileNotFoundError):
            migrator.rollback(os.path.join(self.tmpdir, "nonexistent"))

    def test_migrate_idempotent(self):
        """重复迁移应幂等（第二次迁移不产生变更）"""
        save_manifest(make_v1_manifest(),
                      os.path.join(self.manifest_dir, "asset_test001.json"))

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        migrator.migrate(backup_dir=self.backup_dir)

        # 第二次迁移
        results = migrator.dry_run()
        # 已迁移的 record 应被 skip
        self.assertEqual(results[0].migration_status, "skipped")


class TestGenerateReport(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_generate_report_creates_json(self):
        """generate_report 应生成 JSON 报告文件"""
        save_manifest(make_v1_manifest(),
                      os.path.join(self.manifest_dir, "asset_test001.json"))

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        results = migrator.migrate(backup_dir=os.path.join(self.tmpdir, "backup"))

        report_path = os.path.join(self.tmpdir, "report.json")
        report = migrator.generate_report(results, output_path=report_path)

        self.assertTrue(os.path.isfile(report_path))
        self.assertEqual(report["migration_version"], MIGRATION_VERSION)
        self.assertIn("summary", report)
        self.assertIn("details", report)
        self.assertEqual(report["summary"]["total"], 1)


class TestHumanOverrideProtection(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_human_override_not_overwritten(self):
        """人工分类不应被迁移覆盖"""
        record = make_v1_manifest(category="architecture", subcategory="wall")
        record["classification"]["provenance"] = "human"
        save_manifest(record, os.path.join(self.manifest_dir, "asset_test001.json"))

        migrator = ClassificationMigrator(self.manifest_dir, MIGRATION_DATA_PATH)
        results = migrator.dry_run()

        self.assertEqual(results[0].migration_status, "skipped")
        self.assertTrue(results[0].has_human_override)


if __name__ == "__main__":
    unittest.main()
