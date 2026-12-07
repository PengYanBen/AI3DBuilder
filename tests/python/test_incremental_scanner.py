"""
测试 P1.7 Incremental Scanner - SHA-256 增量扫描
"""

import os
import sys
import tempfile
import unittest
from typing import Dict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from incremental_scanner import IncrementalScanner
from manifest_writer import compute_sha256, create_manifest_record


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestIncrementalScanner(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="ai3d_incr_")
        self.scanner = IncrementalScanner(self.tmpdir)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_no_existing_manifest_needs_reanalysis(self):
        """测试无现有 manifest 时需要重新分析"""
        needs, reason = self.scanner.needs_reanalysis(
            "asset_new", "sha123", "1.0.0", "Blender 4.5.16"
        )
        self.assertTrue(needs)
        self.assertIn("No existing", reason)

    def test_same_versions_no_reanalysis(self):
        """测试版本相同时不需要重新分析"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "blender_version": "Blender 4.5.16 LTS",
            "coordinate_frame": {
                "up_axis": "+Z", "forward_axis": "-Y",
                "unit": "meter", "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1], "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1, "node_count": 4,
            "nodes": [], "materials": [], "warnings": []
        }
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256=sha,
            file_size_bytes=1024,
            analysis_result=analysis
        )
        self.scanner.save_manifest(record)

        needs, reason = self.scanner.needs_reanalysis(
            record["asset_id"], sha, "1.0.0", "Blender 4.5.16 LTS"
        )
        self.assertFalse(needs)
        self.assertIn("reusing", reason.lower())

    def test_changed_sha256_needs_reanalysis(self):
        """测试 SHA-256 变化时需要重新分析"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "blender_version": "Blender 4.5.16 LTS",
            "coordinate_frame": {
                "up_axis": "+Z", "forward_axis": "-Y",
                "unit": "meter", "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1], "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1, "node_count": 4,
            "nodes": [], "materials": [], "warnings": []
        }
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256=sha,
            file_size_bytes=1024,
            analysis_result=analysis
        )
        self.scanner.save_manifest(record)

        needs, reason = self.scanner.needs_reanalysis(
            record["asset_id"], "different_sha256_value", "1.0.0",
            "Blender 4.5.16 LTS"
        )
        self.assertTrue(needs)
        self.assertIn("SHA-256 changed", reason)

    def test_changed_analyzer_version_needs_reanalysis(self):
        """测试 Analyzer 版本变化时需要重新分析"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "blender_version": "Blender 4.5.16 LTS",
            "coordinate_frame": {
                "up_axis": "+Z", "forward_axis": "-Y",
                "unit": "meter", "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1], "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1, "node_count": 4,
            "nodes": [], "materials": [], "warnings": []
        }
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256=sha,
            file_size_bytes=1024,
            analysis_result=analysis
        )
        self.scanner.save_manifest(record)

        needs, reason = self.scanner.needs_reanalysis(
            record["asset_id"], sha, "2.0.0", "Blender 4.5.16 LTS"
        )
        self.assertTrue(needs)
        self.assertIn("Analyzer version", reason)

    def test_changed_blender_version_needs_reanalysis(self):
        """测试 Blender 版本变化时需要重新分析"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "blender_version": "Blender 4.5.16 LTS",
            "coordinate_frame": {
                "up_axis": "+Z", "forward_axis": "-Y",
                "unit": "meter", "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1], "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1, "node_count": 4,
            "nodes": [], "materials": [], "warnings": []
        }
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256=sha,
            file_size_bytes=1024,
            analysis_result=analysis
        )
        self.scanner.save_manifest(record)

        needs, reason = self.scanner.needs_reanalysis(
            record["asset_id"], sha, "1.0.0", "Blender 5.0.0 LTS"
        )
        self.assertTrue(needs)
        self.assertIn("Blender version", reason)


