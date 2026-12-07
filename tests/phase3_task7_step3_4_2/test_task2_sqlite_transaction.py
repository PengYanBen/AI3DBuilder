"""
Task 2 测试：Partial SQLite Write Failures — 事务性写入验证

测试类别：FAULT_INJECTION

测试内容：
1. Candidate + Event 在同一事务中（正常情况两者都有）
2. Decision + Event 在同一事务中（正常情况两者都有）
3. Candidate INSERT 成功但 Event INSERT 失败 → SQLite 无残留（事务回滚）
4. Decision INSERT 成功但 Event INSERT 失败 → SQLite 无残留（事务回滚）
5. JSON 回滚失败抛出 ClassificationHistoryRecoveryError（包含原始错误和恢复错误）
6. SQLite 失败后 JSON 和三张 SQLite 表一致

重要：故障注入不是用无效 db_path 让第一个操作就失败，
      而是注入到第二个操作（Event INSERT），验证事务回滚。

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2/test_task2_sqlite_transaction.py -v
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
TOOLS_PYTHON = os.path.join(PROJECT_ROOT, "tools", "python")
CLASSIFIER_DIR = os.path.join(TOOLS_PYTHON, "classifier")
for p in [TOOLS_PYTHON, CLASSIFIER_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

from classifier.history import (
    ClassificationHistoryRepository,
    ClassificationCandidate,
    ClassificationDecision,
    ClassificationSource,
    DecisionType,
    ClassificationHistoryError,
)
from classifier.history.classification_history_repository import (
    ClassificationHistoryRecoveryError,
)


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="task2_test_")
    history_dir = os.path.join(tmp_dir, "classification_history")
    db_path = os.path.join(tmp_dir, "asset_index.db")
    os.makedirs(history_dir, exist_ok=True)
    from database import init_database
    init_database(db_path)
    return tmp_dir, history_dir, db_path


def cleanup_test_env(tmp_dir):
    shutil.rmtree(tmp_dir, ignore_errors=True)


def query_sqlite(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(sql, params)
        return cursor.fetchall()
    finally:
        conn.close()


def _make_candidate(asset_key, asset_id, created_at="2026-01-01T00:00:00Z"):
    return ClassificationCandidate(
        asset_key=asset_key,
        asset_id=asset_id,
        source=ClassificationSource.HUMAN,
        category="architecture",
        subcategory="wall",
        role="structural_wall_segment",
        confidence=1.0,
        classifier_name="human",
        classifier_version="1.0.0",
        taxonomy_version="1.0",
        created_at=created_at,
    )


def _make_decision(asset_key, candidate_id, created_at="2026-01-01T00:01:00Z"):
    return ClassificationDecision(
        asset_key=asset_key,
        candidate_id=candidate_id,
        decision_type=DecisionType.OVERRIDE,
        previous_classification=None,
        resulting_classification={"category": "architecture"},
        reason="Human override",
        created_at=created_at,
        actor_type="human",
    )


def test_candidate_and_event_atomic_success():
    """测试1：Candidate + Event 在同一事务中正常写入"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_1"

        c = _make_candidate(asset_key, "id_1")
        event = repo.add_candidate(c)

        # 验证 SQLite 中 candidate 和 event 都存在
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE candidate_id = ?",
            (c.candidate_id,),
        )
        assert len(cand_rows) == 1, "SQLite 中应有 candidate 记录"

        evt_rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE candidate_id = ?",
            (c.candidate_id,),
        )
        assert len(evt_rows) == 1, "SQLite 中应有 event 记录"

        print("✅ 测试1通过：Candidate + Event 原子写入成功")
    finally:
        cleanup_test_env(tmp_dir)


