"""
测试 P1.9 Scan Report - 结构化扫描报告
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools", "python"))

from scan_report import ScanReport


class TestScanReport(unittest.TestCase):

    def setUp(self):
        self.report = ScanReport()

    def test_add_success(self):
        """测试添加成功项"""
        self.report.add_success("asset_001", "model1.glb")
        self.assertEqual(len(self.report.succeeded), 1)
        self.assertEqual(len(self.report.scanned), 1)

    def test_add_failure(self):
        """测试添加失败项"""
        self.report.add_failure("model2.glb", "Import error")
        self.assertEqual(len(self.report.failed), 1)
        self.assertIn("Import error", self.report.failed[0]["error"])

    def test_add_skip(self):
        """测试添加跳过项"""
        self.report.add_skip("model3.fbx", "Unsupported extension")
        self.assertEqual(len(self.report.skipped), 1)

    def test_add_reuse(self):
        """测试添加重用项"""
        self.report.add_reuse("asset_001", "model1.glb", "SHA-256 match")
        self.assertEqual(len(self.report.reused), 1)

    def test_summary_counts(self):
        """测试摘要计数"""
        self.report.add_success("asset_001", "model1.glb")
        self.report.add_success("asset_002", "model2.glb")
        self.report.add_failure("model3.glb", "Error")
        self.report.add_skip("model4.fbx", "Unsupported")
        self.report.add_reuse("asset_003", "model5.glb", "Match")

        d = self.report.to_dict()
        self.assertEqual(d["summary"]["succeeded"], 2)
        self.assertEqual(d["summary"]["failed"], 1)
        self.assertEqual(d["summary"]["skipped"], 1)
        self.assertEqual(d["summary"]["reused"], 1)
        self.assertEqual(d["summary"]["total_scanned"], 4)  # success + failure + reuse

    def test_save_report(self):
        """测试保存报告"""
        self.report.add_success("asset_001", "model1.glb")
        self.report.complete()

        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            self.report.save(tmp_path)
            self.assertTrue(os.path.isfile(tmp_path))

            import json
            with open(tmp_path, "r") as f:
                loaded = json.load(f)
            self.assertEqual(loaded["summary"]["succeeded"], 1)
        finally:
            os.unlink(tmp_path)

    def test_print_summary(self):
        """测试打印摘要"""
        self.report.add_success("asset_001", "model1.glb")
        self.report.add_failure("model2.glb", "Error")
        self.report.complete()

        text = self.report.print_summary()
        self.assertIn("Scan Report", text)
        self.assertIn("Succeeded: 1", text)
        self.assertIn("Failed:", text)
        self.assertIn("Succeeded:", text)


if __name__ == "__main__":
    unittest.main()
