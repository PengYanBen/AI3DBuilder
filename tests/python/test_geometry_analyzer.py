"""
测试 P1.3 Geometry Analyzer - 几何信息提取
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from geometry_analyzer import AnalyzerError, analyze_asset, ANALYZER_VERSION


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestGeometryAnalyzer(unittest.TestCase):

    def test_analyze_cube(self):
        """测试分析立方体"""
        result = analyze_asset(TEST_CUBE)
        self.assertTrue(result["imported"])
        self.assertEqual(result["analyzer_version"], ANALYZER_VERSION)

    def test_mesh_count(self):
        """测试 Mesh 数量提取"""
        result = analyze_asset(TEST_CUBE)
        self.assertGreaterEqual(result["mesh_count"], 1)

    def test_node_count(self):
        """测试 Node 数量提取"""
        result = analyze_asset(TEST_CUBE)
        self.assertGreaterEqual(result["node_count"], 1)

    def test_node_hierarchy(self):
        """测试节点层级提取"""
        result = analyze_asset(TEST_CUBE)
        self.assertIn("nodes", result)
        self.assertIsInstance(result["nodes"], list)
        for node in result["nodes"]:
            self.assertIn("node_path", node)
            self.assertIn("node_type", node)

    def test_object_transform(self):
        """测试 Object Transform 提取"""
        result = analyze_asset(TEST_CUBE)
        for node in result["nodes"]:
            if "transform" in node:
                transform = node["transform"]
                self.assertIn("position", transform)
                self.assertIn("rotation_deg", transform)
                self.assertIn("scale", transform)
                self.assertEqual(len(transform["position"]), 3)
                self.assertEqual(len(transform["rotation_deg"]), 3)
                self.assertEqual(len(transform["scale"]), 3)

    def test_bounds_extraction(self):
        """测试 Bounds 提取"""
        result = analyze_asset(TEST_CUBE)
        self.assertIn("bounds", result)
        bounds = result["bounds"]
        self.assertIn("min", bounds)
        self.assertIn("max", bounds)
        self.assertIn("dimensions", bounds)
        self.assertEqual(len(bounds["min"]), 3)
        self.assertEqual(len(bounds["max"]), 3)
        self.assertEqual(len(bounds["dimensions"]), 3)

    def test_dimensions_nonzero(self):
        """测试 Dimensions 非零"""
        result = analyze_asset(TEST_CUBE)
        dims = result["bounds"]["dimensions"]
        # 立方体应该有非零尺寸
        self.assertTrue(any(d > 0 for d in dims),
                        f"Dimensions should be non-zero, got: {dims}")

    def test_vertex_and_face_count(self):
        """测试顶点和面数量提取"""
        result = analyze_asset(TEST_CUBE)
        for node in result["nodes"]:
            if node["node_type"] == "MESH":
                self.assertIn("vertex_count", node)
                self.assertIn("face_count", node)
                self.assertGreater(node["vertex_count"], 0)
                self.assertGreater(node["face_count"], 0)

    def test_coordinate_frame(self):
        """测试坐标帧信息"""
        result = analyze_asset(TEST_CUBE)
        self.assertIn("coordinate_frame", result)
        cf = result["coordinate_frame"]
        self.assertIn("up_axis", cf)
        self.assertIn("forward_axis", cf)
        self.assertIn("unit", cf)

    def test_source_root_transform(self):
        """测试源根变换"""
        result = analyze_asset(TEST_CUBE)
        self.assertIn("source_root_transform", result)
        transform = result["source_root_transform"]
        self.assertIn("position", transform)
        self.assertIn("rotation_deg", transform)
        self.assertIn("scale", transform)

    def test_blender_version_recorded(self):
        """测试 Blender 版本被记录"""
        result = analyze_asset(TEST_CUBE)
        self.assertIn("blender_version", result)
        self.assertTrue(len(result["blender_version"]) > 0)

    def test_analyze_nonexistent_file(self):
        """测试分析不存在的文件"""
        with self.assertRaises(AnalyzerError):
            analyze_asset("/nonexistent/file.glb")


class TestCoordinateSystem(unittest.TestCase):
    """Task 3: 坐标系验证测试"""

    CORPUS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "tests", "fixtures", "corpus")

    def test_glb_source_frame_y_up(self):
        """GLB 源文件坐标系应为 +Y up (glTF 2.0 规范)"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        cf = result["coordinate_frame"]
        self.assertEqual(cf["up_axis"], "+Y",
                         "glTF source up_axis should be +Y, got " + cf["up_axis"])

    def test_glb_source_frame_negative_z_forward(self):
        """GLB 源文件前向轴应为 -Z (glTF 2.0 规范)"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        cf = result["coordinate_frame"]
        self.assertEqual(cf["forward_axis"], "-Z",
                         "glTF source forward_axis should be -Z, got " + cf["forward_axis"])

    def test_analysis_frame_z_up(self):
        """分析坐标系应为 +Z up (Blender 内部坐标系)"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        cf = result["coordinate_frame"]
        self.assertEqual(cf["analysis_up_axis"], "+Z",
                         "Blender analysis up_axis should be +Z")
        self.assertEqual(cf["analysis_forward_axis"], "-Y",
                         "Blender analysis forward_axis should be -Y")

    def test_source_to_analysis_transform_present(self):
        """源到分析的坐标转换描述应存在且非空"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        cf = result["coordinate_frame"]
        self.assertIn("source_to_analysis_transform", cf)
        self.assertTrue(len(cf["source_to_analysis_transform"]) > 0,
                        "source_to_analysis_transform should not be empty")

    def test_asymmetric_x_axis_preserved(self):
        """非对称模型 X 轴方向在坐标系转换中不变"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "11_asymmetric.glb"))
        # 侧翼 LWing 应在 +X 方向（X 轴不受 Y-up/Z-up 转换影响）
        wing_node = None
        for node in result["nodes"]:
            if node["node_path"] == "LWing":
                wing_node = node
                break
        self.assertIsNotNone(wing_node, "LWing node should exist")
        self.assertGreater(wing_node["transform"]["position"][0], 0,
                           "LWing should be at positive X (wing extends in +X direction)")

    def test_asymmetric_global_bounds_x(self):
        """非对称模型全局 bounds 在 X 方向应大于 2（侧翼扩展了 X 范围）"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "11_asymmetric.glb"))
        bounds = result["bounds"]
        # LMain: X 范围 [-1, 1], LWing: X 范围 [1.0, 2.0]
        # 全局 X 范围应为 [-1, 2], dimensions[0] = 3
        self.assertGreater(bounds["dimensions"][0], 2.0,
                           "Global X dimension should be > 2.0 due to wing, got " +
                           str(bounds["dimensions"][0]))

    def test_asymmetric_wing_not_in_y(self):
        """非对称模型侧翼不在 Y 方向（验证 Y/Z 不混淆）"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "11_asymmetric.glb"))
        wing_node = None
        for node in result["nodes"]:
            if node["node_path"] == "LWing":
                wing_node = node
                break
        self.assertIsNotNone(wing_node)
        # 侧翼在 +X 方向，不在 +Y 方向
        # 在 Blender +Z up 坐标系中，Y 是水平方向之一
        # 侧翼 position 应为 (1.5, 0, 0.5) — Y 分量为 0
        self.assertAlmostEqual(wing_node["transform"]["position"][1], 0.0, places=4,
                               msg="LWing Y position should be 0, not in Y direction")

    def test_coordinate_frame_consistent_for_all_glb(self):
        """所有 GLB 语料库文件的坐标系应一致为 +Y up"""
        glb_files = [
            "01_single_mesh.glb", "02_multi_object.glb",
            "03_nested_hierarchy.glb", "04_multi_material.glb",
            "05_embedded_texture.glb", "06_offset_origin.glb",
            "07_non_uniform_scale.glb", "08_rotated.glb",
            "09_transparent.glb", "10_missing_texture.glb",
            "11_asymmetric.glb"
        ]
        for glb_file in glb_files:
            with self.subTest(glb=glb_file):
                result = analyze_asset(os.path.join(self.CORPUS_DIR, glb_file))
                cf = result["coordinate_frame"]
                self.assertEqual(cf["up_axis"], "+Y",
                                 glb_file + ": source up_axis should be +Y")
                self.assertEqual(cf["analysis_up_axis"], "+Z",
                                 glb_file + ": analysis up_axis should be +Z")


