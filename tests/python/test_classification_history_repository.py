"""
Phase 3 Task 5 — Classification History Repository Tests

测试 ClassificationHistoryRepository 的存储、检索、幂等和恢复功能。
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python", "classifier"))

from classifier.history.classification_history_repository import ClassificationHistoryRepository
from classifier.history.classification_source import ClassificationSource
from classifier.history.classification_candidate import ClassificationCandidate
from classifier.history.classification_decision import ClassificationDecision, DecisionType
from classifier.history.classification_event import EventType
from database import init_database, DatabaseConnection


class TestRepositoryCandidateOps(unittest.TestCase):
    """Candidate 操作测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.history_dir = os.path.join(self.tmpdir, "history")
        os.makedirs(self.history_dir)
        self.repo = ClassificationHistoryRepository(history_dir=self.history_dir)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_add_candidate_creates_event(self):
        """添加候选创建 CANDIDATE_CREATED 事件"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        evt = self.repo.add_candidate(cand)
        self.assertEqual(evt.event_type, EventType.CANDIDATE_CREATED)
        self.assertEqual(evt.candidate_id, cand.candidate_id)

    def test_add_candidate_idempotent(self):
        """重复添加相同候选是幂等的"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        evt1 = self.repo.add_candidate(cand)
        evt2 = self.repo.add_candidate(cand)
        self.assertEqual(evt1.event_id, evt2.event_id)

    def test_get_candidates(self):
        """获取候选列表"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        self.repo.add_candidate(cand)
        candidates = self.repo.get_candidates("key_abc")
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].category, "building")


class TestRepositoryDecisionOps(unittest.TestCase):
    """Decision 操作测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.history_dir = os.path.join(self.tmpdir, "history")
        os.makedirs(self.history_dir)
        self.repo = ClassificationHistoryRepository(history_dir=self.history_dir)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_add_decision_creates_event(self):
        """添加决策创建对应事件"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building", needs_review=False,
        )
        self.repo.add_candidate(cand)
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id=cand.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand.to_classification_result_dict(),
            actor_type="system",
        )
        evt = self.repo.add_decision(dec, source=ClassificationSource.RULES)
        self.assertEqual(evt.event_type, EventType.CANDIDATE_ACCEPTED)

    def test_add_decision_idempotent(self):
        """重复添加相同决策是幂等的"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        self.repo.add_candidate(cand)
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id=cand.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand.to_classification_result_dict(),
        )
        evt1 = self.repo.add_decision(dec, source=ClassificationSource.RULES)
        evt2 = self.repo.add_decision(dec, source=ClassificationSource.RULES)
        self.assertEqual(evt1.event_id, evt2.event_id)

    def test_get_decisions(self):
        """获取决策列表"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
        )
        self.repo.add_candidate(cand)
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id=cand.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand.to_classification_result_dict(),
        )
        self.repo.add_decision(dec, source=ClassificationSource.RULES)
        decisions = self.repo.get_decisions("key_abc")
        self.assertEqual(len(decisions), 1)


class TestRepositoryCurrentClassification(unittest.TestCase):
    """当前分类查询测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.history_dir = os.path.join(self.tmpdir, "history")
        os.makedirs(self.history_dir)
        self.repo = ClassificationHistoryRepository(history_dir=self.history_dir)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_no_history_returns_none(self):
        """无历史 → None"""
        result = self.repo.get_current_classification("key_none")
        self.assertIsNone(result)

    def test_accepted_candidate_becomes_current(self):
        """被 accept 的候选成为当前分类"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building", subcategory="residential",
            confidence=0.8, needs_review=False,
        )
        self.repo.add_candidate(cand)
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id=cand.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand.to_classification_result_dict(),
            actor_type="system",
        )
        self.repo.add_decision(dec, source=ClassificationSource.RULES)
        current = self.repo.get_current_classification("key_abc")
        self.assertIsNotNone(current)
        self.assertEqual(current["category"], "building")

    def test_rejected_candidate_not_current(self):
        """被 reject 的候选不是当前分类"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        self.repo.add_candidate(cand)
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id=cand.candidate_id,
            decision_type=DecisionType.REJECT,
            previous_classification=None,
            resulting_classification=cand.to_classification_result_dict(),
            actor_type="human",
        )
        self.repo.add_decision(dec, source=ClassificationSource.HUMAN)
        current = self.repo.get_current_classification("key_abc")
        self.assertIsNone(current)


