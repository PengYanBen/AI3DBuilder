"""
Phase 2B — Asset Browser 数据层测试

测试 AssetRepositoryBridge 的 Python 端等效逻辑，
验证数据访问层与现有 Manifest JSON 的兼容性。
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))

from manifest_writer import create_manifest_record, save_manifest, load_manifest
from database import generate_asset_key


def make_test_manifest(library_id="test_lib", relative_path="models/cube.glb",
                       sha256="a" * 64, file_size=1024):
    analysis_result = {
        "status": "succeeded",
        "analyzer_version": "1.0.0",
        "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y", "unit": "meter"},
        "source_root_transform": {"position": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        "bounds": {"min": [-1, -1, -1], "max": [1, 1, 1], "dimensions": [2, 2, 2]},
        "mesh_count": 1,
        "node_count": 2,
        "nodes": [{"name": "Cube", "vertex_count": 24, "face_count": 12}],
        "materials": [{"name": "Mat", "alpha_mode": "OPAQUE", "texture_count": 0}],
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


class TestAssetListing(unittest.TestCase):
    """测试资产列表功能"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        self.thumbnail_dir = os.path.join(self.tmpdir, "thumbnails")
        os.makedirs(self.manifest_dir, exist_ok=True)
        os.makedirs(self.thumbnail_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _list_assets_from_manifests(self):
        """模拟 AssetRepositoryBridge.list_assets() 的 Python 端逻辑"""
        assets = []
        for filename in os.listdir(self.manifest_dir):
            if not filename.endswith(".json"):
                continue
            path = os.path.join(self.manifest_dir, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    record = json.load(f)
            except (json.JSONDecodeError, IOError):
                continue
            source = record.get("source", {})
            analysis = record.get("analysis", {})
            classification = record.get("classification", {})
            review = record.get("review", {})
            bounds = analysis.get("bounds", {})
            library_id = source.get("library_id", "")
            relative_path = source.get("relative_path", "")

            assets.append({
                "asset_id": record.get("asset_id", ""),
                "asset_key": generate_asset_key(library_id, relative_path),
                "library_id": library_id,
                "relative_path": relative_path,
                "extension": source.get("extension", ""),
                "status": "deleted" if review.get("status") == "deleted" else "active",
                "mesh_count": analysis.get("mesh_count", 0),
                "node_count": analysis.get("node_count", 0),
                "dimensions": bounds.get("dimensions", [0, 0, 0]),
                "category": classification.get("category", "unknown"),
                "subcategory": classification.get("subcategory", "unknown"),
                "needs_review": classification.get("needs_review", True),
            })
        return assets

    def test_empty_database(self):
        """空数据库应返回空列表"""
        assets = self._list_assets_from_manifests()
        self.assertEqual(len(assets), 0)

    def test_single_asset(self):
        """单个资产应正确列出"""
        record = make_test_manifest()
        save_manifest(record, os.path.join(self.manifest_dir, f"{record['asset_id']}.json"))

        assets = self._list_assets_from_manifests()
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0]["asset_id"], record["asset_id"])

    def test_multiple_assets(self):
        """多个资产应全部列出"""
        for i in range(5):
            record = make_test_manifest(
                relative_path=f"models/item_{i}.glb",
                sha256=chr(ord('a') + i) * 64
            )
            save_manifest(record, os.path.join(self.manifest_dir, f"{record['asset_id']}.json"))

        assets = self._list_assets_from_manifests()
        self.assertEqual(len(assets), 5)

    def test_invalid_manifest_skipped(self):
        """无效 manifest JSON 应被跳过"""
        # 写入一个无效 JSON
        with open(os.path.join(self.manifest_dir, "invalid.json"), "w") as f:
            f.write("{ broken json")

        # 写入一个有效 manifest
        record = make_test_manifest()
        save_manifest(record, os.path.join(self.manifest_dir, f"{record['asset_id']}.json"))

        assets = self._list_assets_from_manifests()
        self.assertEqual(len(assets), 1)

    def test_non_json_files_skipped(self):
        """非 JSON 文件应被跳过"""
        with open(os.path.join(self.manifest_dir, "readme.txt"), "w") as f:
            f.write("not a manifest")

        record = make_test_manifest()
        save_manifest(record, os.path.join(self.manifest_dir, f"{record['asset_id']}.json"))

        assets = self._list_assets_from_manifests()
        self.assertEqual(len(assets), 1)


