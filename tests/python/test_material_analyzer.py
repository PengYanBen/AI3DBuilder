"""
测试 P1.4 Material Analyzer - 材质信息提取
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from geometry_analyzer import analyze_asset


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestMaterialAnalyzer(unittest.TestCase):

    def test_materials_field_exists(self):
        """测试 materials 字段存在"""
        result = analyze_asset(TEST_CUBE)
        self.assertIn("materials", result)
        self.assertIsInstance(result["materials"], list)

    def test_material_summary_structure(self):
        """测试材质摘要结构"""
        result = analyze_asset(TEST_CUBE)
        for mat in result["materials"]:
            self.assertIn("slot_index", mat)
            self.assertIn("material_name", mat)
            # material_type 和 texture_paths 是可选的

    def test_material_indices_in_nodes(self):
        """测试节点中的材质索引"""
        result = analyze_asset(TEST_CUBE)
        for node in result["nodes"]:
            if node["node_type"] == "MESH":
                if "material_indices" in node:
                    self.assertIsInstance(node["material_indices"], list)


if __name__ == "__main__":
    unittest.main()
