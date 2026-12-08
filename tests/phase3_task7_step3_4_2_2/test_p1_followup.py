"""
P1 Fix Follow-up 故障注入测试：验证 Task 1-4 的修复正确性。

测试场景：
T11: SQLite 中不存在目标 asset_id，恢复不得成功
T12: UPDATE rowcount 为 0，标记必须保留
T13: 删除 Recovery Pending 失败，必须报告 cleanup failure
T14: Recovery Pending JSON 损坏，Reconcile 必须发现并报告
T15: Manifest JSON 合法但结构错误或 asset_id 不匹配，恢复必须失败且标记保留
T16: History 损坏但 Manifest 正常 → 恢复应成功（拆分原 test_2）
T17: Manifest 缺失但 History 正常 → 恢复应失败（拆分原 test_2）

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_p1_followup.py -v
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
from database import init_database
from manifest_repository import ManifestRecoveryError
import manifest_repository


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="p1fu_test_")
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
            "relative_path": f"models/{asset_id}.fbx",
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


_request_counter = [0]


def _get_current_version(service, asset_id):
    manifest = service.manifest_repo.crud.read(asset_id)
    asset_key = service._get_asset_key(asset_id)
    return service._compute_current_version(asset_key, manifest)


def _make_override_params(asset_id, version, category="architecture",
                          subcategory="wall", role="structural_wall_segment"):
    _request_counter[0] += 1
    return {
        "asset_id": asset_id,
        "_request_id": f"req_p1fu_{_request_counter[0]}",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "P1 follow-up test",
    }


def _inject_p0_fault(service):
    original_upsert = service.manifest_repo.crud._upsert_db_entry
    service.manifest_repo.crud._upsert_db_entry = MagicMock(
        side_effect=sqlite3.OperationalError("Simulated SQLite failure")
    )
    original_save = manifest_repository.save_manifest
    save_call_count = [0]

    def selective_save(record_arg, path_arg):
        save_call_count[0] += 1
        if save_call_count[0] == 1:
            original_save(record_arg, path_arg)
        else:
            raise IOError("Simulated Manifest recovery failure")

    manifest_repository.save_manifest = selective_save
    return original_upsert, original_save


def _restore_fault(service, original_upsert, original_save):
    manifest_repository.save_manifest = original_save
    service.manifest_repo.crud._upsert_db_entry = original_upsert


def _trigger_p0(service, asset_id):
    """触发 P0 故障链，返回 asset_key"""
    original_upsert, original_save = _inject_p0_fault(service)
    version = _get_current_version(service, asset_id)
    try:
        service._submit_override(_make_override_params(asset_id, version))
    except ManifestRecoveryError:
        pass
    _restore_fault(service, original_upsert, original_save)
    return service._get_asset_key(asset_id)


# ============================================================================
# T11: SQLite 中不存在目标 asset_id，恢复不得成功
# ============================================================================

def test_T11_asset_not_in_sqlite_recovery_fails():
    """
    SQLite assets 表中不存在目标 asset_id 时，UPDATE rowcount == 0，
    恢复不得成功，标记必须保留。

    故障注入：
    1. P0 故障 → 标记存在
    2. 从 SQLite assets 表中删除该 asset 的记录
    3. Reconcile → UPDATE rowcount == 0 → recovery_failed

    验证：
    - recovery_failed >= 1
    - recovered == 0
    - 标记文件仍然存在
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 从 SQLite assets 表中删除该 asset
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM assets WHERE asset_id = ?", (asset_id,))
        conn.commit()
        conn.close()

        # 验证 assets 表中没有该 asset
        rows = query_sqlite(
            db_path, "SELECT * FROM assets WHERE asset_id = ?", (asset_id,)
        )
        assert len(rows) == 0, "assets 表中不应有该 asset"

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("recovered", 0) == 0, (
            f"asset 不在 SQLite 中时 recovered 应为 0，实际 {result.get('recovered', 0)}"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            f"asset 不在 SQLite 中时 recovery_failed >= 1，"
            f"实际 {result.get('recovery_failed', 0)}"
        )

        # 标记文件仍然存在
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        )
        assert recovery_info is not None, (
            "asset 不在 SQLite 中时标记文件必须保留"
        )

        print("✅ T11：SQLite 中不存在目标 asset_id → 恢复失败，标记保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T12: UPDATE rowcount 为 0，标记必须保留
# ============================================================================

def test_T12_update_rowcount_zero_marker_preserved():
    """
    UPDATE rowcount == 0 时（asset_id 在 Manifest 中但不在 SQLite assets 表中），
    恢复不得成功，标记必须保留。

    与 T11 的区别：T11 删除整个 assets 行，T12 验证 rowcount 检查逻辑本身。

    故障注入：
    1. P0 故障 → 标记存在
    2. Manifest 中 asset_id = "test_asset_001"
    3. 从 SQLite assets 表中删除该行
    4. Reconcile → UPDATE ... WHERE asset_id = 'test_asset_001' → rowcount == 0

    验证：
    - recovery_failed >= 1
    - recovered == 0
    - 标记文件仍然存在
    - SQLite assets 表中没有该 asset
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 删除 SQLite assets 表中的记录
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM assets WHERE asset_id = ?", (asset_id,))
        conn.commit()
        conn.close()

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # rowcount == 0 → recovery_failed
        assert result.get("recovered", 0) == 0, (
            "rowcount == 0 时 recovered 应为 0"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            "rowcount == 0 时 recovery_failed >= 1"
        )

        # 标记保留
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is not None, "rowcount == 0 时标记必须保留"

        # SQLite assets 表中确实没有该 asset
        rows = query_sqlite(
            db_path, "SELECT * FROM assets WHERE asset_id = ?", (asset_id,)
        )
        assert len(rows) == 0

        print("✅ T12：UPDATE rowcount == 0 → 标记保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T13: 删除 Recovery Pending 失败，必须报告 cleanup failure
# ============================================================================

def test_T13_delete_failure_reports_cleanup_failed():
    """
    恢复成功但标记删除失败时，必须报告 recovery_cleanup_failed。

    故障注入：
    1. P0 故障 → 标记存在
    2. mock delete_recovery_pending 抛出 OSError
    3. Reconcile → SQLite UPDATE 成功 → delete 失败

    验证：
    - recovered >= 1（SQLite 恢复成功）
    - recovery_cleanup_failed >= 1（标记删除失败）
    - SQLite assets 已同步为新值
    - 标记文件仍然存在（删除失败）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # mock delete_recovery_pending 失败
        import recovery_pending
        original_delete = recovery_pending.delete_recovery_pending

        def failing_delete(data_dir, asset_key):
            raise OSError("Simulated delete failure")

        recovery_pending.delete_recovery_pending = failing_delete
        try:
            result = repo.reconcile()
        finally:
            recovery_pending.delete_recovery_pending = original_delete

        # SQLite 恢复成功
        assert result.get("recovered", 0) >= 1, (
            f"SQLite 恢复应成功，recovered >= 1，实际 {result.get('recovered', 0)}"
        )

        # 标记删除失败被报告
        assert result.get("recovery_cleanup_failed", 0) >= 1, (
            f"标记删除失败应报告 recovery_cleanup_failed >= 1，"
            f"实际 {result.get('recovery_cleanup_failed', 0)}"
        )

        # SQLite assets 已同步
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "architecture"

        # 标记文件仍然存在（删除失败）
        recovery_dir = os.path.join(
            tmp_dir, "data", "tmp", "classification_recovery"
        )
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")
        assert os.path.isfile(marker_path), (
            "标记删除失败时标记文件应仍然存在"
        )

        print("✅ T13：标记删除失败 → recovery_cleanup_failed 报告")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T14: Recovery Pending JSON 损坏，Reconcile 必须发现并报告
# ============================================================================

def test_T14_corrupted_marker_discovered_and_reported():
    """
    恢复标记文件 JSON 损坏时，Reconcile 必须发现并报告 corrupted_markers。

    故障注入：
    1. P0 故障 → 标记存在
    2. 手动损坏标记文件内容
    3. Reconcile → get_all_recovery_pending 返回 corrupted_list

    验证：
    - corrupted_markers >= 1
    - 损坏的标记文件不被删除
    - 损坏的标记文件不被覆盖
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 损坏标记文件
        recovery_dir = os.path.join(
            tmp_dir, "data", "tmp", "classification_recovery"
        )
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")
        corrupted_content = "{ corrupted json content !!!"
        with open(marker_path, "w", encoding="utf-8") as f:
            f.write(corrupted_content)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # corrupted_markers >= 1
        assert result.get("corrupted_markers", 0) >= 1, (
            f"损坏标记应报告 corrupted_markers >= 1，"
            f"实际 {result.get('corrupted_markers', 0)}"
        )

        # 损坏的标记文件不被删除
        assert os.path.isfile(marker_path), (
            "损坏的标记文件不应被删除"
        )

        # 损坏的标记文件内容不变
        with open(marker_path, "r", encoding="utf-8") as f:
            content = f.read()
        assert content == corrupted_content, (
            "损坏的标记文件内容不应被修改"
        )

        print("✅ T14：损坏标记 → Reconcile 发现并报告 corrupted_markers")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T15: Manifest JSON 合法但结构错误或 asset_id 不匹配，恢复必须失败
# ============================================================================

def test_T15_manifest_asset_id_mismatch_recovery_fails():
    """
    Manifest JSON 合法但 asset_id 与 Recovery Pending 中的不一致时，
    恢复必须失败且标记保留。

    故障注入：
    1. P0 故障 → 标记存在（asset_id = "test_asset_001"）
    2. 修改 Manifest 文件中的 asset_id 为 "different_asset"
    3. Reconcile → asset_id 不匹配 → recovery_failed

    验证：
    - recovery_failed >= 1
    - recovered == 0
    - 标记文件仍然存在
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 修改 Manifest 中的 asset_id
        from manifest_writer import load_manifest, save_manifest
        manifest = load_manifest(manifest_path)
        manifest["asset_id"] = "different_asset_id"
        save_manifest(manifest, manifest_path)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("recovered", 0) == 0, (
            "asset_id 不匹配时 recovered 应为 0"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            "asset_id 不匹配时 recovery_failed >= 1"
        )

        # 标记保留
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is not None, "asset_id 不匹配时标记必须保留"

        print("✅ T15：Manifest asset_id 不匹配 → 恢复失败，标记保留")
    finally:
        cleanup_test_env(tmp_dir)


def test_T15b_manifest_not_dict_recovery_fails():
    """
    Manifest JSON 合法但顶层不是字典（如 JSON 数组）时，
    恢复必须失败且标记保留。

    故障注入：
    1. P0 故障 → 标记存在
    2. 将 Manifest 文件内容改为 JSON 数组
    3. Reconcile → record 不是 dict → recovery_failed

    验证：
    - recovery_failed >= 1
    - recovered == 0
    - 标记文件仍然存在
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 将 Manifest 文件内容改为 JSON 数组
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(["not", "a", "dict"], f)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("recovered", 0) == 0, (
            "Manifest 不是 dict 时 recovered 应为 0"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            "Manifest 不是 dict 时 recovery_failed >= 1"
        )

        # 标记保留
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is not None, "Manifest 不是 dict 时标记必须保留"

        print("✅ T15b：Manifest 不是 dict → 恢复失败，标记保留")
    finally:
        cleanup_test_env(tmp_dir)


def test_T15c_manifest_classification_not_dict_recovery_fails():
    """
    Manifest 中 classification 不是字典时，恢复必须失败且标记保留。

    故障注入：
    1. P0 故障 → 标记存在
    2. 修改 Manifest 中 classification 为字符串
    3. Reconcile → classification 不是 dict → recovery_failed

    验证：
    - recovery_failed >= 1
    - recovered == 0
    - 标记文件仍然存在
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 修改 Manifest 中 classification 为字符串
        from manifest_writer import load_manifest, save_manifest
        manifest = load_manifest(manifest_path)
        manifest["classification"] = "not a dict"
        save_manifest(manifest, manifest_path)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("recovered", 0) == 0, (
            "classification 不是 dict 时 recovered 应为 0"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            "classification 不是 dict 时 recovery_failed >= 1"
        )

        # 标记保留
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is not None, "classification 不是 dict 时标记必须保留"

        print("✅ T15c：classification 不是 dict → 恢复失败，标记保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T16: History 损坏但 Manifest 正常 → 恢复应成功（拆分原 test_2）
# ============================================================================

def test_T16_history_corrupted_manifest_ok_recovery_succeeds():
    """
    History JSON 损坏但 Manifest 正常时，恢复标记处理不受影响——
    恢复应成功（从 Manifest 同步 SQLite assets），标记应被删除。

    这是原 test_2 的拆分：History 损坏不影响恢复标记处理。

    验证：
    - failed >= 1（History JSON 损坏）
    - recovered >= 1（Manifest 正常，恢复成功）
    - 标记文件已删除
    - SQLite assets 已同步
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 损坏 History JSON 文件（Manifest 保持正常）
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        with open(history_path, "w", encoding="utf-8") as f:
            f.write("{ corrupted json content !!!")

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # History 损坏 → failed >= 1
        assert result.get("failed", 0) >= 1, (
            "History JSON 损坏应导致 failed >= 1"
        )

        # Manifest 正常 → 恢复成功
        assert result.get("recovered", 0) >= 1, (
            "Manifest 正常时恢复应成功，recovered >= 1"
        )

        # 标记文件已删除（恢复成功）
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is None, "恢复成功后标记应已删除"

        # SQLite assets 已同步
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "architecture"

        print("✅ T16：History 损坏 + Manifest 正常 → 恢复成功")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T17: Manifest 缺失但 History 正常 → 恢复应失败（拆分原 test_2）
# ============================================================================

def test_T17_manifest_missing_history_ok_recovery_fails():
    """
    Manifest 文件缺失但 History JSON 正常时，恢复必须失败且标记保留。

    这是原 test_2 的拆分：Manifest 缺失导致恢复失败，与 History 是否正常无关。

    验证：
    - recovery_failed >= 1（Manifest 缺失）
    - recovered == 0
    - 标记文件仍然存在
    - SQLite assets 仍为旧值
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 删除 Manifest 文件（History 保持正常）
        os.remove(manifest_path)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # Manifest 缺失 → recovery_failed
        assert result.get("recovery_failed", 0) >= 1, (
            "Manifest 缺失应导致 recovery_failed >= 1"
        )
        assert result.get("recovered", 0) == 0, (
            "Manifest 缺失时 recovered 应为 0"
        )

        # 标记保留
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is not None, "Manifest 缺失时标记必须保留"

        # SQLite assets 仍为旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "other"

        print("✅ T17：Manifest 缺失 + History 正常 → 恢复失败，标记保留")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_T11_asset_not_in_sqlite_recovery_fails,
        test_T12_update_rowcount_zero_marker_preserved,
        test_T13_delete_failure_reports_cleanup_failed,
        test_T14_corrupted_marker_discovered_and_reported,
        test_T15_manifest_asset_id_mismatch_recovery_fails,
        test_T15b_manifest_not_dict_recovery_fails,
        test_T15c_manifest_classification_not_dict_recovery_fails,
        test_T16_history_corrupted_manifest_ok_recovery_succeeds,
        test_T17_manifest_missing_history_ok_recovery_fails,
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
    print(f"P1 Follow-up 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
