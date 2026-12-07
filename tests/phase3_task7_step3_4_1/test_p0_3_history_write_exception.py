"""
P0-3 测试：History 写入的异常处理修复验证

测试内容：
1. add_candidate SQLite 失败时 JSON 回滚（candidate 和 event 从 JSON 中删除）
2. add_decision SQLite 失败时 JSON 回滚（decision 和 event 从 JSON 中删除）
3. add_candidate SQLite 失败时抛出 ClassificationHistoryError
4. add_decision SQLite 失败时抛出 ClassificationHistoryError
5. 正常写入时 JSON 和 SQLite 都有记录
6. 故障注入：模拟 SQLite 失败后 JSON 与 SQLite 一致性

执行命令：
    python test_p0_3_history_write_exception.py
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="p0_3_test_")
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


def test_add_candidate_sqlite_failure_rolls_back_json():
    """测试1：add_candidate SQLite 失败时 JSON 回滚"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_1"

        candidate = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="test_id_1",
            source=ClassificationSource.HUMAN,
            category="architecture",
            subcategory="residential",
            role="structure",
            confidence=1.0,
            classifier_name="human",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:00:00Z",
        )

        # 使用无效 db_path 模拟 SQLite 失败
        repo.db_path = "/nonexistent/path/db.sqlite"

        exception_raised = False
        try:
            repo.add_candidate(candidate)
        except ClassificationHistoryError:
            exception_raised = True

        assert exception_raised, "SQLite 失败时应抛出 ClassificationHistoryError"

        # 验证 JSON 中没有 candidate 记录
        history = repo._load_history(asset_key)
        candidate_ids = [c["candidate_id"] for c in history.get("candidates", [])]
        assert candidate.candidate_id not in candidate_ids, \
            "JSON 中不应有回滚后的 candidate 记录"

        # 验证 JSON 中没有对应的 event 记录
        event_candidate_ids = [
            e.get("candidate_id") for e in history.get("events", [])
            if e.get("candidate_id") == candidate.candidate_id
        ]
        assert len(event_candidate_ids) == 0, \
            "JSON 中不应有回滚后的 event 记录"

        print("✅ 测试1通过：add_candidate SQLite 失败时 JSON 回滚")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_add_decision_sqlite_failure_rolls_back_json():
    """测试2：add_decision SQLite 失败时 JSON 回滚"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_2"

        # 先正常添加 candidate
        candidate = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="test_id_2",
            source=ClassificationSource.HUMAN,
            category="architecture",
            subcategory="residential",
            role="structure",
            confidence=1.0,
            classifier_name="human",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:00:00Z",
        )
        repo.add_candidate(candidate)

        # 然后添加 decision，使用无效 db_path 模拟 SQLite 失败
        decision = ClassificationDecision(
            asset_key=asset_key,
            candidate_id=candidate.candidate_id,
            decision_type=DecisionType.OVERRIDE,
            previous_classification=None,
            resulting_classification={"category": "architecture"},
            reason="Human override",
            created_at="2026-01-01T00:01:00Z",
            actor_type="human",
        )

        repo.db_path = "/nonexistent/path/db.sqlite"

        exception_raised = False
        try:
            repo.add_decision(decision, source=ClassificationSource.HUMAN, asset_id="test_id_2")
        except ClassificationHistoryError:
            exception_raised = True

        assert exception_raised, "SQLite 失败时应抛出 ClassificationHistoryError"

        # 验证 JSON 中没有 decision 记录
        history = repo._load_history(asset_key)
        decision_ids = [d["decision_id"] for d in history.get("decisions", [])]
        assert decision.decision_id not in decision_ids, \
            "JSON 中不应有回滚后的 decision 记录"

        # 验证 JSON 中没有对应的 event 记录
        event_decision_ids = [
            e.get("decision_id") for e in history.get("events", [])
            if e.get("decision_id") == decision.decision_id
        ]
        assert len(event_decision_ids) == 0, \
            "JSON 中不应有回滚后的 decision event 记录"

        # 验证 candidate 仍然存在（只有 decision 被回滚）
        candidate_ids = [c["candidate_id"] for c in history.get("candidates", [])]
        assert candidate.candidate_id in candidate_ids, \
            "JSON 中应仍有 candidate 记录（只回滚 decision）"

        print("✅ 测试2通过：add_decision SQLite 失败时 JSON 回滚")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_add_candidate_sqlite_failure_raises_error():
    """测试3：add_candidate SQLite 失败时抛出 ClassificationHistoryError"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_3"

        candidate = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="test_id_3",
            source=ClassificationSource.HUMAN,
            category="architecture",
            subcategory="residential",
            role="structure",
            confidence=1.0,
            classifier_name="human",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:00:00Z",
        )

        repo.db_path = "/nonexistent/path/db.sqlite"

        try:
            repo.add_candidate(candidate)
        except ClassificationHistoryError as e:
            assert "Failed to sync candidate" in str(e), \
                f"错误消息应包含 'Failed to sync candidate'，实际: {e}"
            print("✅ 测试3通过：add_candidate SQLite 失败时抛出 ClassificationHistoryError")
            return True

        assert False, "应抛出 ClassificationHistoryError"
    finally:
        cleanup_test_env(tmp_dir)