def test_decision_and_event_atomic_success():
    """测试2：Decision + Event 在同一事务中正常写入"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_2"

        c = _make_candidate(asset_key, "id_2")
        repo.add_candidate(c)
        d = _make_decision(asset_key, c.candidate_id)
        repo.add_decision(d, source=ClassificationSource.HUMAN, asset_id="id_2")

        # 验证 SQLite 中 decision 和 event 都存在
        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE decision_id = ?",
            (d.decision_id,),
        )
        assert len(dec_rows) == 1, "SQLite 中应有 decision 记录"

        evt_rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE decision_id = ?",
            (d.decision_id,),
        )
        assert len(evt_rows) == 1, "SQLite 中应有 decision event 记录"

        print("✅ 测试2通过：Decision + Event 原子写入成功")
    finally:
        cleanup_test_env(tmp_dir)


def test_candidate_event_partial_failure_no_residue():
    """
    测试3：Candidate INSERT 成功但 Event INSERT 失败 → SQLite 无残留

    使用 SQLite trigger 让 Event INSERT 失败，不替换生产事务方法。
    Candidate + Event 在同一事务中，trigger 触发后整个事务回滚。
    """
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_3"

        c = _make_candidate(asset_key, "id_3")

        # 创建 SQLite trigger：让 classification_events 的 INSERT 失败
        conn = sqlite3.connect(db_path)
        conn.execute("""
            CREATE TRIGGER fail_event_insert
            BEFORE INSERT ON classification_events
            BEGIN
                SELECT RAISE(ABORT, 'Simulated event INSERT failure');
            END;
        """)
        conn.commit()
        conn.close()

        # 执行 add_candidate，应抛出 ClassificationHistoryError
        exception_raised = False
        try:
            repo.add_candidate(c)
        except ClassificationHistoryError:
            exception_raised = True

        assert exception_raised, "Event INSERT 失败时应抛出 ClassificationHistoryError"

        # 验证 SQLite 中没有 candidate 残留（事务回滚）
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 0, \
            f"SQLite 中不应有 candidate 残留（事务回滚），实际 {len(cand_rows)}"

        # 验证 SQLite 中没有 event 残留
        evt_rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(evt_rows) == 0, \
            f"SQLite 中不应有 event 残留，实际 {len(evt_rows)}"

        # 验证 JSON 中也没有 candidate 和 event（JSON 回滚）
        history = repo._load_history(asset_key)
        json_cand_ids = [c["candidate_id"] for c in history.get("candidates", [])]
        assert c.candidate_id not in json_cand_ids, \
            "JSON 中不应有回滚后的 candidate"

        json_evt_ids = [e.get("candidate_id") for e in history.get("events", [])]
        assert c.candidate_id not in json_evt_ids, \
            "JSON 中不应有回滚后的 event"

        print("✅ 测试3通过：SQLite trigger 让 Event INSERT 失败 → 事务回滚")
    finally:
        cleanup_test_env(tmp_dir)


def test_decision_event_partial_failure_no_residue():
    """
    测试4：Decision INSERT 成功但 Event INSERT 失败 → SQLite 无残留

    使用 SQLite trigger 让 Event INSERT 失败，不替换生产事务方法。
    Decision + Event 在同一事务中，trigger 触发后整个事务回滚。
    """
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_4"

        # 先正常添加 candidate
        c = _make_candidate(asset_key, "id_4")
        repo.add_candidate(c)

        d = _make_decision(asset_key, c.candidate_id)

        # 创建 SQLite trigger：让 classification_events 的 INSERT 失败
        conn = sqlite3.connect(db_path)
        conn.execute("""
            CREATE TRIGGER fail_event_insert
            BEFORE INSERT ON classification_events
            BEGIN
                SELECT RAISE(ABORT, 'Simulated event INSERT failure');
            END;
        """)
        conn.commit()
        conn.close()

        exception_raised = False
        try:
            repo.add_decision(d, source=ClassificationSource.HUMAN, asset_id="id_4")
        except ClassificationHistoryError:
            exception_raised = True

        assert exception_raised, "Event INSERT 失败时应抛出 ClassificationHistoryError"

        # 验证 SQLite 中没有 decision 残留（事务回滚）
        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 0, \
            f"SQLite 中不应有 decision 残留（事务回滚），实际 {len(dec_rows)}"

        # 验证 SQLite 中没有 decision event 残留
        evt_rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE decision_id = ?",
            (d.decision_id,),
        )
        assert len(evt_rows) == 0, \
            f"SQLite 中不应有 decision event 残留，实际 {len(evt_rows)}"

        # 验证 JSON 中也没有 decision 和 event（JSON 回滚）
        history = repo._load_history(asset_key)
        json_dec_ids = [d["decision_id"] for d in history.get("decisions", [])]
        assert d.decision_id not in json_dec_ids, \
            "JSON 中不应有回滚后的 decision"

        # candidate 应仍然存在
        json_cand_ids = [c["candidate_id"] for c in history.get("candidates", [])]
        assert c.candidate_id in json_cand_ids, \
            "JSON 中应保留 candidate（只回滚 decision）"

        print("✅ 测试4通过：SQLite trigger 让 Event INSERT 失败 → 事务回滚")
    finally:
        cleanup_test_env(tmp_dir)


def test_json_rollback_failure_raises_recovery_error():
    """
    测试5：JSON 回滚失败时抛出 ClassificationHistoryRecoveryError

    故障注入：先让 SQLite 写入失败，然后让 JSON 回滚也失败，
    验证抛出 ClassificationHistoryRecoveryError 且包含两个错误。
    """
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_5"

        c = _make_candidate(asset_key, "id_5")

        # 故障注入1：让 SQLite 写入失败
        repo._upsert_candidate_and_event_to_db = MagicMock(
            side_effect=sqlite3.OperationalError("SQLite write failure")
        )

        # 故障注入2：让 JSON 回滚也失败
        original_rollback = repo._rollback_candidate_from_json
        repo._rollback_candidate_from_json = MagicMock(
            side_effect=IOError("JSON rollback failure")
        )

        # 执行 add_candidate，应抛出 ClassificationHistoryRecoveryError
        recovery_error_raised = False
        try:
            repo.add_candidate(c)
        except ClassificationHistoryRecoveryError as e:
            recovery_error_raised = True
            # 验证异常包含原始错误
            assert isinstance(e.original_error, sqlite3.OperationalError), \
                f"original_error 应为 sqlite3.OperationalError，实际 {type(e.original_error)}"
            # 验证异常包含恢复错误
            assert isinstance(e.recovery_error, IOError), \
                f"recovery_error 应为 IOError，实际 {type(e.recovery_error)}"
            # 验证错误消息包含两个错误的信息
            assert "SQLite write failure" in str(e), \
                f"错误消息应包含 SQLite 错误信息，实际: {e}"
            assert "JSON rollback failure" in str(e), \
                f"错误消息应包含回滚错误信息，实际: {e}"

        assert recovery_error_raised, \
            "JSON 回滚失败时应抛出 ClassificationHistoryRecoveryError"

        print("✅ 测试5通过：JSON 回滚失败抛出 ClassificationHistoryRecoveryError")
    finally:
        cleanup_test_env(tmp_dir)


def test_decision_json_rollback_failure_raises_recovery_error():
    """测试6：Decision 的 JSON 回滚失败时抛出 ClassificationHistoryRecoveryError"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_6"

        # 先正常添加 candidate
        c = _make_candidate(asset_key, "id_6")
        repo.add_candidate(c)

        d = _make_decision(asset_key, c.candidate_id)

        # 故障注入1：让 SQLite 写入失败
        repo._upsert_decision_and_event_to_db = MagicMock(
            side_effect=sqlite3.OperationalError("SQLite write failure")
        )

        # 故障注入2：让 JSON 回滚也失败
        repo._rollback_decision_from_json = MagicMock(
            side_effect=IOError("JSON rollback failure")
        )

        recovery_error_raised = False
        try:
            repo.add_decision(d, source=ClassificationSource.HUMAN, asset_id="id_6")
        except ClassificationHistoryRecoveryError as e:
            recovery_error_raised = True
            assert isinstance(e.original_error, sqlite3.OperationalError)
            assert isinstance(e.recovery_error, IOError)
            assert "SQLite write failure" in str(e)
            assert "JSON rollback failure" in str(e)

        assert recovery_error_raised, \
            "Decision JSON 回滚失败时应抛出 ClassificationHistoryRecoveryError"

        print("✅ 测试6通过：Decision JSON 回滚失败抛出 ClassificationHistoryRecoveryError")
    finally:
        cleanup_test_env(tmp_dir)


