"""
测试 P1.6 Asset Manifest - Manifest 生成和验证
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from manifest_writer import (
    ManifestError, compute_sha256, create_manifest_record,
    generate_asset_id, load_manifest, save_manifest,
    validate_manifest_record
)


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestManifestWriter(unittest.TestCase):

    def test_compute_sha256(self):
        """测试 SHA-256 计算"""
        sha = compute_sha256(TEST_CUBE)
        self.assertEqual(len(sha), 64)
        # SHA-256 应该是十六进制
        import re
        self.assertTrue(re.match(r"^[a-fA-F0-9]{64}$", sha))

    def test_compute_sha256_deterministic(self):
        """测试 SHA-256 计算是确定性的"""
        sha1 = compute_sha256(TEST_CUBE)
        sha2 = compute_sha256(TEST_CUBE)
        self.assertEqual(sha1, sha2)

    def test_generate_asset_id(self):
        """测试 asset_id 生成"""
        asset_id = generate_asset_id("lib1", "path/to/model.glb",
                                      "abcdef0123456789" * 4)
        self.assertTrue(asset_id.startswith("asset_"))
        # 应该符合 schema pattern
        import re
        self.assertTrue(re.match(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$", asset_id))

    def test_generate_asset_id_stable(self):
        """测试 asset_id 生成是稳定的"""
        sha = "abcdef0123456789" * 4
        id1 = generate_asset_id("lib1", "path/to/model.glb", sha)
        id2 = generate_asset_id("lib1", "path/to/model.glb", sha)
        self.assertEqual(id1, id2)

    def test_create_manifest_record(self):
        """测试创建 manifest 记录"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "coordinate_frame": {
                "up_axis": "+Z",
                "forward_axis": "-Y",
                "unit": "meter",
                "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0],
                "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1],
                "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1,
            "node_count": 4,
            "nodes": [],
            "materials": [],
            "warnings": []
        }
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256=sha,
            file_size_bytes=1024,
            analysis_result=analysis
        )
        self.assertEqual(record["schema_version"], "2.0")
        self.assertIn("asset_id", record)
        self.assertIn("source", record)
        self.assertIn("analysis", record)
        self.assertIn("classification", record)
        self.assertIn("review", record)
        self.assertIn("annotations", record)

        # v2 classification 默认值应使用 Taxonomy v1.0 合法值
        cls = record["classification"]
        self.assertEqual(cls["category"], "other")
        self.assertEqual(cls["subcategory"], "unknown")
        self.assertEqual(cls["role"], "none")
        self.assertEqual(cls["facade_orientation"], "unknown")
        self.assertEqual(cls["provenance"], "unknown")
        self.assertTrue(cls["needs_review"])
        self.assertIn("tags", cls)
        self.assertIn("evidence", cls)
        self.assertIn("classifier_name", cls)
        self.assertIn("classifier_version", cls)
        self.assertIn("matched_rules", cls)
        self.assertIn("conflicts", cls)

    def test_annotations_separate_from_analysis(self):
        """测试人工标注与提取数据分开"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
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
        # annotations 应该是空字典（与提取数据分开）
        self.assertEqual(record["annotations"], {})
        # analysis 中不应包含 annotations
        self.assertNotIn("annotations", record["analysis"])

    def test_validate_manifest_record(self):
        """测试 manifest 记录验证"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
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
        self.assertTrue(validate_manifest_record(record))

    def test_save_and_load_manifest(self):
        """测试保存和加载 manifest"""
        sha = compute_sha256(TEST_CUBE)
        analysis = {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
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
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            save_manifest(record, tmp_path)
            loaded = load_manifest(tmp_path)
            self.assertEqual(loaded["asset_id"], record["asset_id"])
            self.assertEqual(loaded["source"]["sha256"], record["source"]["sha256"])
        finally:
            os.unlink(tmp_path)


class TestThumbnailPathFormat(unittest.TestCase):
    """Task 8: Manifest 完整性验证 — D8: thumbnail 路径格式"""

    def _make_analysis(self):
        return {
            "status": "succeeded",
            "analyzer_version": "1.0.0",
            "coordinate_frame": {
                "up_axis": "+Y", "forward_axis": "-Z",
                "unit": "meter", "bounds_reference": "asset_local"
            },
            "source_root_transform": {
                "position": [0, 0, 0], "rotation_deg": [0, 0, 0],
                "scale": [1, 1, 1]
            },
            "bounds": {
                "min": [-1, -1, -1], "max": [1, 1, 1],
                "dimensions": [2, 2, 2]
            },
            "mesh_count": 1, "node_count": 4,
            "nodes": [], "materials": [], "warnings": []
        }

    def _make_thumbnail_result(self, abs_path):
        return {
            "rendered": True,
            "thumbnails": {"perspective": abs_path},
            "camera_profile": "four_view_ortho"
        }

    def test_thumbnail_path_res_format_with_project_dir(self):
        """D8: 提供 project_dir 时，缩略图路径应为 res:// 格式"""
        project_dir = r"D:\godotLearn\AI3DEnvironmentBuilder"
        abs_thumb_path = os.path.join(
            project_dir, "data", "thumbnails", "test_front.png"
        )
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256="a" * 64,
            file_size_bytes=1024,
            analysis_result=self._make_analysis(),
            thumbnail_result=self._make_thumbnail_result(abs_thumb_path),
            project_dir=project_dir
        )
        thumb_path = record["analysis"]["thumbnail"]["project_relative_path"]
        self.assertTrue(thumb_path.startswith("res://"),
                        "Thumbnail path should start with res://, got: " + thumb_path)

    def test_thumbnail_path_not_absolute_with_project_dir(self):
        """D8: 提供 project_dir 时，缩略图路径不应是绝对路径"""
        project_dir = r"D:\godotLearn\AI3DEnvironmentBuilder"
        abs_thumb_path = os.path.join(
            project_dir, "data", "thumbnails", "test_front.png"
        )
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256="a" * 64,
            file_size_bytes=1024,
            analysis_result=self._make_analysis(),
            thumbnail_result=self._make_thumbnail_result(abs_thumb_path),
            project_dir=project_dir
        )
        thumb_path = record["analysis"]["thumbnail"]["project_relative_path"]
        self.assertFalse(os.path.isabs(thumb_path),
                         "Thumbnail path should not be absolute, got: " + thumb_path)

    def test_thumbnail_path_uses_forward_slashes(self):
        """D8: res:// 路径应使用正斜杠（Godot 格式）"""
        project_dir = r"D:\godotLearn\AI3DEnvironmentBuilder"
        abs_thumb_path = os.path.join(
            project_dir, "data", "thumbnails", "test_front.png"
        )
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256="a" * 64,
            file_size_bytes=1024,
            analysis_result=self._make_analysis(),
            thumbnail_result=self._make_thumbnail_result(abs_thumb_path),
            project_dir=project_dir
        )
        thumb_path = record["analysis"]["thumbnail"]["project_relative_path"]
        self.assertNotIn("\\", thumb_path,
                         "Thumbnail path should use forward slashes, got: " + thumb_path)

    def test_thumbnail_path_without_project_dir(self):
        """D8: 不提供 project_dir 时，缩略图路径保持原样"""
        abs_thumb_path = r"D:\some\path\thumbnail.png"
        record = create_manifest_record(
            library_id="fixtures",
            relative_path="test_cube.glb",
            extension=".glb",
            sha256="a" * 64,
            file_size_bytes=1024,
            analysis_result=self._make_analysis(),
            thumbnail_result=self._make_thumbnail_result(abs_thumb_path)
        )
        thumb_path = record["analysis"]["thumbnail"]["project_relative_path"]
        # 没有 project_dir 时，路径保持原样
        self.assertEqual(thumb_path, abs_thumb_path)


if __name__ == "__main__":
    unittest.main()