class TestSettingsHashDetection(unittest.TestCase):
    """D9: 测试分析设置变更检测"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="ai3d_settings_")
        self.scanner = IncrementalScanner(self.tmpdir)
        self.sha = compute_sha256(TEST_CUBE)
        self.base_analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "blender_version": "Blender 4.5.16 LTS",
            "coordinate_frame": {
                "up_axis": "+Z", "forward_axis": "-Y",
                "unit": "meter", "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1], "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1, "node_count": 4,
            "nodes": [], "materials": [], "warnings": []
        }

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _create_record_with_settings(self, settings_hash: str) -> Dict:
        """创建带有 settings_hash 的 manifest 记录"""
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256=self.sha,
            file_size_bytes=1024,
            analysis_result=self.base_analysis,
            settings_hash=settings_hash,
        )
        self.scanner.save_manifest(record)
        return record

    def test_settings_hash_change_needs_reanalysis(self):
        """D9: settings_hash 变化时需要重新分析"""
        record = self._create_record_with_settings("hash_abc123")
        needs, reason = self.scanner.needs_reanalysis(
            record["asset_id"], self.sha, "1.0.0", "Blender 4.5.16 LTS",
            "hash_xyz789"
        )
        self.assertTrue(needs)
        self.assertIn("settings changed", reason.lower())

    def test_settings_hash_same_no_reanalysis(self):
        """D9: settings_hash 相同时不需要重新分析"""
        record = self._create_record_with_settings("hash_abc123")
        needs, reason = self.scanner.needs_reanalysis(
            record["asset_id"], self.sha, "1.0.0", "Blender 4.5.16 LTS",
            "hash_abc123"
        )
        self.assertFalse(needs)
        self.assertIn("reusing", reason.lower())

    def test_settings_hash_empty_skips_check(self):
        """D9: current_settings_hash 为空时跳过检查（向后兼容）"""
        record = self._create_record_with_settings("hash_abc123")
        needs, reason = self.scanner.needs_reanalysis(
            record["asset_id"], self.sha, "1.0.0", "Blender 4.5.16 LTS",
            ""  # 空字符串，跳过检查
        )
        self.assertFalse(needs)
        self.assertIn("reusing", reason.lower())

    def test_settings_hash_stored_in_manifest(self):
        """D9: settings_hash 应存储在 manifest 的 analysis 部分"""
        record = self._create_record_with_settings("hash_abc123")
        self.assertIn("settings_hash", record["analysis"])
        self.assertEqual(record["analysis"]["settings_hash"], "hash_abc123")


class TestCleanupOrphanedManifests(unittest.TestCase):
    """D10: 测试孤立 manifest 清理"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="ai3d_cleanup_")
        self.scanner = IncrementalScanner(self.tmpdir)
        self.sha = compute_sha256(TEST_CUBE)
        self.base_analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "blender_version": "Blender 4.5.16 LTS",
            "coordinate_frame": {
                "up_axis": "+Z", "forward_axis": "-Y",
                "unit": "meter", "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1], "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1, "node_count": 4,
            "nodes": [], "materials": [], "warnings": []
        }

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _create_manifest(self, asset_id_suffix: str) -> str:
        """创建一个 manifest 文件并返回 asset_id"""
        record = create_manifest_record(
            library_id="fixtures",
            relative_path=f"test_{asset_id_suffix}.glb",
            extension=".glb",
            sha256=self.sha,
            file_size_bytes=1024,
            analysis_result=self.base_analysis,
        )
        self.scanner.save_manifest(record)
        return record["asset_id"]

    def test_cleanup_removes_orphaned_manifests(self):
        """D10: 清理源文件已删除的孤立 manifest"""
        asset_a = self._create_manifest("a")
        asset_b = self._create_manifest("b")
        asset_c = self._create_manifest("c")

        # 模拟只有 a 和 b 在当前扫描中发现，c 是孤立的
        deleted = self.scanner.cleanup_orphaned_manifests({asset_a, asset_b})

        self.assertEqual(len(deleted), 1)
        self.assertTrue(deleted[0].endswith(f"{asset_c}.json"))
        self.assertFalse(os.path.isfile(deleted[0]))

    def test_cleanup_keeps_current_manifests(self):
        """D10: 保留当前扫描中发现的 manifest"""
        asset_a = self._create_manifest("a")
        asset_b = self._create_manifest("b")

        deleted = self.scanner.cleanup_orphaned_manifests({asset_a, asset_b})

        self.assertEqual(len(deleted), 0)
        manifest_a = os.path.join(self.tmpdir, f"{asset_a}.json")
        manifest_b = os.path.join(self.tmpdir, f"{asset_b}.json")
        self.assertTrue(os.path.isfile(manifest_a))
        self.assertTrue(os.path.isfile(manifest_b))

    def test_cleanup_no_manifest_dir(self):
        """D10: manifest 目录不存在时不报错"""
        scanner = IncrementalScanner(os.path.join(self.tmpdir, "nonexistent"))
        deleted = scanner.cleanup_orphaned_manifests(set())
        self.assertEqual(deleted, [])

    def test_cleanup_returns_deleted_paths(self):
        """D10: 返回被删除的 manifest 文件路径列表"""
        asset_a = self._create_manifest("a")
        asset_b = self._create_manifest("b")

        # 只保留 a，b 是孤立的
        deleted = self.scanner.cleanup_orphaned_manifests({asset_a})

        self.assertEqual(len(deleted), 1)
        self.assertTrue(isinstance(deleted[0], str))
        self.assertTrue(deleted[0].endswith(".json"))

    def test_cleanup_clears_cache(self):
        """D10: 清理后内存缓存也应被清除"""
        asset_a = self._create_manifest("a")
        asset_b = self._create_manifest("b")

        # 确保缓存中有 b
        self.assertIsNotNone(self.scanner.load_existing_manifest(asset_b))

        self.scanner.cleanup_orphaned_manifests({asset_a})

        # b 的缓存应被清除
        self.assertIsNone(self.scanner.load_existing_manifest(asset_b))


if __name__ == "__main__":
    unittest.main()