class TestRepositoryWithSQLite(unittest.TestCase):
    """SQLite 索引同步测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.history_dir = os.path.join(self.tmpdir, "history")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.history_dir)
        init_database(self.db_path)
        self.repo = ClassificationHistoryRepository(
            history_dir=self.history_dir, db_path=self.db_path,
        )

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_candidate_synced_to_sqlite(self):
        """候选同步到 SQLite"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.AI,
            category="building", subcategory="residential",
            confidence=0.9, needs_review=False,
        )
        self.repo.add_candidate(cand)
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            row = c.execute(
                "SELECT * FROM classification_candidates WHERE candidate_id = ?",
                (cand.candidate_id,)
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["category"], "building")
            self.assertEqual(row["source"], "ai")

    def test_decision_synced_to_sqlite(self):
        """决策同步到 SQLite"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        self.repo.add_candidate(cand)
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id=cand.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand.to_classification_result_dict(),
        )
        self.repo.add_decision(dec, source=ClassificationSource.RULES)
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            row = c.execute(
                "SELECT * FROM classification_decisions WHERE decision_id = ?",
                (dec.decision_id,)
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["decision_type"], "accept")

    def test_event_synced_to_sqlite(self):
        """事件同步到 SQLite"""
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.RULES,
            category="building",
        )
        evt = self.repo.add_candidate(cand)
        conn = DatabaseConnection(self.db_path)
        with conn as c:
            row = c.execute(
                "SELECT * FROM classification_events WHERE event_id = ?",
                (evt.event_id,)
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["event_type"], "candidate_created")


class TestRepositoryReconcile(unittest.TestCase):
    """Reconcile 恢复测试"""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.history_dir = os.path.join(self.tmpdir, "history")
        self.db_path = os.path.join(self.tmpdir, "test.db")
        os.makedirs(self.history_dir)
        init_database(self.db_path)
        self.repo = ClassificationHistoryRepository(
            history_dir=self.history_dir, db_path=self.db_path,
        )

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_reconcile_rebuilds_sqlite_from_json(self):
        """reconcile 从 JSON 重建 SQLite 索引"""
        # 写入数据
        cand = ClassificationCandidate(
            asset_key="key_abc", asset_id="asset_xyz",
            source=ClassificationSource.AI,
            category="building", confidence=0.9,
        )
        self.repo.add_candidate(cand)
        dec = ClassificationDecision(
            asset_key="key_abc", candidate_id=cand.candidate_id,
            decision_type=DecisionType.ACCEPT,
            resulting_classification=cand.to_classification_result_dict(),
        )
        self.repo.add_decision(dec, source=ClassificationSource.AI)

        # 创建新 DB 并 reconcile
        db_path2 = os.path.join(self.tmpdir, "test2.db")
        init_database(db_path2)
        repo2 = ClassificationHistoryRepository(
            history_dir=self.history_dir, db_path=db_path2,
        )
        result = repo2.reconcile()
        self.assertEqual(result["synced"], 1)
        self.assertEqual(result["failed"], 0)

        # 验证 SQLite 数据
        conn = DatabaseConnection(db_path2)
        with conn as c:
            self.assertEqual(
                c.execute("SELECT COUNT(*) as cnt FROM classification_candidates").fetchone()["cnt"],
                1,
            )
            self.assertEqual(
                c.execute("SELECT COUNT(*) as cnt FROM classification_decisions").fetchone()["cnt"],
                1,
            )
            self.assertEqual(
                c.execute("SELECT COUNT(*) as cnt FROM classification_events").fetchone()["cnt"],
                2,
            )


if __name__ == "__main__":
    unittest.main()