def test_sqlite_failure_all_three_tables_consistent():
    """
    测试7：SQLite 失败后 JSON 和三张 SQLite 表一致

    验证：当 add_candidate 的 SQLite 写入失败后，
    candidates、decisions、events 三张 SQLite 表都不应有残留记录。
    """
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_7"

        # 先正常添加一个 candidate
        c1 = _make_candidate(asset_key, "id_7", "2026-01-01T00:00:00Z")
        repo.add_candidate(c1)

        # 然后尝试添加第二个 candidate，但 SQLite 失败
        c2 = _make_candidate(asset_key, "id_7", "2026-01-01T00:01:00Z")

        # 故障注入：让 SQLite 写入失败
        repo._upsert_candidate_and_event_to_db = MagicMock(
            side_effect=sqlite3.OperationalError("SQLite failure")
        )

        try:
            repo.add_candidate(c2)
        except ClassificationHistoryError:
            pass

        # 恢复有效方法
        repo._upsert_candidate_and_event_to_db = \
            ClassificationHistoryRepository._upsert_candidate_and_event_to_db.__get__(
                repo, ClassificationHistoryRepository
            )

        # 验证 JSON 中只有 c1
        history = repo._load_history(asset_key)
        json_cand_ids = {c["candidate_id"] for c in history.get("candidates", [])}
        assert json_cand_ids == {c1.candidate_id}, \
            f"JSON 中应只有 c1，实际 {json_cand_ids}"

        # 验证 SQLite candidates 表只有 c1
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        sqlite_cand_ids = {row[0] for row in rows}
        assert sqlite_cand_ids == {c1.candidate_id}, \
            f"SQLite candidates 表应只有 c1，实际 {sqlite_cand_ids}"

        # 验证 SQLite events 表只有 c1 的 event
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_events WHERE asset_key = ?",
            (asset_key,),
        )
        sqlite_evt_cand_ids = {row[0] for row in rows}
        assert sqlite_evt_cand_ids == {c1.candidate_id}, \
            f"SQLite events 表应只有 c1 的 event，实际 {sqlite_evt_cand_ids}"

        # 验证 SQLite decisions 表没有记录
        rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 0, \
            f"SQLite decisions 表不应有记录，实际 {len(rows)}"

        print("✅ 测试7通过：SQLite 失败后 JSON 和三张 SQLite 表一致")
    finally:
        cleanup_test_env(tmp_dir)