class TestThumbnailPaths(unittest.TestCase):
    """测试缩略图路径查找"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.thumbnail_dir = os.path.join(self.tmpdir, "thumbnails")
        os.makedirs(self.thumbnail_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _get_thumbnail_paths(self, asset_id):
        """模拟 AssetRepositoryBridge.get_thumbnail_paths()"""
        thumb_dir = os.path.join(self.thumbnail_dir, asset_id)
        paths = {}
        for view in ["perspective", "front", "side", "top"]:
            path = os.path.join(thumb_dir, f"{asset_id}_{view}.png")
            paths[view] = path if os.path.isfile(path) else ""
        return paths

    def test_missing_thumbnail(self):
        """不存在的缩略图应返回空路径"""
        paths = self._get_thumbnail_paths("nonexistent")
        for view in ["perspective", "front", "side", "top"]:
            self.assertEqual(paths[view], "")

    def test_existing_thumbnail(self):
        """存在的缩略图应返回正确路径"""
        asset_id = "test_asset"
        thumb_dir = os.path.join(self.thumbnail_dir, asset_id)
        os.makedirs(thumb_dir)

        for view in ["perspective", "front", "side", "top"]:
            path = os.path.join(thumb_dir, f"{asset_id}_{view}.png")
            with open(path, "wb") as f:
                f.write(b"fake png data")

        paths = self._get_thumbnail_paths(asset_id)
        for view in ["perspective", "front", "side", "top"]:
            self.assertNotEqual(paths[view], "")
            self.assertTrue(os.path.isfile(paths[view]))

    def test_partial_thumbnail(self):
        """部分缩略图存在时应只返回存在的路径"""
        asset_id = "partial_asset"
        thumb_dir = os.path.join(self.thumbnail_dir, asset_id)
        os.makedirs(thumb4 := thumb_dir)

        # 只创建 perspective 和 front
        for view in ["perspective", "front"]:
            path = os.path.join(thumb4, f"{asset_id}_{view}.png")
            with open(path, "wb") as f:
                f.write(b"fake png data")

        paths = self._get_thumbnail_paths(asset_id)
        self.assertNotEqual(paths["perspective"], "")
        self.assertNotEqual(paths["front"], "")
        self.assertEqual(paths["side"], "")
        self.assertEqual(paths["top"], "")


class TestSearchFilters(unittest.TestCase):
    """测试搜索和过滤功能"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir, exist_ok=True)
        self._populate_test_data()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _populate_test_data(self):
        """创建测试数据"""
        self.records = []
        for i, (cat, subcat, lib, path, needs_review) in enumerate([
            ("prop", "furniture", "lib1", "models/chair.glb", False),
            ("prop", "weapon", "lib1", "models/sword.glb", True),
            ("environment", "building", "lib2", "models/house.glb", True),
            ("environment", "terrain", "lib2", "models/hill.glb", False),
            ("character", "human", "lib3", "models/npc.glb", True),
        ]):
            record = make_test_manifest(
                library_id=lib, relative_path=path, sha256=chr(ord('a') + i) * 64
            )
            record["classification"]["category"] = cat
            record["classification"]["subcategory"] = subcat
            record["classification"]["needs_review"] = needs_review
            save_manifest(record, os.path.join(self.manifest_dir, f"{record['asset_id']}.json"))
            self.records.append(record)

    def _list_and_filter(self, filters):
        """模拟搜索过滤逻辑"""
        assets = []
        for filename in os.listdir(self.manifest_dir):
            if not filename.endswith(".json"):
                continue
            with open(os.path.join(self.manifest_dir, filename), "r", encoding="utf-8") as f:
                record = json.load(f)
            source = record.get("source", {})
            classification = record.get("classification", {})
            asset = {
                "category": classification.get("category", "unknown"),
                "subcategory": classification.get("subcategory", "unknown"),
                "library_id": source.get("library_id", ""),
                "relative_path": source.get("relative_path", ""),
                "extension": source.get("extension", ""),
                "needs_review": classification.get("needs_review", True),
                "mesh_count": record.get("analysis", {}).get("mesh_count", 0),
            }
            if self._matches(asset, filters):
                assets.append(asset)
        return assets

    def _matches(self, asset, filters):
        for key, value in filters.items():
            if key == "category" and asset.get("category") != value:
                return False
            if key == "library_id" and asset.get("library_id") != value:
                return False
            if key == "needs_review" and asset.get("needs_review") != value:
                return False
            if key == "extension" and asset.get("extension") != value:
                return False
            if key == "name_search":
                if value.lower() not in asset.get("relative_path", "").lower():
                    return False
        return True

    def test_filter_by_category(self):
        results = self._list_and_filter({"category": "prop"})
        self.assertEqual(len(results), 2)

    def test_filter_by_library(self):
        results = self._list_and_filter({"library_id": "lib2"})
        self.assertEqual(len(results), 2)

    def test_filter_by_needs_review(self):
        results = self._list_and_filter({"needs_review": True})
        self.assertEqual(len(results), 3)

    def test_filter_by_name_search(self):
        results = self._list_and_filter({"name_search": "chair"})
        self.assertEqual(len(results), 1)

    def test_filter_combined(self):
        results = self._list_and_filter({"category": "prop", "needs_review": True})
        self.assertEqual(len(results), 1)

    def test_filter_no_results(self):
        results = self._list_and_filter({"category": "nonexistent"})
        self.assertEqual(len(results), 0)