def test_add_decision_sqlite_failure_raises_error():
    """测试4：add_decision SQLite 失败时抛出 ClassificationHistoryError"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_4"

        candidate = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="test_id_4",
            source=ClassificationSource.HUMAN,
            category="architecture",
            subcategory="residential",
            role="structure",
            confidence=1.0,
            classifier_name="human",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:00:00Z",
        )
        repo.add_candidate(candidate)

        decision = ClassificationDecision(
            asset_key=asset_key,
            candidate_id=candidate.candidate_id,
            decision_type=DecisionType.OVERRIDE,
            previous_classification=None,
            resulting_classification={"category": "architecture"},
            reason="Human override",
            created_at="2026-01-01T00:01:00Z",
            actor_type="human",
        )

        repo.db_path = "/nonexistent/path/db.sqlite"

        try:
            repo.add_decision(decision, source=ClassificationSource.HUMAN, asset_id="test_id_4")
        except ClassificationHistoryError as e:
            assert "Failed to sync decision" in str(e), \
                f"错误消息应包含 'Failed to sync decision'，实际: {e}"
            print("✅ 测试4通过：add_decision SQLite 失败时抛出 ClassificationHistoryError")
            return True

        assert False, "应抛出 ClassificationHistoryError"
    finally:
        cleanup_test_env(tmp_dir)


def test_normal_write_both_succeed():
    """测试5：正常写入时 JSON 和 SQLite 都有记录"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_5"

        candidate = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="test_id_5",
            source=ClassificationSource.HUMAN,
            category="architecture",
            subcategory="residential",
            role="structure",
            confidence=1.0,
            classifier_name="human",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:00:00Z",
        )
        event = repo.add_candidate(candidate)

        # 验证 JSON 有记录
        history = repo._load_history(asset_key)
        assert len(history["candidates"]) == 1
        assert len(history["events"]) == 1

        # 验证 SQLite 有记录
        candidates_in_db = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE candidate_id = ?",
            (candidate.candidate_id,),
        )
        assert len(candidates_in_db) == 1

        events_in_db = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE candidate_id = ?",
            (candidate.candidate_id,),
        )
        assert len(events_in_db) == 1

        print("✅ 测试5通过：正常写入时 JSON 和 SQLite 都有记录")
        return True
    finally:
        cleanup_test_env(tmp_dir)


def test_sqlite_failure_json_sqlite_consistency():
    """测试6：SQLite 失败后 JSON 与 SQLite 一致性（都没有记录）"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_6"

        # 先正常添加一个 candidate
        candidate1 = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="test_id_6",
            source=ClassificationSource.HUMAN,
            category="architecture",
            subcategory="residential",
            role="structure",
            confidence=1.0,
            classifier_name="human",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:00:00Z",
        )
        repo.add_candidate(candidate1)

        # 然后尝试添加第二个 candidate，但 SQLite 失败
        candidate2 = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="test_id_6",
            source=ClassificationSource.RULES,
            category="prop",
            subcategory="chair",
            role="prop",
            confidence=0.8,
            classifier_name="rules",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:02:00Z",
        )

        repo.db_path = "/nonexistent/path/db.sqlite"
        try:
            repo.add_candidate(candidate2)
        except ClassificationHistoryError:
            pass

        # 恢复有效 db_path
        repo.db_path = db_path

        # 验证 JSON 中只有 candidate1
        history = repo._load_history(asset_key)
        json_candidate_ids = {c["candidate_id"] for c in history.get("candidates", [])}
        assert json_candidate_ids == {candidate1.candidate_id}, \
            f"JSON 中应只有 candidate1，实际 {json_candidate_ids}"

        # 验证 SQLite 中也只有 candidate1
        sqlite_candidates = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        sqlite_candidate_ids = {row[0] for row in sqlite_candidates}
        assert sqlite_candidate_ids == {candidate1.candidate_id}, \
            f"SQLite 中应只有 candidate1，实际 {sqlite_candidate_ids}"

        print("✅ 测试6通过：SQLite 失败后 JSON 与 SQLite 一致性")
        return True
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_add_candidate_sqlite_failure_rolls_back_json,
        test_add_decision_sqlite_failure_rolls_back_json,
        test_add_candidate_sqlite_failure_raises_error,
        test_add_decision_sqlite_failure_raises_error,
        test_normal_write_both_succeed,
        test_sqlite_failure_json_sqlite_consistency,
    ]

    passed = 0
    failed = 0
    for test in tests:
        try:
            if test():
                passed += 1
        except Exception as e:
            print(f"❌ {test.__name__} 失败: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print(f"\n{'='*60}")
    print(f"P0-3 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