def test_candidate_commit_failure_state():
    """
    测试8：注入 commit 失败，验证 Candidate 写入后 SQLite 和 JSON 状态

    使用 monkey-patch DatabaseConnection.__exit__ 让 commit 失败。
    验证：commit 失败后 SQLite 中无残留，JSON 已回滚。
    """
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_8"

        c = _make_candidate(asset_key, "id_8")

        # 故障注入：让 DatabaseConnection.__exit__ 在 commit 时失败
        from database import DatabaseConnection
        original_exit = DatabaseConnection.__exit__

        def failing_commit_exit(self, exc_type, exc_val, exc_tb):
            if exc_type is None:
                # 模拟 commit 失败：rollback 而不是 commit
                self._conn.rollback()
                self._conn.close()
                self._conn = None
                raise sqlite3.OperationalError("Simulated commit failure")
            # 对于异常情况，使用原始行为
            if self._conn is not None:
                self._conn.rollback()
                self._conn.close()
                self._conn = None

        DatabaseConnection.__exit__ = failing_commit_exit

        exception_raised = False
        try:
            repo.add_candidate(c)
        except ClassificationHistoryError:
            exception_raised = True

        # 恢复原始方法
        DatabaseConnection.__exit__ = original_exit

        assert exception_raised, "commit 失败时应抛出 ClassificationHistoryError"

        # 验证 SQLite 中没有 candidate 残留
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 0, \
            f"commit 失败后 SQLite 中不应有 candidate 残留，实际 {len(cand_rows)}"

        # 验证 SQLite 中没有 event 残留
        evt_rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(evt_rows) == 0, \
            f"commit 失败后 SQLite 中不应有 event 残留，实际 {len(evt_rows)}"

        # 验证 JSON 中也没有 candidate（JSON 回滚）
        history = repo._load_history(asset_key)
        json_cand_ids = [c["candidate_id"] for c in history.get("candidates", [])]
        assert c.candidate_id not in json_cand_ids, \
            "commit 失败后 JSON 中不应有 candidate"

        print("✅ 测试8通过：commit 失败后 SQLite 和 JSON 一致")
    finally:
            cleanup_test_env(tmp_dir)


