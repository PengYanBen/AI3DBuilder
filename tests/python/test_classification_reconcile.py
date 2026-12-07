"""
Phase 3 Task 6 — Classification Reconcile 测试

测试 ManifestRepository.reconcile() 从 Manifest JSON 重建 SQLite 索引时
classification 字段的一致性：
- reconcile 后 category/subcategory 一致
- reconcile 后 role/facade_orientation 一致
- reconcile 后 confidence/needs_review 一致
- 删除 manifest 文件后 reconcile 标记 deleted
"""

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from manifest_repository import ManifestRepository
from manifest_writer import create_manifest_record, save_manifest


def make_test_record(asset_id, **classification_overrides):
    """创建测试 manifest record"""
    record = create_manifest_record(
        library_id="test_lib",
        relative_path=f"models/{asset_id}.glb",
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
    record["asset_id"] = asset_id
    if classification_overrides:
        record["classification"].update(classification_overrides)
    return record


class TestReconcileClassificationConsistency(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir)
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _save_manifest(self, record):
        path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, path)
        return path

    def test_reconcile_preserves_category(self):
        """reconcile 后 SQLite 中 category 应与 Manifest JSON 一致"""
        record = make_test_record("asset_a", category="architecture", subcategory="wall")
        self._save_manifest(record)

        result = self.repo.reconcile()
        self.assertEqual(result["synced"], 1)

        results = self.repo.search.search(category="architecture")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["category"], "architecture")
        self.assertEqual(results[0]["subcategory"], "wall")

    def test_reconcile_preserves_role_and_facade_orientation(self):
        """reconcile 后 SQLite 中 role/facade_orientation 应与 Manifest JSON 一致"""
        record = make_test_record("asset_a", role="wall", facade_orientation="north")
        self._save_manifest(record)

        self.repo.reconcile()

        results = self.repo.search.search(status="active")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["role"], "wall")
        self.assertEqual(results[0]["facade_orientation"], "north")

    def test_reconcile_preserves_confidence_and_needs_review(self):
        """reconcile 后 SQLite 中 confidence/needs_review 应与 Manifest JSON 一致"""
        record = make_test_record("asset_a", confidence=0.85, needs_review=False)
        self._save_manifest(record)

        self.repo.reconcile()

        results = self.repo.search.search(status="active")
        self.assertEqual(len(results), 1)
        self.assertAlmostEqual(results[0]["confidence"], 0.85)
        self.assertEqual(results[0]["needs_review"], 0)  # SQLite 存储 0/1

    def test_reconcile_multiple_manifests(self):
        """reconcile 应正确同步多个 manifest"""
        for i, (cat, sub) in enumerate([
            ("architecture", "wall"),
            ("prop", "furniture"),
            ("nature", "tree"),
        ]):
            record = make_test_record(f"asset_{i}", category=cat, subcategory=sub)
            self._save_manifest(record)

        result = self.repo.reconcile()
        self.assertEqual(result["synced"], 3)

        # 验证每个 category 都能搜索到
        for cat in ["architecture", "prop", "nature"]:
            results = self.repo.search.search(category=cat)
            self.assertEqual(len(results), 1)

    def test_reconcile_marks_deleted_for_missing_manifest(self):
        """reconcile 应将 manifest 文件已丢失的 DB 条目标记为 deleted"""
        # 先创建一个 manifest 并同步到 DB
        record = make_test_record("asset_a", category="architecture", subcategory="wall")
        path = self._save_manifest(record)
        self.repo.crud._upsert_db_entry(record, path)

        # 删除 manifest 文件
        os.remove(path)

        # reconcile 应检测到丢失并标记 deleted
        result = self.repo.reconcile()
        self.assertGreater(result["stale_marked"], 0)

        # DB 中应标记为 deleted
        results = self.repo.search.search(status="deleted")
        self.assertEqual(len(results), 1)

    def test_reconcile_idempotent(self):
        """reconcile 应可重复执行，结果一致"""
        record = make_test_record("asset_a", category="prop", subcategory="furniture")
        self._save_manifest(record)

        # 第一次 reconcile
        self.repo.reconcile()
        results1 = self.repo.search.search(category="prop")
        self.assertEqual(len(results1), 1)

        # 第二次 reconcile
        self.repo.reconcile()
        results2 = self.repo.search.search(category="prop")
        self.assertEqual(len(results2), 1)
        self.assertEqual(results1[0]["category"], results2[0]["category"])
        self.assertEqual(results1[0]["subcategory"], results2[0]["subcategory"])


class TestReconcileFromScratch(unittest.TestCase):
    """从空 DB 开始 reconcile 应正确重建所有数据"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_reconcile_rebuilds_from_manifests_only(self):
        """只有 Manifest JSON 没有 DB 时，reconcile 应从 JSON 重建 SQLite"""
        # 创建 manifest 文件但不初始化 DB
        record = make_test_record("asset_a", category="architecture", subcategory="wall",
                                   role="wall", facade_orientation="north")
        save_manifest(record, os.path.join(self.manifest_dir, "asset_a.json"))

        # 初始化 DB 并 reconcile
        self.repo = ManifestRepository(self.manifest_dir, self.db_path)
        self.repo.init()
        result = self.repo.reconcile()

        self.assertEqual(result["synced"], 1)

        results = self.repo.search.search(status="active")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["category"], "architecture")
        self.assertEqual(results[0]["subcategory"], "wall")
        self.assertEqual(results[0]["role"], "wall")
        self.assertEqual(results[0]["facade_orientation"], "north")


if __name__ == "__main__":
    unittest.main()
