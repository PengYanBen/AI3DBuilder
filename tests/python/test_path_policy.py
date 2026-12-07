"""
测试 P1.1 Path Policy - 安全路径检查、递归扫描
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from path_policy import PathPolicy, PathPolicyError, SUPPORTED_EXTENSIONS


class TestPathPolicy(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="ai3d_test_")
        # 创建测试目录结构
        os.makedirs(os.path.join(self.tmpdir, "subdir1"))
        os.makedirs(os.path.join(self.tmpdir, "subdir2", "nested"))
        os.makedirs(os.path.join(self.tmpdir, ".hidden"))

        # 创建测试文件
        self.create_file("model1.glb")
        self.create_file("model2.gltf")
        self.create_file("subdir1/model3.glb")
        self.create_file("subdir2/nested/model4.glb")
        self.create_file("notmodel.txt")
        self.create_file(".hidden/secret.glb")

    def create_file(self, rel_path):
        full_path = os.path.join(self.tmpdir, rel_path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w") as f:
            f.write("test content")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_safe_path_inside_root(self):
        policy = PathPolicy([self.tmpdir])
        file_path = os.path.join(self.tmpdir, "model1.glb")
        self.assertTrue(policy.is_path_safe(file_path))

    def test_unsafe_path_outside_root(self):
        policy = PathPolicy([self.tmpdir])
        outside_path = os.path.join(tempfile.gettempdir(), "outside.glb")
        self.assertFalse(policy.is_path_safe(outside_path))

    def test_path_traversal_attack(self):
        policy = PathPolicy([self.tmpdir])
        # 尝试路径遍历
        traversal_path = os.path.join(self.tmpdir, "..", "..", "etc", "passwd")
        self.assertFalse(policy.is_path_safe(traversal_path))

    def test_get_relative_path(self):
        policy = PathPolicy([self.tmpdir])
        file_path = os.path.join(self.tmpdir, "subdir1", "model3.glb")
        rel = policy.get_relative_path(file_path)
        self.assertEqual(rel, "subdir1/model3.glb")

    def test_get_library_id(self):
        policy = PathPolicy([self.tmpdir])
        file_path = os.path.join(self.tmpdir, "model1.glb")
        lib_id = policy.get_library_id(file_path)
        self.assertEqual(lib_id, os.path.basename(self.tmpdir))

    def test_recursive_scan(self):
        policy = PathPolicy([self.tmpdir])
        files = policy.scan_directory(self.tmpdir)
        # 应找到 4 个 .glb/.gltf 文件（不含 .hidden 目录中的）
        self.assertEqual(len(files), 4)

    def test_scan_finds_nested_files(self):
        policy = PathPolicy([self.tmpdir])
        files = policy.scan_directory(self.tmpdir)
        nested_found = any("nested" in f for f in files)
        self.assertTrue(nested_found, "Nested directory files should be found")

    def test_scan_skips_hidden_dirs(self):
        policy = PathPolicy([self.tmpdir])
        files = policy.scan_directory(self.tmpdir)
        hidden_found = any(".hidden" in f for f in files)
        self.assertFalse(hidden_found, "Hidden directories should be skipped")

    def test_scan_filters_extensions(self):
        policy = PathPolicy([self.tmpdir])
        files = policy.scan_directory(self.tmpdir)
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            self.assertIn(ext, SUPPORTED_EXTENSIONS)

    def test_nonexistent_root_raises(self):
        with self.assertRaises(PathPolicyError):
            PathPolicy(["/nonexistent/path/that/does/not/exist"])

    def test_scan_outside_allowed_root_raises(self):
        policy = PathPolicy([self.tmpdir])
        with self.assertRaises(PathPolicyError):
            policy.scan_directory("/some/other/path")


if __name__ == "__main__":
    unittest.main()
