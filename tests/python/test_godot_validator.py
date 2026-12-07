"""
测试 P1.8 Godot Import Validation - Godot 导入验证
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from godot_validator import check_godot_available, validate_godot_import


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestGodotValidator(unittest.TestCase):

    def test_godot_available(self):
        """测试 Godot 是否可用"""
        self.assertTrue(check_godot_available(), "Godot should be available")

    def test_validate_glb_import(self):
        """测试 GLB 文件导入验证"""
        result = validate_godot_import(TEST_CUBE, PROJECT_DIR)
        self.assertIsInstance(result, dict)
        self.assertIn("valid", result)
        self.assertIn("godot_version", result)

    def test_validate_nonexistent_file(self):
        """测试验证不存在的文件"""
        result = validate_godot_import("/nonexistent/file.glb", PROJECT_DIR)
        self.assertFalse(result["valid"])
        self.assertIsNotNone(result["error"])

    def test_validate_unsupported_extension(self):
        """测试验证不支持的扩展名"""
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tmp:
            tmp.write(b"test")
            tmp_path = tmp.name
        try:
            result = validate_godot_import(tmp_path, PROJECT_DIR)
            self.assertFalse(result["valid"])
        finally:
            os.unlink(tmp_path)


class TestGodotLoadVerification(unittest.TestCase):
    """Task 7: Godot 导入验证 — D7: 资源可加载性验证"""

    def test_load_verified_field_present(self):
        """D7: 结果中应包含 load_verified 字段"""
        result = validate_godot_import(TEST_CUBE, PROJECT_DIR)
        self.assertIn("load_verified", result)
        self.assertIsInstance(result["load_verified"], bool)

    def test_load_verified_true_for_valid_glb(self):
        """D7: 有效 GLB 文件的 load_verified 应为 True"""
        result = validate_godot_import(TEST_CUBE, PROJECT_DIR)
        self.assertTrue(result["valid"],
                        "Valid GLB should pass import validation")
        self.assertTrue(result["load_verified"],
                        "Valid GLB should be loadable via load()")

    def test_import_valid_true_for_valid_glb(self):
        """D7: 有效 GLB 文件的 valid 应为 True"""
        result = validate_godot_import(TEST_CUBE, PROJECT_DIR)
        self.assertTrue(result["valid"])

    def test_imported_resource_path_present(self):
        """D7: 成功导入后应有 imported_resource_path"""
        result = validate_godot_import(TEST_CUBE, PROJECT_DIR)
        if result["valid"]:
            self.assertIsNotNone(result["imported_resource_path"])
            self.assertTrue(result["imported_resource_path"].startswith("res://"))


if __name__ == "__main__":
    unittest.main()
