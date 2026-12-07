"""
Phase 3 Task 5 — Classification Source Tests

测试 ClassificationSource 枚举的所有功能。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from classifier.history.classification_source import ClassificationSource


class TestClassificationSource(unittest.TestCase):
    """ClassificationSource 枚举测试"""

    def test_enum_values(self):
        """枚举值正确"""
        self.assertEqual(ClassificationSource.RULES.value, "rules")
        self.assertEqual(ClassificationSource.AI.value, "ai")
        self.assertEqual(ClassificationSource.HUMAN.value, "human")

    def test_priority_order(self):
        """优先级顺序：human > ai > rules"""
        self.assertGreater(ClassificationSource.HUMAN.priority, ClassificationSource.AI.priority)
        self.assertGreater(ClassificationSource.AI.priority, ClassificationSource.RULES.priority)

    def test_from_provenance_rules(self):
        """from_provenance: rules"""
        self.assertEqual(ClassificationSource.from_provenance("rules"), ClassificationSource.RULES)

    def test_from_provenance_ai(self):
        """from_provenance: ai"""
        self.assertEqual(ClassificationSource.from_provenance("ai"), ClassificationSource.AI)

    def test_from_provenance_human(self):
        """from_provenance: human"""
        self.assertEqual(ClassificationSource.from_provenance("human"), ClassificationSource.HUMAN)

    def test_from_provenance_hybrid(self):
        """from_provenance: hybrid → rules（降级）"""
        self.assertEqual(ClassificationSource.from_provenance("hybrid"), ClassificationSource.RULES)

    def test_from_provenance_unknown(self):
        """from_provenance: unknown → rules（降级）"""
        self.assertEqual(ClassificationSource.from_provenance("unknown"), ClassificationSource.RULES)

    def test_from_provenance_invalid(self):
        """from_provenance: 无效值 → rules（默认降级）"""
        self.assertEqual(ClassificationSource.from_provenance("invalid"), ClassificationSource.RULES)

    def test_string_enum_compatibility(self):
        """str Enum 兼容性：可与字符串比较"""
        self.assertEqual(ClassificationSource.RULES, "rules")
        self.assertEqual(ClassificationSource.AI, "ai")
        self.assertEqual(ClassificationSource.HUMAN, "human")


if __name__ == "__main__":
    unittest.main()
