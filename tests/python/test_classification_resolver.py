"""
Phase 3 Task 5 — Classification Resolver Tests

测试 ClassificationResolver 的优先级规则、保护机制和决策解析。
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from classifier.history.classification_resolver import ClassificationResolver
from classifier.history.classification_source import ClassificationSource
from classifier.history.classification_candidate import ClassificationCandidate
from classifier.history.classification_decision import ClassificationDecision, DecisionType


class TestResolverBasic(unittest.TestCase):
    """基本解析测试"""

    def setUp(self):
        self.resolver = ClassificationResolver()

    def test_no_decisions_returns_none(self):
        """无决策 → None"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
        )
        result = self.resolver.resolve([cand], [])
        self.assertIsNone(result)

    def test_no_candidates_no_decisions_returns_none(self):
        """无候选无决策 → None"""
        result = self.resolver.resolve([], [])
        self.assertIsNone(result)

    def test_accept_rule_candidate(self):
        """accept rule 候选 → 成为正式分类"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
            category="building", subcategory="residential",
            confidence=0.8, needs_review=False,
        )
        dec = ClassificationDecision(
            asset_key="k", candidate_id=cand.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand.to_classification_result_dict(),
            actor_type="system",
        )
        result = self.resolver.resolve([cand], [dec])
        self.assertIsNotNone(result)
        self.assertEqual(result["category"], "building")
        self.assertEqual(result["provenance"], "rules")


class TestHumanOverrideProtection(unittest.TestCase):
    """人工分类保护测试"""

    def setUp(self):
        self.resolver = ClassificationResolver()

    def test_system_cannot_override_human(self):
        """系统不能自动覆盖人工分类"""
        dec_human = ClassificationDecision(
            asset_key="k", candidate_id="cand_human",
            decision_type=DecisionType.ACCEPT,
            resulting_classification={"category": "building", "provenance": "human"},
            actor_type="human",
        )
        dec_ai = ClassificationDecision(
            asset_key="k", candidate_id="cand_ai",
            decision_type=DecisionType.ACCEPT,
            resulting_classification={"category": "prop", "provenance": "ai"},
            actor_type="system",
        )
        result = self.resolver.resolve([], [dec_human, dec_ai])
        self.assertEqual(result["category"], "building")

    def test_human_can_override_human(self):
        """人工可以覆盖人工分类"""
        dec_human1 = ClassificationDecision(
            asset_key="k", candidate_id="cand_h1",
            decision_type=DecisionType.ACCEPT,
            resulting_classification={"category": "building", "provenance": "human"},
            actor_type="human",
        )
        dec_human2 = ClassificationDecision(
            asset_key="k", candidate_id="cand_h2",
            decision_type=DecisionType.OVERRIDE,
            previous_classification={"category": "building", "provenance": "human"},
            resulting_classification={"category": "prop", "provenance": "human"},
            actor_type="human",
        )
        result = self.resolver.resolve([], [dec_human1, dec_human2])
        self.assertEqual(result["category"], "prop")

    def test_human_override_rule(self):
        """人工 override 替换规则分类"""
        dec_rule = ClassificationDecision(
            asset_key="k", candidate_id="cand_r",
            decision_type=DecisionType.ACCEPT,
            resulting_classification={"category": "building", "provenance": "rules"},
            actor_type="system",
        )
        dec_human = ClassificationDecision(
            asset_key="k", candidate_id="cand_h",
            decision_type=DecisionType.OVERRIDE,
            previous_classification={"category": "building", "provenance": "rules"},
            resulting_classification={"category": "prop", "provenance": "human"},
            actor_type="human",
        )
        result = self.resolver.resolve([], [dec_rule, dec_human])
        self.assertEqual(result["category"], "prop")


class TestRejectBehavior(unittest.TestCase):
    """Reject 行为测试"""

    def setUp(self):
        self.resolver = ClassificationResolver()

    def test_reject_prevents_current(self):
        """reject 阻止候选成为当前分类"""
        cand = ClassificationCandidate(
            asset_key="*k", asset_id="a", source=ClassificationSource.RULES,
            category="building",
        )
        dec_reject = ClassificationDecision(
            asset_key="k", candidate_id=cand.candidate_id,
            decision_type=DecisionType.REJECT,
            previous_classification=None,
            resulting_classification=cand.to_classification_result_dict(),
            actor_type="human",
        )
        result = self.resolver.resolve([cand], [dec_reject])
        self.assertIsNone(result)

    def test_reject_different_candidate_preserves_current(self):
        """reject 不同候选不影响当前分类"""
        cand_rule = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
            category="building", needs_review=False,
        )
        cand_ai = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.AI,
            category="prop",
        )
        dec_accept = ClassificationDecision(
            asset_key="k", candidate_id=cand_rule.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand_rule.to_classification_result_dict(),
            actor_type="system",
        )
        dec_reject = ClassificationDecision(
            asset_key="k", candidate_id=cand_ai.candidate_id,
            decision_type=DecisionType.REJECT,
            previous_classification=cand_rule.to_classification_result_dict(),
            resulting_classification=cand_ai.to_classification_result_dict(),
            actor_type="human",
        )
        result = self.resolver.resolve([cand_rule, cand_ai], [dec_accept, dec_reject])
        self.assertIsNotNone(result)
        self.assertEqual(result["category"], "building")


class TestRestoreBehavior(unittest.TestCase):
    """Restore 行为测试"""

    def setUp(self):
        self.resolver = ClassificationResolver()

    def test_restore_brings_back_classification(self):
        """restore 恢复之前的分类"""
        dec_accept = ClassificationDecision(
            asset_key="k", candidate_id="c1",
            decision_type=DecisionType.ACCEPT,
            resulting_classification={"category": "building", "provenance": "rules"},
            actor_type="system",
        )
        dec_override = ClassificationDecision(
            asset_key="k", candidate_id="c2",
            decision_type=DecisionType.OVERRIDE,
            previous_classification={"category": "building", "provenance": "rules"},
            resulting_classification={"category": "prop", "provenance": "human"},
            actor_type="human",
        )
        dec_restore = ClassificationDecision(
            asset_key="k", candidate_id="c1",
            decision_type=DecisionType.RESTORE,
            resulting_classification={"category": "building", "provenance": "rules"},
            actor_type="human",
        )
        result = self.resolver.resolve([], [dec_accept, dec_override, dec_restore])
        self.assertEqual(result["category"], "building")


class TestCanAutoAccept(unittest.TestCase):
    """can_auto_accept 测试"""

    def setUp(self):
        self.resolver = ClassificationResolver()

    def test_human_candidate_always_auto_acceptable(self):
        """human 候选总是可以自动 accept"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.HUMAN,
            needs_review=True,
        )
        self.assertTrue(self.resolver.can_auto_accept(cand, None))

    def test_ai_candidate_cannot_override_human(self):
        """AI 候选不能自动覆盖 human 分类"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.AI,
            needs_review=False,
        )
        self: self.assertFalse(
            self.resolver.can_auto_accept(cand, ClassificationSource.HUMAN)
        )

    def test_needs_review_blocks_auto_accept(self):
        """needs_review=True 阻止自动 accept"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
            needs_review=True,
        )
        self.assertFalse(self.resolver.can_auto_accept(cand, None))

    def test_low_confidence_auto_acceptable(self):
        """needs_review=False 的 rule 候8and 可以自动 accept"""
        cand = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
            needs_review=False,
        )
        self.assertTrue(self.resolver.can_auto_accept(cand, None))


class TestGetPendingCandidates(unittest.TestCase):
    """get_pending_candidates 测试"""

    def setUp(self):
        self.resolver = ClassificationResolver()

    def test_pending_candidates(self):
        """待决策候选正确识别"""
        cand1 = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.RULES,
        )
        cand2 = ClassificationCandidate(
            asset_key="k", asset_id="a", source=ClassificationSource.AI,
        )
        dec = ClassificationDecision(
            asset_key="k", candidate_id=cand2.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand2.to_classification_result_dict(),
        )
        pending = self.resolver.get_pending_candidates([cand1, cand2], [dec])
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].candidate_id, cand1.candidate_id)


if __name__ == "__main__":
    unittest.main()
