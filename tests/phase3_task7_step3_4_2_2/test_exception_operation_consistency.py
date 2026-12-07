"""
异常操作数据一致性测试：验证故障注入后 SQLite、Manifest、History 三者的最终实际状态。

测试场景：
1. SQLite trigger 故障注入（Event INSERT 失败）→ 事务回滚
2. SQLite commit 失败 → 无残留
3. Manifest 写入失败 → Manifest 恢复
4. History 写入失败 → JSON 回滚
5. 连续失败 → 不积累错误状态
6. 部分成功（Manifest 成功但 SQLite 失败）→ 恢复或明确报告

每项测试不仅验证异常和返回值，还检查 SQLite、Manifest、History 三者的最终实际状态。

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_exception_operation_consistency.py -v
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from unittest.mock import MagicMock

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
TOOLS_PYTHON = os.path.join(PROJECT_ROOT, "tools", "python")
CLASSIFIER_DIR = os.path.join(TOOLS_PYTHON, "classifier")
for p in [TOOLS_PYTHON, CLASSIFIER_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

from classification_ui_service import ClassificationUIService
from database import init_database, DatabaseConnection
from manifest_repository import ManifestRecoveryError
import manifest_repository


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="exc_test_")
    data_dir = os.path.join(tmp_dir, "data")
    manifest_dir = os.path.join(data_dir, "manifests")
    history_dir = os.path.join(data_dir, "classification_history")
    lock_dir = os.path.join(data_dir, "tmp", "classification_locks")
    schema_dir = os.path.join(tmp_dir, "schemas")
    for d in [data_dir, manifest_dir, history_dir, lock_dir, schema_dir]:
        os.makedirs(d, exist_ok=True)
    taxonomy_src = os.path.join(
        PROJECT_ROOT, "schemas", "classification_taxonomy_v1_data.json"
    )
    shutil.copy(
        taxonomy_src,
        os.path.join(schema_dir, "classification_taxonomy_v1_data.json"),
    )
    db_path = os.path.join(data_dir, "asset_index.db")
    init_database(db_path)
    return tmp_dir, manifest_dir, history_dir, db_path


def cleanup_test_env(tmp_dir):
    shutil.rmtree(tmp_dir, ignore_errors=True)


def create_test_manifest(manifest_dir, db_path, asset_id="test_asset_001"):
    from manifest_writer import save_manifest
    record = {
        "schema_version": "2.0",
        "asset_id": asset_id,
        "source": {
            "library_id": "test_lib",
            "relative_path": "models/test.fbx",
            "extension": ".fbx",
            "sha256": "a" * 64,
            "file_size_bytes": 1024,
        },
        "analysis": {
            "mesh_count": 1,
            "node_count": 1,
            "status": "analyzed",
            "analyzer_version": "1.0",
            "source_root_transform": {},
            "bounds": {
                "min": [0, 0, 0],
                "max": [1, 1, 1],
                "dimensions": [1, 1, 1],
            },
            "coordinate_frame": {"up_axis": "Y", "forward_axis": "-Z"},
        },
        "classification": {
            "category": "other",
            "subcategory": "unknown",
            "role": "none",
            "facade_orientation": "unknown",
            "confidence": 0.0,
            "needs_review": True,
            "provenance": "rules",
        },
        "review": {
            "status": "reviewed",
            "reviewed_at": "2026-01-01T00:00:00Z",
            "reviewed_by": "auto",
        },
    }
    manifest_path = os.path.join(manifest_dir, f"{asset_id}.json")
    save_manifest(record, manifest_path)

    # 同时在 SQLite assets 表中创建初始记录（模拟资产已导入的真实场景）
    from manifest_repository import AssetRepository
    repo = AssetRepository(manifest_dir, db_path)
    repo._upsert_db_entry(record, manifest_path)

    return record, manifest_path


def query_sqlite(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(sql, params)
        return cursor.fetchall()
    finally:
        conn.close()


def _make_override_params(asset_id, version, category="architecture",
                          subcategory="wall", role="structural_wall_segment"):
    return {
        "asset_id": asset_id,
        "_request_id": "req_exc",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "Exception test",
    }


def test_sqlite_trigger_event_insert_failure_full_state():
    """
    异常操作：SQLite trigger 让 Event INSERT 失败 → 事务回滚。

    验证三者最终状态：
    - Manifest: 旧值（update 未被调用，因为 add_candidate 先失败）
    - History JSON: 空（Candidate + Event 已回滚）
    - SQLite: 空（事务回滚，Candidate + Event 都不存在）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 创建 SQLite trigger：让 classification_events INSERT 失败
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

        from classifier.history import ClassificationHistoryError
        exception_raised = False
        try:
            service._submit_override(_make_override_params(asset_id, "2026-01-01T00:00:00Z"))
        except ClassificationHistoryError:
            exception_raised = True

        assert exception_raised, "Event INSERT 失败时应抛出 ClassificationHistoryError"

        # 验证 Manifest: 旧值（未更新）
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "other", (
            f"Manifest 应保持旧值 'other'，实际 '{manifest['classification']['category']}'"
        )

        # 验证 History JSON: 空
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
            assert len(history.get("candidates", [])) == 0
            assert len(history.get("decisions", [])) == 0
            assert len(history.get("events", [])) == 0

        # 验证 SQLite: 空（事务回滚）
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 0

        evt_rows = query_sqlite(
            db_path,
            "SELECT event_id FROM classification_events WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(evt_rows) == 0

        print("✅ SQLite trigger 故障：三者最终状态一致（全部回滚）")
    finally:
        cleanup_test_env(tmp_dir)


def test_commit_failure_full_state():
    """
    异常操作：commit 失败 → SQLite 无残留，JSON 回滚。

    故障注入：monkey-patch DatabaseConnection.__exit__ 让 commit 时抛异常。
    验证三者最终状态：
    - Manifest: 旧值
    - History JSON: 空（回滚）
    - SQLite: 空（commit 失败，rollback）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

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

        from classifier.history import ClassificationHistoryError
        exception_raised = False
        try:
            service._submit_override(_make_override_params(asset_id, "2026-01-01T00:00:00Z"))
        except ClassificationHistoryError:
            exception_raised = True

        DatabaseConnection.__exit__ = original_exit

        assert exception_raised, "commit 失败时应抛出 ClassificationHistoryError"

        # 验证 Manifest: 旧值
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "other"

        # 验证 History JSON: 空（回滚）
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
            assert len(history.get("candidates", [])) == 0
            assert len(history.get("decisions", [])) == 0

        # 验证 SQLite: 空
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 0

        print("✅ commit 失败：三者最终状态一致（全部回滚）")
    finally:
        cleanup_test_env(tmp_dir)


def test_manifest_save_failure_no_sqlite_update():
    """
    异常操作：Manifest save_manifest 失败 → SQLite 不更新。

    故障注入：monkey-patch manifest_repository.save_manifest 让它抛 IOError。
    验证三者最终状态：
    - Manifest: 旧值（save_manifest 失败，文件未被修改）
    - History JSON: 空（回滚）
    - SQLite: 空（_upsert_db_entry 未被调用）

    注意：save_manifest 在 _submit_override 中被 manifest_repo.crud.update() 调用。
    update() 中 save_manifest 是第一步，如果失败，_upsert_db_entry 不会被调用。
    但 update() 抛出异常后，_submit_override 会回滚 History。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 故障注入：save_manifest 失败
        original_save = manifest_repository.save_manifest
        manifest_repository.save_manifest = MagicMock(
            side_effect=IOError("Simulated Manifest save failure")
        )

        exception_raised = False
        try:
            service._submit_override(_make_override_params(asset_id, "2026-01-01T00:00:00Z"))
        except Exception:
            exception_raised = True

        manifest_repository.save_manifest = original_save

        assert exception_raised, "Manifest save 失败时应抛出异常"

        # 验证 Manifest: 旧值（save_manifest 失败，文件未被修改）
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "other", (
            "Manifest 应保持旧值（save_manifest 失败）"
        )

        # 验证 History JSON: 空（回滚）
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
            assert len(history.get("candidates", [])) == 0
            assert len(history.get("decisions", [])) == 0

        # 验证 SQLite assets: 旧值（_upsert_db_entry 未被调用）
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "other"

        print("✅ Manifest save 失败：SQLite 不更新，三者一致（旧值）")
    finally:
        cleanup_test_env(tmp_dir)


def test_history_sqlite_failure_json_rollback_full_state():
    """
    异常操作：History SQLite 写入失败 → JSON 回滚。

    故障注入：monkey-patch _upsert_candidate_and_event_to_db 让它失败。
    验证三者最终状态：
    - Manifest: 旧值（update 未被调用，因为 add_candidate 先失败）
    - History JSON: 空（_rollback_candidate_from_json 回滚）
    - SQLite: 空（事务回滚）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 故障注入：_upsert_candidate_and_event_to_db 失败
        original = service.history_repo._upsert_candidate_and_event_to_db
        service.history_repo._upsert_candidate_and_event_to_db = MagicMock(
            side_effect=sqlite3.OperationalError("Simulated SQLite failure")
        )

        from classifier.history import ClassificationHistoryError
        exception_raised = False
        try:
            service._submit_override(_make_override_params(asset_id, "2026-01-01T00:00:00Z"))
        except ClassificationHistoryError:
            exception_raised = True

        service.history_repo._upsert_candidate_and_event_to_db = original

        assert exception_raised, "SQLite 写入失败时应抛出 ClassificationHistoryError"

        # 验证 Manifest: 旧值
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "other"

        # 验证 History JSON: 空（回滚）
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
            assert len(history.get("candidates", [])) == 0
            assert len(history.get("events", [])) == 0

        # 验证 SQLite: 空
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 0

        print("✅ History SQLite 失败：JSON 回滚，三者一致（旧值）")
    finally:
        cleanup_test_env(tmp_dir)


def test_recovery_after_failure_then_normal_operation():
    """
    异常操作：失败后移除故障，再次操作 → 系统恢复正常。

    验证：
    1. 第一次操作失败（SQLite trigger）
    2. 移除 trigger
    3. 第二次操作成功
    4. 三者最终状态一致（新值）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 第一次：创建 trigger 让操作失败
        conn = sqlite3.connect(db_path)
        conn.execute("""
            CREATE TRIGGER fail_event_insert
            BEFORE INSERT ON classification_events
            BEGIN
                SELECT RAISE(ABORT, 'Simulated failure');
            END;
        """)
        conn.commit()
        conn.close()

        from classifier.history import ClassificationHistoryError
        try:
            service._submit_override(_make_override_params(asset_id, "2026-01-01T00:00:00Z"))
        except ClassificationHistoryError:
            pass

        # 移除 trigger
        conn = sqlite3.connect(db_path)
        conn.execute("DROP TRIGGER fail_event_insert")
        conn.commit()
        conn.close()

        # 第二次：正常操作
        result = service._submit_override(_make_override_params(asset_id, "2026-01-01T00:00:00Z"))

        # 验证三者一致（新值）
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        candidates = repo.get_candidates(asset_key)
        decisions = repo.get_decisions(asset_key)
        assert len(candidates) == 1
        assert len(decisions) == 1

        cand_rows = query_sqlite(
            db_path,
            "SELECT category FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1
        assert cand_rows[0][0] == "architecture"

        print("✅ 失败后移除故障，再次操作成功，三者一致")
    finally:
        cleanup_test_env(tmp_dir)


def test_manifest_update_success_sqlite_failure_manifest_restored():
    """
    异常操作：Manifest save 成功但 SQLite _upsert_db_entry 失败 → Manifest 恢复成功。

    这是 Manifest update() 的正常恢复路径（不是 P0 场景）。
    验证三者最终状态：
    - Manifest: 旧值（恢复成功）
    - History JSON: 空（回滚）
    - SQLite assets: 旧值（_upsert_db_entry 失败）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 故障注入：_upsert_db_entry 失败（但 save_manifest 成功）
        original_upsert = service.manifest_repo.crud._upsert_db_entry
        service.manifest_repo.crud._upsert_db_entry = MagicMock(
            side_effect=sqlite3.OperationalError("Simulated SQLite failure")
        )

        exception_raised = False
        try:
            service._submit_override(_make_override_params(asset_id, "2026-01-01T00:00:00Z"))
        except sqlite3.OperationalError:
            exception_raised = True

        service.manifest_repo.crud._upsert_db_entry = original_upsert

        assert exception_raised, "SQLite 失败时应抛出异常"

        # 验证 Manifest: 旧值（恢复成功）
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "other", (
            "Manifest 应恢复到旧值 'other'（恢复成功）"
        )

        # 验证 History JSON: 空（回滚）
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
            assert len(history.get("candidates", [])) == 0
            assert len(history.get("decisions", [])) == 0

        # 验证 SQLite assets: 旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "other"

        print("✅ Manifest save 成功 + SQLite 失败 + Manifest 恢复成功 → 三者一致（旧值）")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_sqlite_trigger_event_insert_failure_full_state,
        test_commit_failure_full_state,
        test_manifest_save_failure_no_sqlite_update,
        test_history_sqlite_failure_json_rollback_full_state,
        test_recovery_after_failure_then_normal_operation,
        test_manifest_update_success_sqlite_failure_manifest_restored,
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
    print(f"异常操作一致性测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