class TestPivotAndBounds(unittest.TestCase):
    """Task 4: 枢轴和边界验证 — D2/D3/D11/D12"""

    CORPUS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "tests", "fixtures", "corpus")

    # ─── D2: Per-node World Bounds ───

    def test_world_bounds_present_for_mesh(self):
        """D2: MESH 节点应包含 world_bounds 字段"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        for node in result["nodes"]:
            if node["node_type"] == "MESH":
                self.assertIn("world_bounds", node,
                              "MESH node should have world_bounds")
                wb = node["world_bounds"]
                self.assertIn("min", wb)
                self.assertIn("max", wb)
                self.assertIn("dimensions", wb)

    def test_world_bounds_reflect_object_position(self):
        """D2: world_bounds 应反映对象位置偏移"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "06_offset_origin.glb"))
        node = result["nodes"][0]
        # 对象原点在 (2,3,0)，几何体 local bounds [0,1]x[0,1]x[0,1]
        # world bounds 应为 [2,3,0]~[3,4,1]
        wb = node["world_bounds"]
        self.assertAlmostEqual(wb["min"][0], 2.0, places=4)
        self.assertAlmostEqual(wb["min"][1], 3.0, places=4)
        self.assertAlmostEqual(wb["max"][0], 3.0, places=4)
        self.assertAlmostEqual(wb["max"][1], 4.0, places=4)

    def test_world_bounds_nested_hierarchy(self):
        """D2: 嵌套层级中子节点 world_bounds 应反映累积父节点变换"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "03_nested_hierarchy.glb"))
        wall1 = None
        wall2 = None
        for node in result["nodes"]:
            if node["node_path"] == "Building/Floor1/Wall1":
                wall1 = node
            elif node["node_path"] == "Building/Floor2/Wall2":
                wall2 = node
        self.assertIsNotNone(wall1)
        self.assertIsNotNone(wall2)
        # Wall1: position.z=0.75, local bounds [-0.75,0.75]
        # world bounds Z: [0.0, 1.5]
        self.assertAlmostEqual(wall1["world_bounds"]["min"][2], 0.0, places=4)
        self.assertAlmostEqual(wall1["world_bounds"]["max"][2], 1.5, places=4)
        # Wall2: position.z=2.25, local bounds [-0.75,0.75]
        # world bounds Z: [1.5, 3.0]  (2.25-0.75=1.5, 2.25+0.75=3.0)
        # 但 Floor2 parent at z=1.5, so Wall2 world z = 1.5+2.25-0.75=3.0 to 1.5+2.25+0.75=4.5
        self.assertAlmostEqual(wall2["world_bounds"]["min"][2], 3.0, places=4)
        self.assertAlmostEqual(wall2["world_bounds"]["max"][2], 4.5, places=4)

    def test_world_bounds_non_uniform_scale(self):
        """D2: 非均匀缩放后 world_bounds 应反映缩放后的尺寸"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "07_non_uniform_scale.glb"))
        node = result["nodes"][0]
        # scale=(2,0.5,1), local bounds [-0.5,0.5]^3, position=(0,0,0.5)
        # world X: [-1, 1], Y: [-0.25, 0.25], Z: [0, 1]
        wb = node["world_bounds"]
        self.assertAlmostEqual(wb["dimensions"][0], 2.0, places=4)
        self.assertAlmostEqual(wb["dimensions"][1], 0.5, places=4)
        self.assertAlmostEqual(wb["dimensions"][2], 1.0, places=4)

    # ─── D3: Source Origin / Pivot Info ───

    def test_pivot_info_present_for_mesh(self):
        """D3: MESH 节点应包含 pivot_info 字段"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        for node in result["nodes"]:
            if node["node_type"] == "MESH":
                self.assertIn("pivot_info", node)
                pi = node["pivot_info"]
                self.assertIn("geometry_center_local", pi)
                self.assertIn("origin_offset_from_center", pi)

    def test_pivot_info_offset_origin(self):
        """D3: 偏移原点模型的 pivot_info 应显示原点不在几何体中心"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "06_offset_origin.glb"))
        node = result["nodes"][0]
        pi = node["pivot_info"]
        # local bounds [0,1]^3, geometry center = (0.5, 0.5, 0.5)
        # origin (0,0,0) offset from center = (-0.5, -0.5, -0.5)
        self.assertAlmostEqual(pi["geometry_center_local"][0], 0.5, places=4)
        self.assertAlmostEqual(pi["geometry_center_local"][1], 0.5, places=4)
        self.assertAlmostEqual(pi["geometry_center_local"][2], 0.5, places=4)
        self.assertAlmostEqual(pi["origin_offset_from_center"][0], -0.5, places=4)
        self.assertAlmostEqual(pi["origin_offset_from_center"][1], -0.5, places=4)
        self.assertAlmostEqual(pi["origin_offset_from_center"][2], -0.5, places=4)

    def test_pivot_info_centered_origin(self):
        """D3: 居中原点模型的 pivot_info 应显示原点在几何体中心"""
        # 02_multi_object 的 Wall 使用 primitive_cube_add(size=2, location=(0,0,1))
        # local bounds = [-1,1]^3, geometry center = (0,0,0)
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "02_multi_object.glb"))
        for node in result["nodes"]:
            if node["node_type"] == "MESH" and "pivot_info" in node:
                pi = node["pivot_info"]
                # 几何体居中，原点偏移应为 0
                self.assertAlmostEqual(pi["origin_offset_from_center"][0], 0.0, places=4)
                self.assertAlmostEqual(pi["origin_offset_from_center"][1], 0.0, places=4)
                self.assertAlmostEqual(pi["origin_offset_from_center"][2], 0.0, places=4)
                return
        self.fail("No MESH node with pivot_info found")

    # ─── D11: Parent-Child Transform Inheritance ───

    def test_parent_name_root_node(self):
        """D11: 根节点 parent_name 应为空字符串"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "03_nested_hierarchy.glb"))
        for node in result["nodes"]:
            if node["node_path"] == "Building":
                self.assertEqual(node["parent_name"], "",
                                 "Root node parent_name should be empty")
                self.assertFalse(node["inherit_transform"],
                                 "Root node should not inherit transform")

    def test_parent_name_child_node(self):
        """D11: 子节点 parent_name 应为父节点名称"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "03_nested_hierarchy.glb"))
        for node in result["nodes"]:
            if node["node_path"] == "Building/Floor1":
                self.assertEqual(node["parent_name"], "Building")
                self.assertTrue(node["inherit_transform"])
            elif node["node_path"] == "Building/Floor1/Wall1":
                self.assertEqual(node["parent_name"], "Floor1")
                self.assertTrue(node["inherit_transform"])

    def test_parent_name_single_object(self):
        """D11: 单对象模型 parent_name 应为空"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        for node in result["nodes"]:
            self.assertEqual(node["parent_name"], "")
            self.assertFalse(node["inherit_transform"])

    # ─── D12: Transform Flags ───

    def test_transform_flags_non_uniform_scale(self):
        """D12: 非均匀缩放模型应标记 has_non_uniform_scale=True"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "07_non_uniform_scale.glb"))
        for node in result["nodes"]:
            if node["node_type"] == "MESH":
                flags = node["transform_flags"]
                self.assertTrue(flags["has_non_uniform_scale"],
                                "Non-uniform scale model should be flagged")
                self.assertFalse(flags["has_rotation"])

    def test_transform_flags_rotation(self):
        """D12: 旋转模型应标记 has_rotation=True"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "08_rotated.glb"))
        for node in result["nodes"]:
            if node["node_type"] == "MESH":
                flags = node["transform_flags"]
                self.assertTrue(flags["has_rotation"],
                                "Rotated model should be flagged")
                self.assertFalse(flags["has_non_uniform_scale"])

    def test_transform_flags_uniform_no_rotation(self):
        """D12: 无变换模型不应标记任何 flag"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        for node in result["nodes"]:
            if node["node_type"] == "MESH":
                flags = node["transform_flags"]
                self.assertFalse(flags["has_non_uniform_scale"])
                self.assertFalse(flags["has_rotation"])

    def test_transform_flags_present_for_all_nodes(self):
        """D12: 所有节点都应有 transform_flags"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "03_nested_hierarchy.glb"))
        for node in result["nodes"]:
            self.assertIn("transform_flags", node)
            flags = node["transform_flags"]
            self.assertIn("has_non_uniform_scale", flags)
            self.assertIn("has_rotation", flags)


class TestTransformAudit(unittest.TestCase):
    """Part B: 坐标变换审计 — 验证 world_bounds 正确累积父节点变换

    测试模型结构：
        Parent (Empty, 旋转 90° around Z)
        ├── ChildA (Mesh, 非均匀缩放 [2,1,1], 平移 [1,0,0])
        │   └── 单位立方体 (±0.5)
        └── ChildB (Mesh, 平移 [0,3,0])
            └── 单位立方体 (±0.5)
    """

    FIXTURE = os.path.join(os.path.dirname(__file__), "..", "..",
                           "tests", "fixtures", "transform_audit.glb")
    EPSILON = 0.001

    def setUp(self):
        self.result = analyze_asset(self.FIXTURE)

    def _assert_approx(self, actual, expected, msg=""):
        """浮点近似比较"""
        for i, (a, e) in enumerate(zip(actual, expected)):
            self.assertAlmostEqual(a, e, places=3,
                                   msg=f"{msg} axis {i}: got {a}, expected {e}")

    def test_child_a_world_bounds_non_uniform_scale(self):
        """ChildA world_bounds 应反映非均匀缩放 [2,1,1]"""
        child_a = self.result["nodes"][1]  # Parent=0, ChildA=1
        wb = child_a["world_bounds"]
        # 缩放 [2,1,1] 使 Y 维度从 1.0 变为 2.0（经父旋转后 Y 轴对应原 X 轴）
        self._assert_approx(wb["dimensions"], [1.0, 2.0, 1.0],
                            "ChildA world dimensions")

    def test_child_a_world_bounds_parent_rotation(self):
        """ChildA world_bounds 应反映父节点 90° Z 旋转"""
        child_a = self.result["nodes"][1]
        wb = child_a["world_bounds"]
        # 无旋转时 world_bounds = [0, -0.5, -0.5] to [2, 0.5, 0.5]
        # 旋转 90° around Z 后 X→-Y, Y→X: [-0.5, 0, -0.5] to [0.5, 2, 0.5]
        self._assert_approx(wb["min"], [-0.5, 0.0, -0.5],
                            "ChildA world min")
        self._assert_approx(wb["max"], [0.5, 2.0, 0.5],
                            "ChildA world max")

    def test_child_b_world_bounds_translation_under_rotation(self):
        """ChildB world_bounds 应反映旋转父节点下的平移"""
        child_b = self.result["nodes"][2]
        wb = child_b["world_bounds"]
        # 平移 [0,3,0] + 旋转 90° around Z → X 和 Y 交换
        # 无旋转时 world_bounds = [-0.5, 2.5, -0.5] to [0.5, 3.5, 0.5]
        # 旋转后: [-3.5, -0.5, -0.5] to [-2.5, 0.5, 0.5]
        self._assert_approx(wb["min"], [-3.5, -0.5, -0.5],
                            "ChildB world min")
        self._assert_approx(wb["max"], [-2.5, 0.5, 0.5],
                            "ChildB world max")

    def test_local_bounds_unaffected_by_parent(self):
        """局部 bounds 不应受父节点变换影响"""
        for node in self.result["nodes"]:
            if node["node_type"] == "MESH":
                b = node["bounds"]
                self._assert_approx(b["min"], [-0.5, -0.5, -0.5],
                                    node["node_path"] + " local min")
                self._assert_approx(b["max"], [0.5, 0.5, 0.5],
                                    node["node_path"] + " local max")

    def test_global_bounds_union(self):
        """全局 bounds 应为所有 mesh world_bounds 的并集"""
        b = self.result["bounds"]
        # ChildA: [-0.5, 0, -0.5] to [0.5, 2, 0.5]
        # ChildB: [-3.5, -0.5, -0.5] to [-2.5, 0.5, 0.5]
        # Union: [-3.5, -0.5, -0.5] to [0.5, 2, 0.5]
        self._assert_approx(b["min"], [-3.5, -0.5, -0.5], "global min")
        self._assert_approx(b["max"], [0.5, 2.0, 0.5], "global max")

    def test_parent_rotation_flag(self):
        """Parent 应标记 has_rotation=True"""
        parent = self.result["nodes"][0]
        self.assertTrue(parent["transform_flags"]["has_rotation"])

    def test_child_a_non_uniform_scale_flag(self):
        """ChildA 应标记 has_non_uniform_scale=True"""
        child_a = self.result["nodes"][1]
        self.assertTrue(child_a["transform_flags"]["has_non_uniform_scale"])

    def test_child_a_parent_name(self):
        """ChildA 的 parent_name 应为 Parent"""
        child_a = self.result["nodes"][1]
        self.assertEqual(child_a["parent_name"], "Parent")

    def test_child_a_inherit_transform(self):
        """ChildA 应标记 inherit_transform=True"""
        child_a = self.result["nodes"][1]
        self.assertTrue(child_a["inherit_transform"])


class TestMaterialAndTexture(unittest.TestCase):
    """Task 5: 材质和纹理处理验证 — D4/D5"""

    CORPUS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "tests", "fixtures", "corpus")

    # ─── D4: 更精确的 material_type 判断 ───

    def test_material_type_principled_bsdf(self):
        """D4: PrincipledBSDF 材质应被正确识别"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "04_multi_material.glb"))
        for mat in result["materials"]:
            self.assertEqual(mat["material_type"], "PrincipledBSDF",
                             mat["material_name"] + " should be PrincipledBSDF")

    def test_is_transparent_field_present(self):
        """D4: 所有材质应包含 is_transparent 字段"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "04_multi_material.glb"))
        for mat in result["materials"]:
            self.assertIn("is_transparent", mat)
            self.assertIsInstance(mat["is_transparent"], bool)

    def test_blend_method_field_present(self):
        """D4: 所有材质应包含 blend_method 字段"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "04_multi_material.glb"))
        for mat in result["materials"]:
            self.assertIn("blend_method", mat)
            self.assertTrue(len(mat["blend_method"]) > 0)

    def test_opaque_material_not_transparent(self):
        """D4: 不透明材质（Alpha=1.0）不应标记为透明"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "04_multi_material.glb"))
        for mat in result["materials"]:
            self.assertFalse(mat["is_transparent"],
                             mat["material_name"] + " should not be transparent")

    def test_material_type_not_limited_to_two_options(self):
        """D4: material_type 应支持多种类型，不只是 PrincipledBSDF/Surface"""
        # 验证代码中支持多种着色器类型的逻辑存在
        # 通过检查 01_single_mesh 的材质类型不是硬编码的
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"))
        for mat in result["materials"]:
            self.assertIn(mat["material_type"],
                          ["PrincipledBSDF", "DiffuseBSDF", "EmissionBSDF",
                           "GlassBSDF", "MixShader", "NodeBased", "Surface"])

    # ─── D5: 纹理缺失/无效引用检测 ───

    def test_texture_info_field_present(self):
        """D5: 所有材质应包含 texture_info 字段"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "04_multi_material.glb"))
        for mat in result["materials"]:
            self.assertIn("texture_info", mat)
            self.assertIsInstance(mat["texture_info"], list)

    def test_warnings_field_present(self):
        """D5: 所有材质应包含 warnings 字段"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "04_multi_material.glb"))
        for mat in result["materials"]:
            self.assertIn("warnings", mat)
            self.assertIsInstance(mat["warnings"], list)

    def test_packed_texture_detected(self):
        """D5: 嵌入纹理应被检测为 packed 状态"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "05_embedded_texture.glb"))
        mat = result["materials"][0]
        self.assertTrue(len(mat["texture_info"]) > 0,
                        "Embedded texture model should have texture_info")
        tex = mat["texture_info"][0]
        self.assertEqual(tex["status"], "packed",
                         "Embedded texture should be detected as packed")
        self.assertTrue(tex["is_packed"],
                        "is_packed should be True for embedded texture")
        self.assertTrue(len(tex["image_name"]) > 0,
                        "image_name should be present for packed texture")

    def test_texture_info_status_valid_values(self):
        """D5: texture_info 的 status 应为有效枚举值"""
        valid_statuses = {"ok", "packed", "missing_image", "invalid_path"}
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "05_embedded_texture.glb"))
        for mat in result["materials"]:
            for tex in mat["texture_info"]:
                self.assertIn(tex["status"], valid_statuses,
                              "Invalid texture status: " + tex["status"])

    def test_no_texture_no_warnings(self):
        """D5: 无纹理的材质不应有纹理相关警告"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "04_multi_material.glb"))
        for mat in result["materials"]:
            self.assertEqual(len(mat["warnings"]), 0,
                             mat["material_name"] + " should have no warnings")
            self.assertEqual(len(mat["texture_info"]), 0)

    def test_texture_info_structure(self):
        """D5: texture_info 条目应包含完整字段"""
        result = analyze_asset(os.path.join(self.CORPUS_DIR, "05_embedded_texture.glb"))
        mat = result["materials"][0]
        for tex in mat["texture_info"]:
            self.assertIn("node_name", tex)
            self.assertIn("status", tex)
            self.assertIn("image_name", tex)
            self.assertIn("filepath", tex)
            self.assertIn("is_packed", tex)


class TestTransparencyAudit(unittest.TestCase):
    """Part C: 透明度审计 — 验证源 GLB 材质数据保留

    Blender glTF 导入器对透明度信息的处理：
    - alphaMode=OPAQUE → blend_method=HASHED (错误)
    - alphaMode=MASK → blend_method=HASHED, Alpha=1.0 (丢失 alpha 值)
    - alphaMode=BLEND → blend_method=BLEND, Alpha=baseColorFactor[3] (部分正确)
    - Base Color Alpha 分量始终被重置为 1.0

    source_materials 字段绕过 Blender，直接从 GLB 二进制提取原始材质数据。
    """

    FIXTURE = os.path.join(os.path.dirname(__file__), "..", "..",
                           "tests", "fixtures", "transparency_source.glb")

    def setUp(self):
        self.result = analyze_asset(self.FIXTURE)

    def test_source_materials_present(self):
        """源材质数据应存在于分析结果中"""
        self.assertIn("source_materials", self.result)
        self.assertEqual(len(self.result["source_materials"]), 3)

    def test_source_alpha_mode_preserved(self):
        """源 alphaMode 应被正确保留（OPAQUE/MASK/BLEND）"""
        sm = self.result["source_materials"]
        modes = [m["alphaMode"] for m in sm]
        self.assertIn("OPAQUE", modes)
        self.assertIn("MASK", modes)
        self.assertIn("BLEND", modes)

    def test_source_base_color_alpha_preserved(self):
        """源 baseColorAlpha 应被正确保留"""
        sm = self.result["source_materials"]
        for mat in sm:
            if mat["alphaMode"] == "BLEND":
                self.assertAlmostEqual(mat["baseColorAlpha"], 0.3, places=3)
            elif mat["alphaMode"] == "MASK":
                self.assertAlmostEqual(mat["baseColorAlpha"], 0.5, places=3)
            elif mat["alphaMode"] == "OPAQUE":
                self.assertAlmostEqual(mat["baseColorAlpha"], 1.0, places=3)

    def test_source_alpha_cutoff_preserved(self):
        """源 alphaCutoff 应被正确保留"""
        sm = self.result["source_materials"]
        for mat in sm:
            if mat["alphaMode"] == "MASK":
                self.assertAlmostEqual(mat["alphaCutoff"], 0.5, places=3)

    def test_blender_import_loses_mask_transparency(self):
        """Blender 导入后 MASK 材质的透明度信息丢失"""
        # 源数据中 MatMask 的 alphaMode=MASK, baseColorAlpha=0.5
        # Blender 导入后 is_transparent=False, blend_method=HASHED
        blender_mats = self.result["materials"]
        mask_mat = None
        for m in blender_mats:
            if "Mask" in m["material_name"]:
                mask_mat = m
                break
        self.assertIsNotNone(mask_mat, "MatMask should exist in Blender materials")
        self.assertFalse(mask_mat["is_transparent"],
                         "Blender import loses MASK transparency (known issue)")

    def test_blender_import_preserves_blend_transparency(self):
        """Blender 导入后 BLEND 材质的透明度信息部分保留"""
        blender_mats = self.result["materials"]
        blend_mat = None
        for m in blender_mats:
            if "Blend" in m["material_name"]:
                blend_mat = m
                break
        self.assertIsNotNone(blend_mat, "MatBlend should exist in Blender materials")
        self.assertTrue(blend_mat["is_transparent"],
                        "Blender import preserves BLEND transparency")
        self.assertEqual(blend_mat["blend_method"], "BLEND")

    def test_source_materials_structure(self):
        """源材质数据应包含完整字段"""
        for mat in self.result["source_materials"]:
            self.assertIn("name", mat)
            self.assertIn("alphaMode", mat)
            self.assertIn("alphaCutoff", mat)
            self.assertIn("baseColorFactor", mat)
            self.assertIn("baseColorAlpha", mat)
            self.assertIn("doubleSided", mat)
            self.assertIn("metallicFactor", mat)
            self.assertIn("roughnessFactor", mat)


if __name__ == "__main__":
    unittest.main()
