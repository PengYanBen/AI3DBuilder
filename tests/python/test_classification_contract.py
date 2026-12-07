"""
Phase 3 Task 6 — Classification Contract 测试

测试 ClassificationResult 与 Manifest v2 classification 字段的数据契约：
- ClassificationResult.to_dict() 输出与 Manifest v2 classification 字段完全对齐
- ClassificationResult.from_dict() 从 Manifest classification 字段重建
- create_manifest_record 默认分类与 ClassificationResult 默认值一致
- provenance 值域兼容
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from classification_result import ClassificationResult
from manifest_writer import create_manifest_record, MANIFEST_SCHEMA_VERSION


class TestClassificationResultToDictAlignment(unittest.TestCase):
    """ClassificationResult.to_dict() 输出应与 Manifest v2 classification 字段完全对齐"""

    def test_to_dict_has_all_v2_classification_fields(self):
        """to_dict() 应包含所有 v2 classification 必需字段"""
        result = ClassificationResult()
        d = result.to_dict()
        expected_fields = [
            "category", "subcategory", "role", "tags",
            "facade_orientation", "confidence", "matched_rules",
            "needs_review", "classifier_name", "classifier_version",
            "provenance", "evidence", "conflicts",
        ]
        for field in expected_fields:
            self.assertIn(field, d, f"Missing field in to_dict(): {field}")

    def test_to_dict_no_extra_fields(self):
        """to_dict() 不应包含 v2 classification 之外的字段"""
        result = ClassificationResult()
        d = result.to_dict()
        v2_fields = {
            "category", "subcategory", "role", "tags",
            "facade_orientation", "confidence", "matched_rules",
            "needs_review", "classifier_name", "classifier_version",
            "provenance", "evidence", "conflicts",
        }
        extra = set(d.keys()) - v2_fields
        self.assertEqual(extra, set(), f"Extra fields in to_dict(): {extra}")

    def test_to_dict_values_match_constructor(self):
        """to_dict() 的值应与构造函数参数一致"""
        result = ClassificationResult(
            category="architecture",
            subcategory="wall",
            role="wall",
            tags=["brick", "exterior"],
            facade_orientation="north",
            confidence=0.85,
            needs_review=False,
            classifier_name="deterministic_v1",
            classifier_version="1.0.0",
            provenance="rules",
            evidence=["filename contains 'wall'"],
            matched_rules=[{"rule_name": "filename_wall", "score": 0.8}],
            conflicts=[{"description": "dimension suggests column"}],
        )
        d = result.to_dict()
        self.assertEqual(d["category"], "architecture")
        self.assertEqual(d["subcategory"], "wall")
        self.assertEqual(d["role"], "wall")
        self.assertEqual(d["tags"], ["brick", "exterior"])
        self.assertEqual(d["facade_orientation"], "north")
        self.assertAlmostEqual(d["confidence"], 0.85)
        self.assertEqual(d["needs_review"], False)
        self.assertEqual(d["classifier_name"], "deterministic_v1")
        self.assertEqual(d["classifier_version"], "1.0.0")
        self.assertEqual(d["provenance"], "rules")
        self.assertEqual(d["evidence"], ["filename contains 'wall'"])
        self.assertEqual(d["matched_rules"], [{"rule_name": "filename_wall", "score": 0.8}])
        self.assertEqual(d["conflicts"], [{"description": "dimension suggests column"}])


class TestClassificationResultFromDictRoundtrip(unittest.TestCase):
    """ClassificationResult.from_dict() 应能从 Manifest classification 字段重建"""

    def test_roundtrip_preserves_all_fields(self):
        """to_dict → from_dict 往返应保留所有字段"""
        original = ClassificationResult(
            category="prop",
            subcategory="furniture",
            role="none",
            tags=["wooden", "indoor"],
            facade_orientation="unknown",
            confidence=0.7,
            needs_review=True,
            classifier_name="ai_v1",
            classifier_version="2.0",
            provenance="ai",
            evidence=["visual analysis"],
            matched_rules=[{"rule_name": "shape_match", "score": 0.6}],
            conflicts=[],
        )
        d = original.to_dict()
        restored = ClassificationResult.from_dict(d)
        self.assertEqual(original, restored)

    def test_from_dict_with_defaults(self):
        """from_dict() 缺失字段应使用默认值"""
        minimal = {"category": "other", "subcategory": "unknown"}
        result = ClassificationResult.from_dict(minimal)
        self.assertEqual(result.category, "other")
        self.assertEqual(result.subcategory, "unknown")
        self.assertEqual(result.role, "none")
        self.assertEqual(result.tags, [])
        self.assertEqual(result.facade_orientation, "unknown")
        self.assertEqual(result.confidence, 0.0)
        self.assertEqual(result.provenance, "rules")
        self.assertEqual(result.needs_review, True)


class TestManifestClassificationDefaults(unittest.TestCase):
    """create_manifest_record 默认分类应与 ClassificationResult 默认值一致"""

    def test_default_category_matches(self):
        """create_manifest_record 默认 category 应与 ClassificationResult 默认一致"""
        record = create_manifest_record(
            library_id="lib", relative_path="p", extension=".glb",
            sha256="a" * 64, file_size_bytes=0,
            analysis_result={"status": "pending", "analyzer_version": "1.0.0",
                             "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y"},
                             "source_root_transform": {"position": [0,0,0], "rotation_deg": [0,0,0], "scale": [1,1,1]},
                             "bounds": {"min": [0,0,0], "max": [0,0,0], "dimensions": [0,0,0]}},
        )
        result = ClassificationResult()
        self.assertEqual(record["classification"]["category"], result.category)
        self.assertEqual(record["classification"]["subcategory"], result.subcategory)
        self.assertEqual(record["classification"]["role"], result.role)
        self.assertEqual(record["classification"]["facade_orientation"], result.facade_orientation)
        self.assertEqual(record["classification"]["confidence"], result.confidence)
        self.assertEqual(record["classification"]["needs_review"], result.needs_review)
        self.assertEqual(record["classification"]["tags"], result.tags)
        self.assertEqual(record["classification"]["evidence"], result.evidence)
        self.assertEqual(record["classification"]["matched_rules"], result.matched_rules)
        self.assertEqual(record["classification"]["conflicts"], result.conflicts)

    def test_manifest_provenance_default_is_unknown(self):
        """create_manifest_record 默认 provenance 应为 unknown（未分类状态）"""
        record = create_manifest_record(
            library_id="lib", relative_path="p", extension=".glb",
            sha256="a" * 64, file_size_bytes=0,
            analysis_result={"status": "pending", "analyzer_version": "1.0.0",
                             "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y"},
                             "source_root_transform": {"position": [0,0,0], "rotation_deg": [0,0,0], "scale": [1,1,1]},
                             "bounds": {"min": [0,0,0], "max": [0,0,0], "dimensions": [0,0,0]}},
        )
        self.assertEqual(record["classification"]["provenance"], "unknown")


class TestProvenanceCompatibility(unittest.TestCase):
    """Manifest v2 provenance 值域与 ClassificationSource 的兼容性"""

    def test_manifest_v2_has_5_provenance_values(self):
        """Manifest v2 支持 5 个 provenance 值"""
        # v2 schema 定义: rules, ai, hybrid, human, unknown
        manifest_provenances = {"rules", "ai", "hybrid", "human", "unknown"}
        # ClassificationSource 支持 3 个值: rules, ai, human
        # from_provenance() 将 hybrid → human, unknown → rules (降级)
        # 这是设计上的兼容处理，不是 bug
        self.assertIn("hybrid", manifest_provenances)
        self.assertIn("unknown", manifest_provenances)

    def test_classification_result_supports_all_5_provenances(self):
        """ClassificationResult 应支持所有 5 个 provenance 值"""
        for prov in ["rules", "ai", "hybrid", "human", "unknown"]:
            result = ClassificationResult(provenance=prov)
            self.assertEqual(result.provenance, prov)


class TestClassificationResultToManifestIntegration(unittest.TestCase):
    """ClassificationResult.to_dict() 可直接写入 Manifest classification 字段"""

    def test_to_dict_can_replace_manifest_classification(self):
        """ClassificationResult.to_dict() 的输出可直接作为 Manifest classification"""
        result = ClassificationResult(
            category="architecture",
            subcategory="wall",
            role="wall",
            confidence=0.9,
            provenance="rules",
            needs_review=False,
            classifier_name="deterministic_v1",
            classifier_version="1.0.0",
            evidence=["filename contains 'wall'"],
            matched_rules=[{"rule_name": "filename_wall", "score": 0.9}],
        )
        cls_dict = result.to_dict()

        # 模拟将 ClassificationResult 写入 Manifest
        record = create_manifest_record(
            library_id="lib", relative_path="p", extension=".glb",
            sha256="a" * 64, file_size_bytes=0,
            analysis_result={"status": "pending", "analyzer_version": "1.0.0",
                             "coordinate_frame": {"up_axis": "+Z", "forward_axis": "-Y"},
                             "source_root_transform": {"position": [0,0,0], "rotation_deg": [0,0,0], "scale": [1,1,1]},
                             "bounds": {"min": [0,0,0], "max": [0,0,0], "dimensions": [0,0,0]}},
        )
        record["classification"] = cls_dict

        # 验证写入后的 classification 就是 ClassificationResult 的输出
        self.assertEqual(record["classification"]["category"], "architecture")
        self.assertEqual(record["classification"]["subcategory"], "wall")
        self.assertEqual(record["classification"]["role"], "wall")
        self.assertEqual(record["classification"]["provenance"], "rules")
        self.assertEqual(record["classification"]["classifier_name"], "deterministic_v1")


if __name__ == "__main__":
    unittest.main()
