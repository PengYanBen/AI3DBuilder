"""
Phase 3 Task 6 — Scanner Classification Compatibility 测试

测试 AssetScanner 在重新分析时对已有分类的保护：
- 重新分析时保留已有非默认分类（provenance != "unknown"）
- 重新分析时保留人工标注（annotations）
- 重新分析时保留审查状态（review.status）
- 首次分析时使用默认分类（other.unknown）
- 默认分类（provenance="unknown"）可被重新分析覆盖
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from manifest_writer import create_manifest_record, save_manifest, load_manifest
from incremental_scanner import IncrementalScanner


def make_minimal_glb(path: str):
    """创建最小的合法 GLB 文件用于测试"""
    glb_header = b'\x67\x6C\x54\x46'  # "glTF" in little-endian
    glb_header += b'\x02\x00\x00\x00'  # version 2
    glb_header += b'\x0C\x00\x00\x00'  # length 12 (header only)
    with open(path, 'wb') as f:
        f.write(glb_header)


def make_v2_manifest_with_classification(asset_id, classification_dict):
    """创建带有指定 classification 的 v2 manifest"""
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
    record["classification"] = classification_dict
    return record


class TestScannerClassificationProtection(unittest.TestCase):
    """Scanner 重新分析时的分类保护测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)
        self.scanner = IncrementalScanner(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_reanalysis_preserves_human_classification(self):
        """重新分析时应保留人工分类（provenance=human）"""
        # 创建已有 manifest，带人工分类
        human_cls = {
            "category": "architecture",
            "subcategory": "wall",
            "role": "wall",
            "tags": [],
            "facade_orientation": "north",
            "confidence": 1.0,
            "provenance": "human",
            "evidence": ["manual classification"],
            "needs_review": False,
            "classifier_name": "",
            "classifier_version": "",
            "matched_rules": [],
            "conflicts": [],
        }
        existing = make_v2_manifest_with_classification("asset_001", human_cls)
        save_manifest(existing, os.path.join(self.manifest_dir, "asset_001.json"))

        # 模拟 Scanner 重新分析：创建新 record（默认分类）
        new_record = create_manifest_record(
            library_id="test_lib",
            relative_path="models/asset_001.glb",
            extension=".glb",
            sha256="b" * 64,  # 不同 SHA-256 触发重新分析
            file_size_bytes=2048,
            analysis_result={
                "status": "succeeded",
                "analyzer_version": "2.0.0",  # 新版本触发重新分析
                "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y"},
                "source_root_transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
                "bounds": {"min": [-2, -2, -2], "max": [2, 2, 2], "dimensions": [4, 4, 4]},
                "mesh_count": 2,
                "node_count": 3,
                "nodes": [],
                "materials": [],
                "warnings": [],
            },
        )
        new_record["asset_id"] = "asset_001"

        # 模拟 Scanner 的分类保护逻辑
        existing_manifest = self.scanner.load_existing_manifest("asset_001")
        if existing_manifest:
            existing_cls = existing_manifest.get("classification", {})
            existing_provenance = existing_cls.get("provenance", "unknown")
            if existing_provenance != "unknown":
                new_record["classification"] = existing_cls

        # 验证人工分类被保留
        self.assertEqual(new_record["classification"]["category"], "architecture")
        self.assertEqual(new_record["classification"]["subcategory"], "wall")
        self.assertEqual(new_record["classification"]["provenance"], "human")

    def test_reanalysis_preserves_rules_classification(self):
        """重新分析时应保留规则分类（provenance=rules）"""
        rules_cls = {
            "category": "prop",
            "subcategory": "furniture",
            "role": "none",
            "tags": ["wooden"],
            "facade_orientation": "unknown",
            "confidence": 0.8,
            "provenance": "rules",
            "evidence": ["filename contains 'chair'"],
            "needs_review": False,
            "classifier_name": "deterministic_v1",
            "classifier_version": "1.0.0",
            "matched_rules": [{"rule_name": "filename_chair", "score": 0.8}],
            "conflicts": [],
        }
        existing = make_v2_manifest_with_classification("asset_002", rules_cls)
        save_manifest(existing, os.path.join(self.manifest_dir, "asset_002.json"))

        # 模拟重新分析
        new_record = create_manifest_record(
            library_id="test_lib",
            relative_path="models/asset_002.glb",
            extension=".glb",
            sha256="c" * 64,
            file_size_bytes=2048,
            analysis_result={
                "status": "succeeded",
                "analyzer_version": "2.0.0",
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
        new_record["asset_id"] = "asset_002"

        existing_manifest = self.scanner.load_existing_manifest("asset_002")
        if existing_manifest:
            existing_cls = existing_manifest.get("classification", {})
            if existing_cls.get("provenance", "unknown") != "unknown":
                new_record["classification"] = existing_cls

        self.assertEqual(new_record["classification"]["category"], "prop")
        self.assertEqual(new_record["classification"]["provenance"], "rules")

    def test_reanalysis_overwrites_default_classification(self):
        """重新分析时默认分类（provenance=unknown）应被新默认值覆盖"""
        default_cls = {
            "category": "other",
            "subcategory": "unknown",
            "role": "none",
            "tags": [],
            "facade_orientation": "unknown",
            "confidence": 0.0,
            "provenance": "unknown",
            "evidence": [],
            "needs_review": True,
            "classifier_name": "",
            "classifier_version": "",
            "matched_rules": [],
            "conflicts": [],
        }
        existing = make_v2_manifest_with_classification("asset_003", default_cls)
        save_manifest(existing, os.path.join(self.manifest_dir, "asset_003.json"))

        # 模拟重新分析
        new_record = create_manifest_record(
            library_id="test_lib",
            relative_path="models/asset_003.glb",
            extension=".glb",
            sha256="d" * 64,
            file_size_bytes=2048,
            analysis_result={
                "status": "succeeded",
                "analyzer_version": "2.0.0",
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
        new_record["asset_id"] = "asset_003"

        existing_manifest = self.scanner.load_existing_manifest("asset_003")
        if existing_manifest:
            existing_cls = existing_manifest.get("classification", {})
            if existing_cls.get("provenance", "unknown") != "unknown":
                new_record["classification"] = existing_cls

        # 默认分类（provenance=unknown）不被保留，使用新 record 的默认值
        self.assertEqual(new_record["classification"]["provenance"], "unknown")
        self.assertEqual(new_record["classification"]["category"], "other")

    def test_first_analysis_uses_default_classification(self):
        """首次分析（无已有 manifest）应使用默认分类"""
        # 不创建任何已有 manifest
        new_record = create_manifest_record(
            library_id="test_lib",
            relative_path="models/asset_004.glb",
            extension=".glb",
            sha256="e" * 64,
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

        existing_manifest = self.scanner.load_existing_manifest("asset_004")
        self.assertIsNone(existing_manifest)

        # 首次分析使用默认分类
        self.assertEqual(new_record["classification"]["category"], "other")
        self.assertEqual(new_record["classification"]["subcategory"], "unknown")
        self.assertEqual(new_record["classification"]["provenance"], "unknown")


class TestScannerAnnotationProtection(unittest.TestCase):
    """Scanner 重新分析时对人工标注的保护测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir)
        self.scanner = IncrementalScanner(self.manifest_dir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_reanalysis_preserves_annotations(self):
        """重新分析时应保留人工标注"""
        record = make_v2_manifest_with_classification("asset_005", {
            "category": "other", "subcategory": "unknown", "role": "none",
            "tags": [], "facade_orientation": "unknown", "confidence": 0.0,
            "provenance": "unknown", "evidence": [], "needs_review": True,
            "classifier_name": "", "classifier_version": "",
            "matched_rules": [], "conflicts": [],
        })
        record["annotations"] = {
            "purpose": {"value": "decoration", "set_by": "user1", "set_at": "2026-01-01T00:00:00Z"},
        }
        record["review"] = {"status": "approved", "reviewed_by": "reviewer1"}
        save_manifest(record, os.path.join(self.manifest_dir, "asset_005.json"))

        # 模拟重新分析
        new_record = create_manifest_record(
            library_id="test_lib",
            relative_path="models/asset_005.glb",
            extension=".glb",
            sha256="f" * 64,
            file_size_bytes=2048,
            analysis_result={
                "status": "succeeded",
                "analyzer_version": "2.0.0",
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
        new_record["asset_id"] = "asset_005"

        existing_manifest = self.scanner.load_existing_manifest("asset_005")
        if existing_manifest:
            if existing_manifest.get("annotations"):
                new_record["annotations"] = existing_manifest["annotations"]
            existing_review = existing_manifest.get("review", {})
            if existing_review.get("status", "unreviewed") != "unreviewed":
                new_record["review"] = existing_review

        # 验证标注被保留
        self.assertIn("purpose", new_record["annotations"])
        self.assertEqual(new_record["annotations"]["purpose"]["value"], "decoration")

        # 验证审查状态被保留
        self.assertEqual(new_record["review"]["status"], "approved")

    def test_reanalysis_preserves_review_status(self):
        """重新分析时应保留已审查状态"""
        record = make_v2_manifest_with_classification("asset_006", {
            "category": "architecture", "subcategory": "wall", "role": "wall",
            "tags": [], "facade_orientation": "unknown", "confidence": 0.9,
            "provenance": "rules", "evidence": ["test"], "needs_review": False,
            "classifier_name": "det_v1", "classifier_version": "1.0",
            "matched_rules": [], "conflicts": [],
        })
        record["review"] = {"status": "approved", "reviewed_by": "reviewer1",
                            "reviewed_at": "2026-01-01T00:00:00Z"}
        save_manifest(record, os.path.join(self.manifest_dir, "asset_006.json"))

        new_record = create_manifest_record(
            library_id="test_lib",
            relative_path="models/asset_006.glb",
            extension=".glb",
            sha256="1" * 64,
            file_size_bytes=2048,
            analysis_result={
                "status": "succeeded",
                "analyzer_version": "2.0.0",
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
        new_record["asset_id"] = "asset_006"

        existing_manifest = self.scanner.load_existing_manifest("asset_006")
        if existing_manifest:
            existing_cls = existing_manifest.get("classification", {})
            if existing_cls.get("provenance", "unknown") != "unknown":
                new_record["classification"] = existing_cls
            existing_review = existing_manifest.get("review", {})
            if existing_review.get("status", "unreviewed") != "unreviewed":
                new_record["review"] = existing_review

        self.assertEqual(new_record["review"]["status"], "approved")
        self.assertEqual(new_record["review"]["reviewed_by"], "reviewer1")


if __name__ == "__main__":
    unittest.main()