class TestAnnotationUpdate(unittest.TestCase):
    """测试标注更新功能"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir, exist_ok=True)
        record = make_test_manifest()
        self.asset_id = record["asset_id"]
        save_manifest(record, os.path.join(self.manifest_dir, f"{self.asset_id}.json"))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _set_annotation(self, asset_id, key, value, user="test"):
        """模拟 AnnotationStore.set_annotation() 的 Manifest-first 顺序"""
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        with open(manifest_path, "r", encoding="utf-8") as f:
            record = json.load(f)
        if "annotations" not in record:
            record["annotations"] = {}
        record["annotations"][key] = {"value": value, "set_by": user}
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2)

    def _get_annotations(self, asset_id):
        manifest_path = os.path.join(self.manifest_dir, f"{asset_id}.json")
        with open(manifest_path, "r", encoding="utf-8") as f:
            record = json.load(f)
        return record.get("annotations", {})

    def test_set_annotation(self):
        self._set_annotation(self.asset_id, "purpose", "decoration")
        annotations = self._get_annotations(self.asset_id)
        self.assertIn("purpose", annotations)
        self.assertEqual(annotations["purpose"]["value"], "decoration")

    def test_update_annotation(self):
        self._set_annotation(self.asset_id, "purpose", "decoration")
        self._set_annotation(self.asset_id, "purpose", "gameplay")
        annotations = self._get_annotations(self.asset_id)
        self.assertEqual(annotations["purpose"]["value"], "gameplay")

    def test_delete_annotation(self):
        self._set_annotation(self.asset_id, "purpose", "decoration")
        manifest_path = os.path.join(self.manifest_dir, f"{self.asset_id}.json")
        with open(manifest_path, "r", encoding="utf-8") as f:
            record = json.load(f)
        del record["annotations"]["purpose"]
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2)

        annotations = self._get_annotations(self.asset_id)
        self.assertNotIn("purpose", annotations)


class TestVersionHistory(unittest.TestCase):
    """测试版本历史功能"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_version_history_same_path(self):
        """同一路径的不同内容版本应能通过 asset_key 关联"""
        # 版本 1
        r1 = make_test_manifest(
            library_id="lib1", relative_path="models/cube.glb", sha256="a" * 64
        )
        save_manifest(r1, os.path.join(self.manifest_dir, f"{r1['asset_id']}.json"))

        # 版本 2（同路径不同内容）
        r2 = make_test_manifest(
            library_id="lib1", relative_path="models/cube.glb", sha256="b" * 64
        )
        save_manifest(r2, os.path.join(self.manifest_dir, f"{r2['asset_id']}.json"))

        # 查找版本历史：通过 asset_key
        asset_key = generate_asset_key("lib1", "models/cube.glb")

        versions = []
        for filename in os.listdir(self.manifest_dir):
            if not filename.endswith(".json"):
                continue
            with open(os.path.join(self.manifest_dir, filename), "r", encoding="utf-8") as f:
                record = json.load(f)
            source = record.get("source", {})
            lib = source.get("library_id", "")
            path = source.get("relative_path", "")
            if generate_asset_key(lib, path) == asset_key:
                versions.append(record)

        self.assertEqual(len(versions), 2)

    def test_different_paths_different_keys(self):
        """不同路径的资产应有不同的 asset_key"""
        r1 = make_test_manifest(
            library_id="lib1", relative_path="models/cube.glb", sha256="a" * 64
        )
        r2 = make_test_manifest(
            library_id="lib1", relative_path="models/sphere.glb", sha256="b" * 64
        )

        key1 = generate_asset_key("lib1", "models/cube.glb")
        key2 = generate_asset_key("lib1", "models/sphere.glb")
        self.assertNotEqual(key1, key2)


class TestPagination(unittest.TestCase):
    """测试分页功能"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.manifest_dir = os.path.join(self.tmpdir, "manifests")
        os.makedirs(self.manifest_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_pagination(self):
        """分页应正确返回指定范围的资产"""
        # 创建 10 个资产
        for i in range(10):
            record = make_test_manifest(
                relative_path=f"models/item_{i}.glb",
                sha256=chr(ord('a') + i) * 64
            )
            save_manifest(record, os.path.join(self.manifest_dir, f"{record['asset_id']}.json"))

        # 模拟分页
        all_files = sorted([f for f in os.listdir(self.manifest_dir) if f.endswith(".json")])
        page_size = 4

        # Page 0: items 0-3
        page0 = all_files[0:4]
        self.assertEqual(len(page0), 4)

        # Page 1: items 4-7
        page1 = all_files[4:8]
        self.assertEqual(len(page1), 4)

        # Page 2: items 8-9
        page2 = all_files[8:10]
        self.assertEqual(len(page2), 2)

        # Page 3: empty
        page3 = all_files[10:14]
        self.assertEqual(len(page3), 0)


if __name__ == "__main__":
    unittest.main()
