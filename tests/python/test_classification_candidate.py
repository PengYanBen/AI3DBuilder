"""
Phase 3 Task 5 — Classification Candidate Tests

测试 ClassificationCandidate 的创建、转换、序列化和幂等性。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from classifier.history.classification_candidate import ClassificationCandidate
from classifier.history.classification_source import ClassificationSource


class TestCandidateCreation(unittest.TestCase):
    """Candidate 创建测试"""

    def test_create_basic(self):
        """基本创建"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building", subcategory="residential",
        )
        self.assertTrue(cand.candidate_id.startswith("cand_"))
        self.assertEqual(cand.category, "building")
        self.assertEqual(cand.source, ClassificationSource.RULES)

    def test_create_with_all_fields(self):
        """完整字段创建"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.AI,
            category="prop", subcategory="furniture",
            role="static", facade_orientation="north",
            confidence=0.92, tags=["urban", "modern"],
            needs_review=False,
            evidence=["evidence1", "evidence2"],
            matched_rules=[{"rule": "test", "score": 0.9}],
            conflicts=[{"conflict": "test"}],
            provider_name="openai", model_name="gpt-4",
            model_version="=2024-01",
            classifier_name="AIClassifier",
            classifier_version="1.0",
            taxonomy_version="1.0",
            input_fingerprint="fp_abc",
            metadata={"key": "value"},
        )
        self.assertEqual(cand.role, "static")
        self.assertEqual(cand.confidence, 0.92)
        self.assertEqual(cand.provider_name, "openai")
        self.assertFalse(cand.needs_review)

    def test_confidence_clamped(self):
        """confidence 被 clamp 到 [0.0, 1.0]"""
        cand_high = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
            confidence=1.5,
        )
        self.assertEqual(cand_high.confidence, 1.0)

        cand_low = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
            confidence=-0.5,
        )
        self.assertEqual(cand_low.confidence, 0.0)

    def test_default_values(self):
        """默认值正确"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
        )
        self.assertEqual(cand.category, "other")
        self.assertEqual(cand.subcategory, "unknown")
        self.assertEqual(cand.role, "none")
        self.assertEqual(cand.facade_orientation, "unknown")
        self.assertEqual(cand.confidence, 0.0)
        self.assertEqual(cand.tags, [])
        self.assertTrue(cand.needs_review)
        self.assertEqual(cand.evidence, [])
        self.assertEqual(cand.matched_rules, [])
        self.assertEqual(cand.conflicts, [])
        self.assertEqual(cand.taxonomy_version, "1.0")
        self.assertEqual(cand.metadata, {})

    def test_source_string_accepted(self):
        """source 接受字符串值"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source="ai",
        )
        self.assertEqual(cand.source, ClassificationSource.AI)


class TestCandidateSerialization(unittest.TestCase):
    """Candidate 序列化测试"""

    def test_to_dict_and_from_dict_roundtrip(self):
        """to_dict → from_dict 往返一致"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.AI,
            category="building", subcategory="residential",
            role="static", confidence=0.85,
            tags=["urban"], needs_review=False,
            provider_name="openai", model_name="gpt-4",
        )
        d = cand.to_dict()
        cand2 = ClassificationCandidate.from_dict(d)
        self.assertEqual(cand2.candidate_id, cand.candidate_id)
        self.assertEqual(cand2.category, cand.category)
        self.assertEqual(cand2.source, cand.source)
        self.assertEqual(cand2.confidence, cand.confidence)
        self.assertEqual(cand2.provider_name, cand.provider_name)

    def test_to_classification_result_dict(self):
        """to_classification_result_dict 输出 ClassificationResult 兼容格式"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.HUMAN,
            category="prop", subcategory="furniture",
            confidence=1.0, needs_review=False,
        )
        result_dict = cand.to_classification_result_dict()
        self.assertEqual(result_dict["provenance"], "human")
        self.assertEqual(result_dict["category"], "prop")
        self.assertEqual(result_dict["subcategory"], "furniture")
        self.assertFalse(result_dict["needs_review"])


class TestCandidateFromResult(unittest.TestCase):
    """from_classification_result 转换测试"""

    def test_from_rules_result(self):
        """从 rules provenance 创建 → source=RULES"""
        result_dict = {
            "category": "building", "subcategory": "residential",
            "provenance": "rules", "confidence": 0.8,
            "needs_review": False,
            "matched_rules": [{"rule": "test"}],
            "evidence": [], "conflicts": [],
            "classifier_name": "DeterministicClassifier",
            "classifier_version": "1.0",
            "role": "static", "tags": [],
            "facade_orientation": "unknown",
        }
        cand = ClassificationCandidate.from_classification_result(
            result_dict, asset_key="key_test", asset_id="asset_test",
        )
        self.assertEqual(cand.source, ClassificationSource.RULES)
        self.assertEqual(cand.category, "building")

    def test_from_ai_result_with_provider(self):
        """从 ai provenance 创建 → source=AI，带 provider 信息"""
        result_dict = {
            "category": "prop", "subcategory": "furniture",
            "provenance": "ai", "confidence": 0.92,
            "needs_review": False,
            "matched_rules": [], "evidence": ["test"],
            "conflicts": [], "classifier_name": "openai",
            "classifier_version": "gpt-4",
            "role": "+static", "tags": ["modern"],
            "facade_orientation": "north",
        }
        cand = ClassificationCandidate.from_classification_result(
            result_dict, asset_key="key_test", asset_id="asset_test",
            provider_name="openai", model_name="gpt-4-vision",
            model_version="2024-01",
        )
        self.assertEqual(cand.source, ClassificationSource.AI)
        self.assertEqual(cand.provider_name, "openai")
        self.assertEqual(cand.model_name, "gpt-4-vision")

    def test_from_human_result(self):
        """从 human provenance 创建 → source=HUMAN"""
        result_dict = {
            "category": "building", "subcategory": "commercial",
            "provenance": "human", "confidence": 1.0,
            "needs_review": False,
            "matched_rules": [], "evidence": [],
            "conflicts": [], "classifier_name": "",
            "classifier_version": "",
            "role": "static", "tags": [],
            "facade_orientation": "unknown",
        }
        cand = ClassificationCandidate.from_classification_result(
            result_dict, asset_key="key_test", asset_id="asset_test",
        )
        self.assertEqual(cand.source, ClassificationSource.HUMAN)


class TestCandidateDeterminism(unittest.TestCase):
    """Candidate 确定性测试"""

    def test_same_input_same_id(self):
        """相同输入 → 相同 candidate_id"""
        cand1 = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building", subcategory="residential",
            confidence=0.8, classifier_name="DC",
            classifier_version="1.0", input_fingerprint="fp1",
        )
        cand2 = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building", subcategory="residential",
            confidence=0.8, classifier_name="DC",
            classifier_version="1.0", input_fingerprint="fp1",
        )
        self.assertEqual(cand1.candidate_id, cand2.candidate_id)

    def test_different_input_different_id(self):
        """不同输入 → 不同 candidate_id"""
        cand1 = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        cand2 = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="prop",
        )
        self.assertNotEqual(cand1.candidate_id, cand2.candidate_id)


if __name__ == "__main__":
    unittest.main()
