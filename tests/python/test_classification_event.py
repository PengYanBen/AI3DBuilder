"""
Phase 3 Task 5 — Classification Event Tests

测试 ClassificationEvent 的创建、类型映射和序列化。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from classifier.history.classification_event import ClassificationEvent, EventType
from classifier.history.classification_source import ClassificationSource
from classifier.history.classification_candidate import ClassificationCandidate
from classifier.history.classification_decision import ClassificationDecision, DecisionType


class TestEventType(unittest.TestCase):
    """EventType 枚举测试"""

    def test_enum_values(self):
        self.assertEqual(EventType.CANDIDATE_CREATED.value, "candidate_created")
        self.assertEqual(EventType.CANDIDATE_ACCEPTED.value, "candidate_accepted")
        self.assertEqual(EventType.CANDIDATE_REJECTED.value, "candidate_rejected")
        self.assertEqual(EventType.DECISION_OVERRIDDEN.value, "decision_overridden")
        self.assertEqual(EventType.DECISION_RESTORED.value, "decision_restored")


class TestEventCreation(unittest.TestCase):
    """Event 创建测试"""

    def test_create_basic(self):
        evt = ClassificationEvent(
            asset_key="key_abc",
            event_type=EventType.CANDIDATE_CREATED,
            source=ClassificationSource.RULES,
        )
        self.assertTrue(evt.event_id.startswith("evt_"))
        self.assertEqual(evt.event_type, EventType.CANDIDATE_CREATED)
        self.assertEqual(evt.source, ClassificationSource.RULES)
        self.assertEqual(evt.SCHEMA_VERSION, "1.0")

    def test_event_type_string_accepted(self):
        """event_type 接受字符串值"""
        evt = ClassificationEvent(
            asset_key="k",
            event_type="candidate_created",
            source="rules",
        )
        self.assertEqual(evt.event_type, EventType.CANDIDATE_CREATED)
        self.assertEqual(evt.source, ClassificationSource.RULES)


class TestEventFromCandidate(unittest.TestCase):
    """from_candidate 工厂方法测试"""

    def test_from_candidate_creates_created_event(self):
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.AI,
            category="building", subcategory="residential",
            confidence=0.9,
        )
        evt = ClassificationEvent.from_candidate(cand)
        self.assertEqual(evt.event_type, EventType.CANDIDATE_CREATED)
        self.assertEqual(evt.source, ClassificationSource.AI)
        self.assertEqual(evt.candidate_id, cand.candidate_id)
        self.assertEqual(evt.asset_key, cand.asset_key)
        self.assertEqual(evt.asset_id, cand.asset_id)
        self.assertIsNotNone(evt.resulting_classification)
        self.assertEqual(evt.resulting_classification["category"], "building")


class TestEventFromDecision(unittest.TestCase):
    """from_decision 工厂方法测试"""

    def test_from_accept_decision(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_123",
            decision_type=DecisionType.ACCEPT,
            resulting_classification={"category": "building"},
        )
        evt = ClassificationEvent.from_decision(
            dec, source=ClassificationSource.RULES, asset_id="asset_xyz",
        )
        self.assertEqual(evt.event_type, EventType.CANDIDATE_ACCEPTED)
        self.assertEqual(evt.decision_id, dec.decision_id)
        self.assertEqual(evt.candidate_id, dec.candidate_id)

    def test_from_reject_decision(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_123",
            decision_type=DecisionType.REJECT,
            resulting_classification={"category": "building"},
        )
        evt = ClassificationEvent.from_decision(
            dec, source=ClassificationSource.HUMAN,
        )
        self.assertEqual(evt.event_type, EventType.CANDIDATE_REJECTED)

    def test_from_override_decision(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_456",
            decision_type=DecisionType.OVERRIDE,
            resulting_classification={"category": "prop"},
        )
        evt = ClassificationEvent.from_decision(
            dec, source=ClassificationSource.HUMAN,
        )
        self.assertEqual(evt.event_type, EventType.DECISION_OVERRIDDEN)

    def test_from_restore_decision(self):
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id="cand_789",
            decision_type=DecisionType.RESTORE,
            resulting_classification={"category": "building"},
        )
        evt = ClassificationEvent.from_decision(
            dec, source=ClassificationSource.HUMAN,
        )
        self.assertEqual(evt.event_type, EventType.DECISION_RESTORED)


class TestEventSerialization(unittest.TestCase):
    """Event 序列化测试"""

    def test_to_dict_and_from_dict_roundtrip(self):
        evt = ClassificationEvent(
            asset_key="key_abc", asset_id="asset_xyz",
            event_type=EventType.CANDIDATE_ACCEPTED,
            source=ClassificationSource.AI,
            candidate_id="cand_123",
            decision_id="dec_456",
            previous_classification={"category": "unknown"},
            resulting_classification={"category": "building"},
            metadata={"reason": "auto"},
        )
        d = evt.to_dict()
        self.assertEqual(d["schema_version"], "1.0")
        evt2 = ClassificationEvent.from_dict(d)
        self.assertEqual(evt2.event_id, evt.event_id)
        self.assertEqual(evt2.event_type, evt.event_type)
        self.assertEqual(evt2.source, evt.source)
        self.assertEqual(evt2.candidate_id, evt.candidate_id)
        self.assertEqual(evt2.decision_id, evt.decision_id)


if __name__ == "__main__":
    unittest.main()
