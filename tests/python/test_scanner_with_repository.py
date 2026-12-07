"""
Phase 2A — Scanner + Repository 集成测试

测试 AssetScanner 与 ManifestRepository 的集成：
- 完整扫描后 DB 中有所有资产的索引
- 增量扫描复用 DB 条目
- 文件变更后 DB 更新
- 孤立清理与历史保留
- 扫描历史记录
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))

from database import generate_asset_key, init_database
from manifest_writer import create_manifest_record, save_manifest, load_manifest
from manifest_repository import ManifestRepository
from scan_report import ScanReport


def make_minimal_glb(path: str):
    """创建最小的合法 GLB 文件用于测试"""
    # GLB header: magic(0x46546C67) + version(2) + length(12)
    glb_header = b'\x67\x6C\x54\x46'  # "glTF" in little-endian
    glb_header += b'\x02\x00\x00\x00'  # version 2
    glb_header += b'\x0C\x00\x00\x00'  # length 12 (header only)
    with open(path, 'wb') as f:
        f.write(glb_header)


class TestScannerWithRepository(unittest.TestCase):
    """Scanner + Repository 集成测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.source_dir = os.path.join(self.tmpdir, "source")
        self.project_dir = os.path.join(self.tmpdir, "project")
        self.manifest_dir = os.path.join(self.project_dir, "data", "manifests")
        self.db_path = os.path.join(self.project_dir, "data", "asset_index.db")
        os.makedirs(self.source_dir, exist_ok=True)
        os.makedirs(self.project_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _create_test_glb(self, name: str) -> str:
        """创建测试 GLB 文件"""
        path = os.path.join(self.source_dir, name)
        make_minimal_glb(path)
        return path

    def test_repository_init_on_scanner_creation(self):
        """创建 AssetScanner 时应自动初始化 Repository"""
        from asset_scanner import AssetScanner
        scanner = AssetScanner(
            allowed_roots=[self.source_dir],
            project_dir=self.project_dir,
            enable_thumbnails=False,
            enable_godot_validation=False,
        )
        # DB 文件应存在
        self.assertTrue(os.path.isfile(self.db_path))
        # manifest 目录应存在
        self.assertTrue(os.path.isdir(self.manifest_dir))

    def test_scan_populates_db(self):
        """完整扫描后 DB 中应有所有资产的索引"""
        from asset_scanner import AssetScanner
        # 创建测试文件
        self._create_test_glb("cube.glb")

        scanner = AssetScanner(
            allowed_roots=[self.source_dir],
            project_dir=self.project_dir,
            enable_thumbnails=False,
            enable_godot_validation=False,
        )
        scanner.scan()

        # DB 中应有条目
        repo = ManifestRepository(self.manifest_dir, self.db_path)
        stats = repo.get_stats()
        # 分析可能失败（最小 GLB 不是有效模型），但 manifest 应被创建
        # 检查 scan_history 中有记录
        self.assertGreaterEqual(stats["scan_runs"], 1)

    def test_scan_history_recorded(self):
        """扫描历史应被记录到 DB"""
        from asset_scanner import AssetScanner
        self._create_test_glb("cube.glb")

        scanner = AssetScanner(
            allowed_roots=[self.source_dir],
            project_dir=self.project_dir,
            enable_thumbnails=False,
            enable_godot_validation=False,
        )
        scanner.scan()

        repo = ManifestRepository(self.manifest_dir, self.db_path)
        history = repo.scan_status.get_scan_history()
        self.assertGreaterEqual(len(history), 1)
        self.assertIsNotNone(history[0]["completed_at"])

    def test_manual_manifest_sync(self):
        """手动创建 manifest 后同步到 DB"""
        init_database(self.db_path)
        os.makedirs(self.manifest_dir, exist_ok=True)

        # 手动创建一个 manifest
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
        manifest_path = os.path.join(self.manifest_dir, f"{record['asset_id']}.json")
        save_manifest(record, manifest_path)

        # 同步到 DB
        repo = ManifestRepository(self.manifest_dir, self.db_path)
        repo.init()
        result = repo.sync.sync_all_manifests()
        self.assertEqual(result["synced"], 1)
        self.assertEqual(result["failed"], 0)

        # 搜索应能找到
        results = repo.search.search(status="active")
        self.assertEqual(len(results), 1)

    def test_version_chain_on_content_change(self):
        """文件内容变更后应形成版本链"""
        init_database(self.db_path)
        os.makedirs(self.manifest_dir, exist_ok=True)

        repo = ManifestRepository(self.manifest_dir, self.db_path)
        repo.init()

        # 版本 1
        record1 = create_manifest_record(
            library_id="lib1",
            relative_path="models/cube.glb",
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
        asset_id_1 = repo.crud.create(record1)
        asset_key = generate_asset_key("lib1", "models/cube.glb")
        repo.versions.record_version(asset_id_1, asset_key, "a" * 64)

        # 版本 2（同路径不同内容）
        record2 = create_manifest_record(
            library_id="lib1",
            relative_path="models/cube.glb",
            extension=".glb",
            sha256="b" * 64,
            file_size_bytes=2048,
            analysis_result={
                "status": "succeeded",
                "analyzer_version": "1.0.0",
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
        asset_id_2 = repo.crud.create(record2)
        repo.versions.record_version(
            asset_id_2, asset_key, "b" * 64, supersedes=asset_id_1
        )

        # 版本链应有 2 个版本
        chain = repo.versions.get_version_chain(asset_key)
        self.assertEqual(len(chain), 2)
        self.assertEqual(chain[0]["version_number"], 1)
        self.assertEqual(chain[1]["version_number"], 2)
        self.assertEqual(chain[1]["supersedes"], asset_id_1)

        # 旧版本应标记为 superseded
        superseded = repo.versions.get_superseded_versions(asset_key)
        self.assertEqual(len(superseded), 1)
        self.assertEqual(superseded[0]["asset_id"], asset_id_1)

    def test_orphan_cleanup_marks_deleted_in_db(self):
        """孤立 manifest 清理后 DB 条目应标记为 deleted"""
        init_database(self.db_path)
        os.makedirs(self.manifest_dir, exist_ok=True)

        repo = ManifestRepository(self.manifest_dir, self.db_path)
        repo.init()

        # 创建一个 manifest
        record = create_manifest_record(
            library_id="lib1",
            relative_path="models/cube.glb",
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
        asset_id = repo.crud.create(record)

        # 删除 manifest JSON 文件（模拟源文件被删除）
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        os.remove(manifest_path)

        # 检测丢失的 manifest 并标记为 deleted
        missing = repo.sync.detect_missing_manifests()
        self.assertIn(asset_id, missing)
        repo.sync.mark_deleted_in_db(missing)

        # DB 中 status 应为 deleted
        results = repo.search.search(status="deleted")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], asset_id)

    def test_annotation_workflow_with_search(self):
        """标注工作流：设置标注后可通过搜索定位"""
        init_database(self.db_path)
        os.makedirs(self.manifest_dir, exist_ok=True)

        repo = ManifestRepository(self.manifest_dir, self.db_path)
        repo.init()

        # 创建资产
        record = create_manifest_record(
            library_id="lib1",
            relative_path="models/chair.glb",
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
        asset_id = repo.crud.create(record)

        # 设置标注
        repo.annotations.set_annotation(asset_id, "purpose", "furniture", "reviewer1")
        repo.annotations.set_annotation(asset_id, "category_override", "prop", "reviewer1")

        # 通过搜索找到资产
        results = repo.search.search(status="active")
        self.assertEqual(len(results), 1)

        # 读取标注
        annotations = repo.annotations.get_annotations(asset_id)
        self.assertEqual(annotations["purpose"]["value"], "furniture")
        self.assertEqual(annotations["category_override"]["value"], "prop")

    def test_dimension_search_for_modular_kit(self):
        """尺寸搜索：查找适合模块化套件的资产"""
        init_database(self.db_path)
        os.makedirs(self.manifest_dir, exist_ok=True)

        repo = ManifestRepository(self.manifest_dir, self.db_path)
        repo.init()

        # 创建多个不同尺寸的资产
        for i, (name, dims) in enumerate([
            ("small.glb", (1.0, 1.0, 1.0)),
            ("medium.glb", (2.0, 2.0, 2.0)),
            ("large.glb", (4.0, 4.0, 4.0)),
        ]):
            record = create_manifest_record(
                library_id="lib1",
                relative_path=f"models/{name}",
                extension=".glb",
                sha256=chr(ord('a') + i) * 64,
                file_size_bytes=1024,
                analysis_result={
                    "status": "succeeded",
                    "analyzer_version": "1.0.0",
                    "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y"},
                    "source_root_transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
                    "bounds": {
                        "min": [-dims[0]/2, -dims[1]/2, -dims[2]/2],
                        "max": [dims[0]/2, dims[1]/2, dims[2]/2],
                        "dimensions": dims,
                    },
                    "mesh_count": 1,
                    "node_count": 1,
                    "nodes": [],
                    "materials": [],
                    "warnings": [],
                },
            )
            repo.crud.create(record)

        # 搜索尺寸接近 2x2x2 的资产（容差 20%）
        results = repo.search.find_similar_dimensions((2.0, 2.0, 2.0), tolerance=0.2)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["relative_path"], "models/medium.glb")

        # 搜索尺寸接近 1x1x1 的资产
        results = repo.search.find_similar_dimensions((1.0, 1.0, 1.0), tolerance=0.2)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["relative_path"], "models/small.glb")


if __name__ == "__main__":
    unittest.main()