def test_decision_commit_failure_state():
    """
    测试9：注入 commit 失败，验证 Decision 写入后 SQLite 和 JSON 状态
    """
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_9"

        # 先正常添加 candidate
        c = _make_candidate(asset_key, "id_9")
        repo.add_candidate(c)

        d = _make_decision(asset_key, c.candidate_id)

        # 故障注入：让 commit 失败
        from database import DatabaseConnection
        original_exit = DatabaseConnection.__exit__

        def failing_commit_exit(self, exc_type, exc_val, exc_tb):
            if exc_type is None:
                self._conn.rollback()
                self._conn.close()
                self._conn = None
                raise sqlite3.OperationalError("Simulated commit failure")
            if self._conn is not None:
                self._conn.rollback()
                self._conn.close()
                self._conn = None

        DatabaseConnection.__exit__ = failing_commit_exit

        exception_raised = False
        try:
            repo.add_decision(d, source=ClassificationSource.HUMAN, asset_id="id_9")
        except ClassificationHistoryError:
            exception_raised = True

        # 恢复原始方法
        DatabaseConnection.__exit__ = original_exit

        assert exception_raised, "commit 失败时应抛出 ClassificationHistoryError"

        # 验证 SQLite 中没有 decision 残留
        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 0, \
            f"commit 失败后 SQLite 中不应有 decision 残留，实际 {len(dec_rows)}"

        # 验证 JSON 中没有 decision（JSON 回滚）
        history = repo._load_history(asset_key)
        json_dec_ids = [d["decision_id"] for d in history.get("decisions", [])]
        assert d.decision_id not in json_dec_ids, \
            "commit 失败后 JSON 中不应有 decision"

        # candidate 应仍然存在
        json_cand_ids = [c["candidate_id"] for c in history.get("candidates", [])]
        assert c.candidate_id in json_cand_ids, \
            "commit 失败后 JSON 中应保留 candidate"

        print("✅ 测试9通过：commit 失败后 Decision SQLite 和 JSON 一致")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_candidate_and_event_atomic_success,
        test_decision_and_event_atomic_success,
        test_candidate_event_partial_failure_no_residue,
        test_decision_event_partial_failure_no_residue,
        test_json_rollback_failure_raises_recovery_error,
        test_decision_json_rollback_failure_raises_recovery_error,
        test_sqlite_failure_all_three_tables_consistent,
        test_candidate_commit_failure_state,
        test_decision_commit_failure_state,
    ]

    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"❌ {test.__name__} 失败: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print(f"\n{'='*60}")
    print(f"Task 2 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
