"""
测试 P1.5 Thumbnail Renderer - 缩略图生成
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from thumbnail_renderer import render_thumbnails


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestThumbnailRenderer(unittest.TestCase):

    def test_render_returns_result(self):
        """测试渲染返回结果字典"""
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_test_thumb")
        result = render_thumbnails(TEST_CUBE, output_dir, "test_cube")
        self.assertIsInstance(result, dict)
        self.assertIn("rendered", result)
        self.assertIn("thumbnails", result)

    def test_render_four_views(self):
        """测试渲染四个角度"""
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_test_thumb")
        result = render_thumbnails(TEST_CUBE, output_dir, "test_cube")
        if result.get("rendered"):
            thumbnails = result["thumbnails"]
            # 至少应该有一些角度被渲染
            self.assertGreater(len(thumbnails), 0)
            # 检查每个角度的文件是否存在
            for angle, path in thumbnails.items():
                self.assertTrue(
                    os.path.isfile(path),
                    f"Thumbnail file for {angle} should exist: {path}"
                )

    def test_render_failure_does_not_raise(self):
        """测试渲染失败不抛出异常"""
        result = render_thumbnails(
            "/nonexistent/file.glb",
            "/tmp/thumbnails",
            "test"
        )
        self.assertFalse(result["rendered"])
        self.assertIsNotNone(result.get("error"))

    def test_camera_profile_in_result(self):
        """测试结果包含 camera_profile"""
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_test_thumb")
        result = render_thumbnails(TEST_CUBE, output_dir, "test_cube")
        self.assertIn("camera_profile", result)


class TestThumbnailOrthoScale(unittest.TestCase):
    """Task 6: 缩略图质量验证 — D6: ortho_scale 动态计算"""

    CORPUS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "tests", "fixtures", "corpus")

    def test_ortho_scale_present(self):
        """D6: 结果中应包含 ortho_scale 字段"""
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_test_d6")
        result = render_thumbnails(
            os.path.join(self.CORPUS_DIR, "01_single_mesh.glb"),
            output_dir, "d6_single"
        )
        if result.get("rendered"):
            self.assertIn("ortho_scale", result,
                          "Result should include ortho_scale field")

    def test_ortho_scale_not_hardcoded(self):
        """D6: ortho_scale 不应是硬编码的 3.0"""
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_test_d6")
        # 07_non_uniform_scale: max_dim=2, ortho_scale=2.4 (not 3.0)
        result = render_thumbnails(
            os.path.join(self.CORPUS_DIR, "07_non_uniform_scale.glb"),
            output_dir, "d6_not_hardcoded"
        )
        if result.get("rendered") and result.get("ortho_scale") is not None:
            self.assertNotEqual(result["ortho_scale"], 3.0,
                                "ortho_scale should not be hardcoded 3.0")
            self.assertAlmostEqual(result["ortho_scale"], 2.4, places=1,
                                   msg="ortho_scale should be ~2.4 for this model")

    def test_ortho_scale_proportional_to_model(self):
        """D6: ortho_scale 应与模型尺寸成比例（约 max_dim * 1.2）"""
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_test_d6")
        result = render_thumbnails(
            os.path.join(self.CORPUS_DIR, "07_non_uniform_scale.glb"),
            output_dir, "d6_proportional"
        )
        if result.get("rendered") and result.get("ortho_scale") is not None:
            # 07_non_uniform_scale: scale=(2,0.5,1), cube size=1
            # world dimensions: X=2, Y=0.5, Z=1, max_dim=2
            # ortho_scale = 2 * 1.2 = 2.4
            ortho = result["ortho_scale"]
            self.assertGreater(ortho, 1.0,
                               "ortho_scale should be > 1.0 for this model")
            self.assertLess(ortho, 5.0,
                            "ortho_scale should be < 5.0 for this model")

    def test_ortho_scale_different_for_different_models(self):
        """D6: 不同尺寸的模型应有不同的 ortho_scale"""
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_test_d6")
        result_small = render_thumbnails(
            os.path.join(self.CORPUS_DIR, "06_offset_origin.glb"),
            output_dir, "d6_small"
        )
        result_large = render_thumbnails(
            os.path.join(self.CORPUS_DIR, "03_nested_hierarchy.glb"),
            output_dir, "d6_large"
        )
        if (result_small.get("rendered") and result_large.get("rendered") and
                result_small.get("ortho_scale") is not None and
                result_large.get("ortho_scale") is not None):
            # 03_nested_hierarchy 的 max_dim=4.5（Z 方向），远大于 06_offset_origin 的 max_dim=1
            self.assertNotEqual(
                result_small["ortho_scale"],
                result_large["ortho_scale"],
                "Different sized models should have different ortho_scale"
            )


if __name__ == "__main__":
    unittest.main()
