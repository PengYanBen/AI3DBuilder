"""
Phase 3 Task 5 — Classification Decision Tests

测试 ClassificationDecision 的创建、序列化和决策类型。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from classifier.history.classification_decision import ClassificationDecision, DecisionType


class TestDecisionType(unittest.TestCase):
    """DecisionType 枚举测试"""

    def test_enum_values(self):
        self.assertEqual(DecisionType.ACCEPT.value, "accept")
        self.assertEqual(DecisionType.REJECT.value, "reject")
        self.assertEqual(DecisionType.OVERRIDE.value, "override")
        self.assertEqual(DecisionType.RESTORE.value, "restore")


class TestDecisionCreation(unittest.TestCase):
    """Decision 创建测试"""

    def test_create_accept(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_123",
            decision_type=DecisionType.ACCEPT,
            resulting_classification={"category": "building"},
        )
        self.assertTrue(dec.decision_id.startswith("dec_"))
        self.assertEqual(dec.decision_type, DecisionType.ACCEPT)
        self.assertEqual(dec.actor_type, "system")

    def test_create_reject(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_123",
            decision_type=DecisionType.REJECT,
            previous_classification={"category": "building"},
            resulting_classification={"category": "building"},
            reason="Incorrect classification",
            actor_type="human",
        )
        self.assertEqual(dec.decision_type, DecisionType.REJECT)
        self.assertEqual(dec.actor_type, "human")
        self.assertEqual(dec.reason, "Incorrect classification")

    def test_create_override(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_456",
            decision_type=DecisionType.OVERRIDE,
            previous_classification={"category": "building"},
            resulting_classification={"category": "prop"},
        )
        self.assertEqual(dec.decision_type, DecisionType.OVERRIDE)

    def test_create_restore(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_789",
            decision_type=DecisionType.RESTORE,
            resulting_classification={"category": "building"},
        )
        self.assertEqual(dec.decision_type, DecisionType.RESTORE)

    def test_decision_type_string_accepted(self):
        """decision_type 接受字符串值"""
        dec = ClassificationDecision(
            asset_key="k", candidate_id="c",
            decision_type="accept",
        )
        self.assertEqual(dec.decision_type, DecisionType.ACCEPT)


class TestDecisionSerialization(unittest.TestCase):
    """Decision 序列化测试"""

    def test_to_dict_and_from_dict_roundtrip(self):
        dec = ClassificationDecision(
            asset_key="?key_abc", candidate_id="cand_123",
            decision_type=DecisionType.OVERRIDE,
            previous_classification={"category": "building"},
            resulting_classification={"category": "prop"},
            reason="Human override",
            actor_type="human",
            metadata={"source": "ui"},
        )
        d = dec.to_dict()
        dec2 = ClassificationDecision.from_dict(d)
        self.assertEqual(dec2.decision_id, dec.decision_id)
        self.assertEqual(dec2.decision_type, dec.decision_type)
        self.assertEqual(dec2.reason, dec.reason)
        self.assertEqual(dec2.actor_type, dec.actor_type)
        self.assertEqual(dec2.previous_classification, dec.previous_classification)
        self.assertEqual(dec2.resulting_classification, dec.resulting_classification)


if __name__ == "__main__":
    unittest.main()
