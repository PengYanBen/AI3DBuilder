"""
测试源文件不被修改
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from manifest_writer import compute_sha256
from geometry_analyzer import analyze_asset
from thumbnail_renderer import render_thumbnails


PROJECT_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
FIXTURE_DIR = os.path.join(PROJECT_DIR, "tests", "fixtures")
TEST_CUBE = os.path.join(FIXTURE_DIR, "test_cube.glb")


class TestSourceFileIntegrity(unittest.TestCase):

    def test_sha256_unchanged_after_analysis(self):
        """测试分析后源文件 SHA-256 不变"""
        sha_before = compute_sha256(TEST_CUBE)
        analyze_asset(TEST_CUBE)
        sha_after = compute_sha256(TEST_CUBE)
        self.assertEqual(sha_before, sha_after,
                         "Source file SHA-256 must not change after analysis")

    def test_sha256_unchanged_after_thumbnail(self):
        """测试缩略图渲染后源文件 SHA-256 不变"""
        sha_before = compute_sha256(TEST_CUBE)
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_integrity_test")
        render_thumbnails(TEST_CUBE, output_dir, "test_cube")
        sha_after = compute_sha256(TEST_CUBE)
        self.assertEqual(sha_before, sha_after,
                         "Source file SHA-256 must not change after thumbnail rendering")

    def test_sha256_unchanged_after_multiple_operations(self):
        """测试多次操作后源文件 SHA-256 不变"""
        sha_before = compute_sha256(TEST_CUBE)
        analyze_asset(TEST_CUBE)
        output_dir = os.path.join(PROJECT_DIR, "data", "thumbnails", "_integrity_test2")
        render_thumbnails(TEST_CUBE, output_dir, "test_cube")
        analyze_asset(TEST_CUBE)
        sha_after = compute_sha256(TEST_CUBE)
        self.assertEqual(sha_before, sha_after)


if __name__ == "__main__":
    unittest.main()
