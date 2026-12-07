"""
测试 P1.2 Blender Importer - GLB/GLTF 导入
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from blender_importer import (
    BlenderImportError, BlenderNotAvailableError,
    check_blender_available, import_model
)


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestBlenderImporter(unittest.TestCase):

    def test_blender_available(self):
        """测试 Blender 是否可用"""
        self.assertTrue(check_blender_available(), "Blender should be available")

    def test_import_glb_file(self):
        """测试导入 GLB 文件"""
        self.assertTrue(os.path.isfile(TEST_CUBE), f"Test fixture not found: {TEST_CUBE}")
        result = import_model(TEST_CUBE)
        self.assertTrue(result["imported"], "Import should succeed")
        self.assertGreater(result["mesh_count"], 0, "Should have at least one mesh")
        self.assertGreater(result["node_count"], 0, "Should have at least one node")

    def test_import_nonexistent_file(self):
        """测试导入不存在的文件"""
        with self.assertRaises(BlenderImportError):
            import_model("/nonexistent/file.glb")

    def test_import_unsupported_extension(self):
        """测试导入不支持的扩展名"""
        # 创建临时 .txt 文件
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tmp:
            tmp.write(b"test")
            tmp_path = tmp.name
        try:
            with self.assertRaises(BlenderImportError):
                import_model(tmp_path)
        finally:
            os.unlink(tmp_path)

    def test_import_returns_object_info(self):
        """测试导入结果包含对象信息"""
        result = import_model(TEST_CUBE)
        self.assertIn("objects", result)
        self.assertIsInstance(result["objects"], list)
        # 至少有一个 MESH 类型对象
        mesh_found = any(obj["type"] == "MESH" for obj in result["objects"])
        self.assertTrue(mesh_found, "Should have at least one MESH object")


if __name__ == "__main__":
    unittest.main()
