"""
Task 1 测试：reconcile() 删除多余 SQLite 记录

测试类别：INTEGRATION_TEST

测试内容：
1. JSON 删除 candidate 后 reconcile 清理 SQLite 中的多余 candidate 记录
2. JSON 删除 decision 后 reconcile 清理 SQLite 中的多余 decision 记录
3. JSON 删除 event 后 reconcile 清理 SQLite 中的多余 event 记录
4. reconcile 不影响无关资产的 SQLite 记录
5. 重复 reconcile 幂等（第二次不产生新的删除）
6. reconcile 返回值包含 deleted 计数

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2/test_task1_reconcile_deletes_stale.py -v
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile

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
)


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="task1_test_")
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


def test_reconcile_deletes_stale_candidates():
    """测试1：JSON 删除 candidate 后 reconcile 清理 SQLite"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_1"

        # 添加两个内容不同的 candidate（Candidate ID 基于内容哈希，不含 created_at）
        c1 = _make_candidate(asset_key, "id_1", "2026-01-01T00:00:00Z")
        c2 = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="id_1",
            source=ClassificationSource.RULES,
            category="prop",
            subcategory="furniture",
            role="decoration",
            confidence=0.8,
            classifier_name="rules",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:01:00Z",
        )
        repo.add_candidate(c1)
        repo.add_candidate(c2)

        # 验证 SQLite 有两条 candidate 记录
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 2, f"SQLite 应有 2 条 candidate，实际 {len(rows)}"

        # 从 JSON 中删除 c2
        history = repo._load_history(asset_key)
        history["candidates"] = [
            c for c in history["candidates"]
            if c["candidate_id"] != c2.candidate_id
        ]
        history["events"] = [
            e for e in history["events"]
            if not (
                e.get("candidate_id") == c2.candidate_id
                and e.get("event_type") == "candidate_created"
            )
        ]
        repo._save_history(asset_key, history)

        # 执行 reconcile
        result = repo.reconcile()

        # 验证 SQLite 中 c2 已被删除
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        sqlite_ids = {row[0] for row in rows}
        assert c2.candidate_id not in sqlite_ids, \
            f"SQLite 中不应有已删除的 candidate {c2.candidate_id}"
        assert c1.candidate_id in sqlite_ids, \
            f"SQLite 中应保留 candidate {c1.candidate_id}"

        # 验证 deleted 计数 > 0
        assert result["deleted"] > 0, \
            f"reconcile 应报告 deleted > 0，实际 {result['deleted']}"

        print("✅ 测试1通过：reconcile 删除 SQLite 中多余的 candidate 记录")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_deletes_stale_decisions():
    """测试2：JSON 删除 decision 后 reconcile 清理 SQLite"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_2"

        # 添加 candidate 和 decision
        c = _make_candidate(asset_key, "id_2")
        repo.add_candidate(c)
        d = _make_decision(asset_key, c.candidate_id)
        repo.add_decision(d, source=ClassificationSource.HUMAN, asset_id="id_2")

        # 验证 SQLite 有 decision 记录
        rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 1, f"SQLite 应有 1 条 decision，实际 {len(rows)}"

        # 从 JSON 中删除 decision
        history = repo._load_history(asset_key)
        history["decisions"] = [
            d_dict for d_dict in history["decisions"]
            if d_dict["decision_id"] != d.decision_id
        ]
        history["events"] = [
            e for e in history["events"]
            if e.get("decision_id") != d.decision_id
        ]
        repo._save_history(asset_key, history)

        # 执行 reconcile
        result = repo.reconcile()

        # 验证 SQLite 中 decision 已被删除
        rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 0, \
            f"SQLite 中不应有已删除的 decision，实际 {len(rows)}"

        assert result["deleted"] > 0, \
            f"reconcile 应报告 deleted > 0，实际 {result['deleted']}"

        print("✅ 测试2通过：reconcile 删除 SQLite 中多余的 decision 记录")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_deletes_stale_events():
    """测试3：JSON 删除 event 后 reconcile 清理 SQLite"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_3"

        # 添加 candidate（会自动创建 event）
        c = _make_candidate(asset_key, "id_3")
        repo.add_candidate(c)

        # 验证 SQLite 有 event 记录
        rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 1, f"SQLite 应有 1 条 event，实际 {len(rows)}"

        # 从 JSON 中删除 event（但保留 candidate）
        history = repo._load_history(asset_key)
        event_id = history["events"][0]["event_id"]
        history["events"] = []
        repo._save_history(asset_key, history)

        # 执行 reconcile
        result = repo.reconcile()

        # 验证 SQLite 中 event 已被删除
        rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 0, \
            f"SQLite 中不应有已删除的 event，实际 {len(rows)}"

        # candidate 应仍然存在
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 1, \
            f"SQLite 中应保留 candidate，实际 {len(rows)}"

        assert result["deleted"] > 0, \
            f"reconcile 应报告 deleted > 0，实际 {result['deleted']}"

        print("✅ 测试3通过：reconcile 删除 SQLite 中多余的 event 记录")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_does_not_delete_unrelated_assets():
    """测试4：reconcile 不影响无关资产的 SQLite 记录"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 资产 A：有 JSON 文件
        asset_key_a = "test_key_a"
        c_a = _make_candidate(asset_key_a, "id_a")
        repo.add_candidate(c_a)

        # 资产 B：有 JSON 文件
        asset_key_b = "test_key_b"
        c_b = _make_candidate(asset_key_b, "id_b")
        repo.add_candidate(c_b)

        # 资产 C：只在 SQLite 中有记录（没有 JSON 文件）
        # 直接往 SQLite 插入一条记录
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO classification_candidates "
            "(candidate_id, asset_key, asset_id, source, category, subcategory, "
            "role, confidence, needs_review, created_at, classifier_name, "
            "classifier_version, taxonomy_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("orphan_cand_id", "test_key_c", "id_c", "human",
             "prop", "furniture", "decoration", 0.5, 0,
             "2026-01-01T00:00:00Z", "human", "1.0", "1.0"),
        )
        conn.commit()
        conn.close()

        # 执行 reconcile（只处理资产 A 和 B 的 JSON 文件）
        result = repo.reconcile()

        # 验证资产 C 的 SQLite 记录仍然存在（不受 reconcile 影响）
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            ("test_key_c",),
        )
        assert len(rows) == 1, \
            f"无关资产 C 的 SQLite 记录应保留，实际 {len(rows)}"

        # 验证资产 A 和 B 的记录也仍然存在
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key_a,),
        )
        assert len(rows) == 1

        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key_b,),
        )
        assert len(rows) == 1

        print("✅ 测试4通过：reconcile 不影响无关资产的 SQLite 记录")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_idempotent():
    """测试5：重复 reconcile 幂等"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_5"

        c = _make_candidate(asset_key, "id_5")
        repo.add_candidate(c)

        # 第一次 reconcile
        result1 = repo.reconcile()

        # 第二次 reconcile
        result2 = repo.reconcile()

        # 第二次不应有新的删除
        assert result2["deleted"] == 0, \
            f"第二次 reconcile 不应有删除，实际 deleted={result2['deleted']}"

        # 数据应保持一致
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(rows) == 1

        print("✅ 测试5通过：重复 reconcile 幂等")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_reports_deleted_count():
    """测试6：reconcile 返回值包含 deleted 计数"""
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)
        asset_key = "test_key_6"

        # 添加两个内容不同的 candidate
        c1 = _make_candidate(asset_key, "id_6", "2026-01-01T00:00:00Z")
        c2 = ClassificationCandidate(
            asset_key=asset_key,
            asset_id="id_6",
            source=ClassificationSource.RULES,
            category="prop",
            subcategory="furniture",
            role="decoration",
            confidence=0.8,
            classifier_name="rules",
            classifier_version="1.0.0",
            taxonomy_version="1.0",
            created_at="2026-01-01T00:01:00Z",
        )
        repo.add_candidate(c1)
        repo.add_candidate(c2)

        # 从 JSON 中删除两个 candidate 和对应的 event
        history = repo._load_history(asset_key)
        history["candidates"] = []
        history["events"] = []
        repo._save_history(asset_key, history)

        # 执行 reconcile
        result = repo.reconcile()

        # 验证返回值包含 deleted 计数
        assert "deleted" in result, "返回值应包含 'deleted' 键"
        assert result["deleted"] >= 4, \
            f"应删除 >=4 条记录（2 candidate + 2 event），实际 {result['deleted']}"

        # 验证返回值包含 synced 和 failed
        assert "synced" in result, "返回值应包含 'synced' 键"
        assert "failed" in result, "返回值应包含 'failed' 键"

        print("✅ 测试6通过：reconcile 返回值包含 deleted 计数")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_repairs_after_sqlite_deletion_failure():
    """
    测试7：SQLite 删除失败后 reconcile 修复 stale 记录

    场景：
    1. 正常添加 candidate A（资产 key_a）和 candidate B（资产 key_b）
    2. 模拟 Service 层回滚 candidate B：
       - JSON 回滚成功（从 JSON 中删除 B）
       - SQLite 删除失败（B 的记录残留在 SQLite 中）
    3. 执行 reconcile()
    4. 验证 SQLite 中 B 的 stale 记录已被删除
    5. 验证 candidate A 的记录不受影响（无关资产）
    """
    tmp_dir, history_dir, db_path = setup_test_env()
    try:
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 资产 A：正常添加
        asset_key_a = "test_key_a"
        c_a = _make_candidate(asset_key_a, "id_a")
        repo.add_candidate(c_a)

        # 资产 B：正常添加
        asset_key_b = "test_key_b"
        c_b = _make_candidate(asset_key_b, "id_b")
        repo.add_candidate(c_b)

        # 模拟 Service 层回滚 c_b：
        # 1. JSON 回滚成功（从 JSON 中删除 c_b 和对应的 event）
        history = repo._load_history(asset_key_b)
        history["candidates"] = []
        history["events"] = []
        repo._save_history(asset_key_b, history)

        # 2. SQLite 删除失败（c_b 的记录残留在 SQLite 中）
        # 不删除 SQLite 中的 c_b 记录，模拟删除失败

        # 验证 SQLite 中仍然有 c_b 的残留记录
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key_b,),
        )
        assert len(rows) == 1, \
            "SQLite 中应有 c_b 的残留记录（模拟删除失败）"

        # 执行 reconcile
        result = repo.reconcile()

        # 验证 SQLite 中 c_b 的 stale 记录已被删除
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key_b,),
        )
        assert len(rows) == 0, \
            f"reconcile 后 SQLite 中不应有 c_b 的 stale 记录，实际 {len(rows)}"

        # 验证 c_b 的 event 也被删除
        rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE asset_key = ?",
            (asset_key_b,),
        )
        assert len(rows) == 0, \
            f"reconcile 后 SQLite 中不应有 c_b 的 event，实际 {len(rows)}"

        # 验证 candidate A 的记录不受影响（无关资产）
        rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key_a,),
        )
        assert len(rows) == 1, \
            f"无关资产 A 的 SQLite 记录应保留，实际 {len(rows)}"

        rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE asset_key = ?",
            (asset_key_a,),
        )
        assert len(rows) == 1, \
            f"无关资产 A 的 event 记录应保留，实际 {len(rows)}"

        # 验证 deleted 计数 > 0
        assert result["deleted"] > 0, \
            f"reconcile 应报告 deleted > 0，实际 {result['deleted']}"

        print("✅ 测试7通过：SQLite 删除失败后 reconcile 修复 stale 记录")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_reconcile_deletes_stale_candidates,
        test_reconcile_deletes_stale_decisions,
        test_reconcile_deletes_stale_events,
        test_reconcile_does_not_delete_unrelated_assets,
        test_reconcile_idempotent,
        test_reconcile_reports_deleted_count,
        test_reconcile_repairs_after_sqlite_deletion_failure,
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
    print(f"Task 1 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
