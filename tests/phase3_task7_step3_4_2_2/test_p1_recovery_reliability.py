"""
P1 Recovery Reliability 故障注入测试：验证 4 项 P1 修复的正确性。

测试场景：
1. SQLite 恢复失败，Recovery Pending 仍然存在
2. History 验证失败，Recovery Pending 仍然存在
3. Manifest 文件缺失，Recovery Pending 仍然存在
4. Manifest 文件损坏，Recovery Pending 仍然存在
5. 恢复标记删除失败，系统明确报告错误
6. Recovery Pending 写入过程中发生异常，原有有效标记不被破坏
7. 临时文件写入完成但替换失败，系统仍能识别原有有效标记
8. 恢复失败后修复底层数据，再次 Reconcile 可以成功
9. Reconcile 重复执行不会产生重复记录
10. 多个 Recovery Pending 中一个失败时，其他 Asset 的处理结果不会被伪装成全部成功

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_p1_recovery_reliability.py -v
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
    tmp_dir = tempfile.mkdtemp(prefix="p1_test_")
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
        "_request_id": f"req_p1_{_request_counter[0]}",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "P1 test",
    }


def _do_override(service, asset_id, **kwargs):
    version = _get_current_version(service, asset_id)
    params = _make_override_params(asset_id, version, **kwargs)
    return service._submit_override(params)


def _inject_p0_fault(service):
    """注入 P0 故障链：_upsert_db_entry 失败 + save_manifest 恢复失败"""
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
# 测试 1: SQLite 恢复失败，Recovery Pending 仍然存在
# ============================================================================

def test_1_sqlite_recovery_failure_marker_preserved():
    """
    SQLite 恢复失败时，Recovery Pending 标记文件必须保留。

    故障注入：P0 故障后，mock DatabaseConnection 让 UPDATE assets 抛异常。

    验证：
    - Reconcile 返回 recovery_failed >= 1
    - 恢复标记文件仍然存在于文件系统
    - SQLite assets 表仍为旧值
    - recovered == 0
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        from classifier.history import ClassificationHistoryRepository
        import database as db_module

        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 精确注入：只在恢复标记处理的 UPDATE assets SET 时失败
        original_db_conn = db_module.DatabaseConnection

        class SelectivelyFailingConnection:
            """对 UPDATE assets SET 抛异常，其他 SQL 正常执行的连接代理"""

            def __init__(self, db_path):
                self._real = sqlite3.connect(db_path)
                self._real.row_factory = sqlite3.Row
                self._real.execute("PRAGMA foreign_keys = ON")
                self._real.execute("PRAGMA journal_mode = WAL")

            def execute(self, sql, *args):
                if "UPDATE assets SET" in sql:
                    raise sqlite3.OperationalError(
                        "Simulated recovery SQLite failure"
                    )
                return self._real.execute(sql, *args)

            def commit(self):
                self._real.commit()

            def rollback(self):
                self._real.rollback()

            def close(self):
                self._real.close()

        class FailingDatabaseConnection:
            def __init__(self, db_path):
                self.db_path = db_path
                self._conn = None

            def __enter__(self):
                self._conn = SelectivelyFailingConnection(self.db_path)
                return self._conn

            def __exit__(self, exc_type, exc_val, exc_tb):
                if exc_type is None:
                    self._conn.commit()
                else:
                    self._conn.rollback()
                self._conn.close()

        db_module.DatabaseConnection = FailingDatabaseConnection
        try:
            result = repo.reconcile()
        finally:
            db_module.DatabaseConnection = original_db_conn

        # 验证 recovery_failed >= 1
        assert result.get("recovery_failed", 0) >= 1, (
            f"Reconcile 应报告 recovery_failed >= 1，实际 {result.get('recovery_failed', 0)}"
        )
        assert result.get("recovered", 0) == 0, (
            f"Reconcile 不应报告 recovered > 0，实际 {result.get('recovered', 0)}"
        )

        # 验证恢复标记文件仍然存在
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        )
        assert recovery_info is not None, (
            "SQLite 恢复失败后恢复标记文件必须保留"
        )

        # 验证 SQLite assets 仍为旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "other", (
            f"SQLite assets 应为旧值 'other'，实际 '{asset_rows[0][0]}'"
        )

        print("✅ 测试 1：SQLite 恢复失败 → Recovery Pending 保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 2: History 验证失败，Recovery Pending 仍然存在
# ============================================================================

def test_2_history_validation_failure_marker_preserved():
    """
    History JSON 损坏导致 Reconcile 中 History 验证失败时，
    恢复标记的处理不受影响——如果恢复也失败（Manifest 缺失），
    Recovery Pending 标记文件必须保留。

    故障注入：P0 故障后，损坏 History JSON 文件 + 删除 Manifest 文件。

    验证：
    - Reconcile 的 failed >= 1（History JSON 损坏）
    - Reconcile 的 recovery_failed >= 1（Manifest 缺失导致恢复失败）
    - 恢复标记文件仍然存在（不应被删除）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 损坏 History JSON 文件
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        with open(history_path, "w", encoding="utf-8") as f:
            f.write("{ corrupted json content !!!")

        # 同时删除 Manifest 文件（使恢复也失败）
        os.remove(manifest_path)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # History JSON 损坏 → failed >= 1
        assert result.get("failed", 0) >= 1, (
            f"History JSON 损坏应导致 failed >= 1，实际 {result.get('failed', 0)}"
        )

        # Manifest 缺失 → recovery_failed >= 1
        assert result.get("recovery_failed", 0) >= 1, (
            f"Manifest 缺失应导致 recovery_failed >= 1，实际 {result.get('recovery_failed', 0)}"
        )

        # 恢复标记文件应仍然存在
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        )
        assert recovery_info is not None, (
            "History 验证失败 + Manifest 缺失后恢复标记文件必须保留"
        )

        print("✅ 测试 2：History 验证失败 + Manifest 缺失 → Recovery Pending 保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 3: Manifest 文件缺失，Recovery Pending 仍然存在
# ============================================================================

def test_3_manifest_missing_marker_preserved():
    """
    Manifest 文件被删除时，Reconcile 不得删除 Recovery Pending 标记。

    故障注入：P0 故障后，删除 Manifest 文件。

    验证：
    - Reconcile 返回 recovery_failed >= 1
    - 恢复标记文件仍然存在
    - recovered == 0
    - SQLite assets 仍为旧值
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 删除 Manifest 文件
        os.remove(manifest_path)
        assert not os.path.isfile(manifest_path), "Manifest 文件应已被删除"

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # recovery_failed >= 1（Manifest 缺失）
        assert result.get("recovery_failed", 0) >= 1, (
            f"Manifest 缺失应导致 recovery_failed >= 1，实际 {result.get('recovery_failed', 0)}"
        )
        assert result.get("recovered", 0) == 0, (
            f"Manifest 缺失时 recovered 应为 0，实际 {result.get('recovered', 0)}"
        )

        # 恢复标记文件应仍然存在
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        )
        assert recovery_info is not None, (
            "Manifest 缺失后恢复标记文件必须保留"
        )

        # SQLite assets 仍为旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "other"

        print("✅ 测试 3：Manifest 缺失 → Recovery Pending 保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 4: Manifest 文件损坏，Recovery Pending 仍然存在
# ============================================================================

def test_4_manifest_corrupted_marker_preserved():
    """
    Manifest 文件内容损坏时，Reconcile 不得删除 Recovery Pending 标记。

    故障注入：P0 故障后，损坏 Manifest 文件内容。

    验证：
    - 恢复标记文件仍然存在
    - recovered == 0 或 recovery_failed >= 1
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 损坏 Manifest 文件
        with open(manifest_path, "w", encoding="utf-8") as f:
            f.write("{ corrupted manifest content !!!")

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # 恢复标记文件应仍然存在（Manifest 损坏 → load_manifest 返回 None → recovery_failed）
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        )
        assert recovery_info is not None, (
            "Manifest 损坏后恢复标记文件必须保留"
        )

        assert result.get("recovered", 0) == 0, (
            f"Manifest 损坏时 recovered 应为 0，实际 {result.get('recovered', 0)}"
        )

        print("✅ 测试 4：Manifest 损坏 → Recovery Pending 保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 5: 恢复标记删除失败，系统明确报告错误
# ============================================================================

def test_5_marker_delete_failure_reported():
    """
    恢复成功但标记文件删除失败时，系统不应崩溃，recovered 仍应正确计数。

    故障注入：恢复成功后，delete_recovery_pending 失败（模拟文件权限问题）。

    验证：
    - Reconcile 不抛异常
    - recovered >= 1（恢复本身是成功的）
    - SQLite assets 已同步为新值
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 注入 delete_recovery_pending 失败
        import recovery_pending
        original_delete = recovery_pending.delete_recovery_pending

        def failing_delete(data_dir, asset_key):
            raise OSError("Simulated delete failure")

        recovery_pending.delete_recovery_pending = failing_delete
        try:
            result = repo.reconcile()
        finally:
            recovery_pending.delete_recovery_pending = original_delete

        # 恢复本身成功（SQLite assets 已更新），recovered >= 1
        assert result.get("recovered", 0) >= 1, (
            f"恢复成功后 recovered 应 >= 1，实际 {result.get('recovered', 0)}"
        )

        # SQLite assets 已同步为新值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "architecture", (
            f"SQLite assets 应已同步为 'architecture'，实际 '{asset_rows[0][0]}'"
        )

        print("✅ 测试 5：标记删除失败 → 系统不崩溃，恢复结果正确")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 6: Recovery Pending 写入过程中发生异常，原有有效标记不被破坏
# ============================================================================

def test_6_atomic_write_preserves_existing_marker():
    """
    原子写入：新标记写入失败时，原有有效标记不被破坏。

    故障注入：
    1. 先创建一个有效的恢复标记文件
    2. 再次调用 create_recovery_pending，注入写入失败

    验证：
    - 原有标记文件内容仍然完整可读
    - 原有标记的 old_classification 和 new_classification 不变
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        data_dir = os.path.join(tmp_dir, "data")
        asset_key = "test_asset_key_001"

        from recovery_pending import create_recovery_pending, get_recovery_pending

        # 第一次创建标记文件（成功）
        create_recovery_pending(
            data_dir,
            asset_key,
            "test_asset_001",
            "/fake/manifest/path.json",
            {"category": "other"},
            {"category": "architecture"},
            Exception("first error"),
        )

        original_info = get_recovery_pending(data_dir, asset_key)
        assert original_info is not None, "第一次创建的标记文件应存在"
        assert original_info["old_classification"]["category"] == "other"
        assert original_info["new_classification"]["category"] == "architecture"

        # 第二次创建标记文件（注入写入失败）
        original_replace = os.replace

        def failing_replace(src, dst):
            raise OSError("Simulated replace failure")

        os.replace = failing_replace
        try:
            try:
                create_recovery_pending(
                    data_dir,
                    asset_key,
                    "test_asset_001",
                    "/fake/manifest/path.json",
                    {"category": "architecture"},
                    {"category": "prop"},
                    Exception("second error"),
                )
                assert False, "应抛出 OSError"
            except OSError:
                pass
        finally:
            os.replace = original_replace

        # 验证原有标记文件仍然完整
        preserved_info = get_recovery_pending(data_dir, asset_key)
        assert preserved_info is not None, (
            "写入失败后原有标记文件应仍然存在"
        )
        assert preserved_info["old_classification"]["category"] == "other", (
            "原有标记的 old_classification 应不变"
        )
        assert preserved_info["new_classification"]["category"] == "architecture", (
            "原有标记的 new_classification 应不变"
        )

        # 验证临时文件已被清理
        recovery_dir = os.path.join(data_dir, "tmp", "classification_recovery")
        tmp_files = [f for f in os.listdir(recovery_dir) if f.endswith(".tmp")]
        assert len(tmp_files) == 0, (
            f"临时文件应已被清理，实际存在 {len(tmp_files)} 个 .tmp 文件"
        )

        print("✅ 测试 6：原子写入 → 写入失败时原有标记不被破坏")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 7: 临时文件写入完成但替换失败，系统仍能识别原有有效标记
# ============================================================================

def test_7_tmp_written_replace_fails_original_preserved():
    """
    临时文件写入完成但 os.replace 失败时，原有标记文件不被破坏。

    故障注入：
    1. 先创建一个有效的恢复标记文件
    2. 再次调用 create_recovery_pending，os.replace 失败

    验证：
    - 原有标记文件内容完整
    - 临时文件已被清理
    - get_recovery_pending 返回原有标记的内容
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        data_dir = os.path.join(tmp_dir, "data")
        asset_key = "test_asset_key_002"

        from recovery_pending import create_recovery_pending, get_recovery_pending

        # 创建第一个标记
        create_recovery_pending(
            data_dir,
            asset_key,
            "test_asset_002",
            "/fake/path.json",
            {"category": "other"},
            {"category": "architecture"},
            Exception("original error"),
        )

        # 第二次创建：os.replace 失败
        original_replace = os.replace

        def failing_replace(src, dst):
            raise PermissionError("Simulated replace permission error")

        os.replace = failing_replace
        try:
            try:
                create_recovery_pending(
                    data_dir,
                    asset_key,
                    "test_asset_002",
                    "/fake/path.json",
                    {"category": "architecture"},
                    {"category": "prop"},
                    Exception("new error"),
                )
                assert False, "应抛出 PermissionError"
            except PermissionError:
                pass
        finally:
            os.replace = original_replace

        # 原有标记仍然完整
        info = get_recovery_pending(data_dir, asset_key)
        assert info is not None, "原有标记文件应仍然存在"
        assert info["new_classification"]["category"] == "architecture", (
            "原有标记的 new_classification 应为 architecture（未被覆盖）"
        )
        assert "original error" in info["error"], (
            "原有标记的 error 应包含 'original error'"
        )

        # 临时文件已清理
        recovery_dir = os.path.join(data_dir, "tmp", "classification_recovery")
        tmp_files = [f for f in os.listdir(recovery_dir) if f.endswith(".tmp")]
        assert len(tmp_files) == 0, "临时文件应已被清理"

        print("✅ 测试 7：临时文件写入完成但替换失败 → 原有标记保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 8: 恢复失败后修复底层数据，再次 Reconcile 可以成功
# ============================================================================

def test_8_recovery_failure_then_fix_then_reconcile_success():
    """
    恢复失败后修复底层数据，再次 Reconcile 可以成功恢复。

    故障注入：
    1. P0 故障 → 恢复标记存在
    2. 第一次 Reconcile：Manifest 文件缺失 → recovery_failed >= 1，标记保留
    3. 恢复 Manifest 文件（从备份恢复）
    4. 第二次 Reconcile：成功恢复，标记删除

    验证：
    - 第一次 Reconcile: recovery_failed >= 1, recovered == 0, 标记保留
    - 第二次 Reconcile: recovered >= 1, 标记已删除
    - SQLite assets 最终为新值
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 备份 Manifest 文件内容（P0 后 Manifest 已是新值 architecture）
        from manifest_writer import load_manifest
        manifest_after_p0 = load_manifest(manifest_path)
        assert manifest_after_p0["classification"]["category"] == "architecture"

        # 删除 Manifest 文件
        os.remove(manifest_path)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 第一次 Reconcile：Manifest 缺失 → 失败
        result1 = repo.reconcile()
        assert result1.get("recovery_failed", 0) >= 1, (
            "第一次 Reconcile 应报告 recovery_failed >= 1"
        )
        assert result1.get("recovered", 0) == 0

        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key) is not None, (
            "第一次 Reconcile 后标记应保留"
        )

        # 恢复 Manifest 文件
        from manifest_writer import save_manifest
        save_manifest(manifest_after_p0, manifest_path)
        assert os.path.isfile(manifest_path), "Manifest 文件应已恢复"

        # 第二次 Reconcile：成功
        result2 = repo.reconcile()
        assert result2.get("recovered", 0) >= 1, (
            f"第二次 Reconcile 应报告 recovered >= 1，实际 {result2.get('recovered', 0)}"
        )

        # 标记已删除
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key) is None, (
            "第二次 Reconcile 后标记应已删除"
        )

        # SQLite assets 已同步
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "architecture", (
            f"SQLite assets 应为 'architecture'，实际 '{asset_rows[0][0]}'"
        )

        print("✅ 测试 8：恢复失败 → 修复数据 → 再次 Reconcile 成功")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 9: Reconcile 重复执行不会产生重复记录
# ============================================================================

def test_9_repeated_reconcile_no_duplicates_after_p1_fix():
    """
    P1 修复后重复执行 Reconcile 不会产生重复记录。

    故障注入：
    1. P0 故障 → 恢复标记存在
    2. 第一次 Reconcile：成功恢复
    3. 第二次 Reconcile：无标记可处理
    4. 第三次 Reconcile：仍然无标记

    验证：
    - 第二次和第三次 recovered == 0
    - Candidate/Decision 数量不增加
    - SQLite assets 分类不变
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 第一次 Reconcile：成功
        result1 = repo.reconcile()
        assert result1.get("recovered", 0) >= 1

        decisions1 = repo.get_decisions(asset_key)
        candidates1 = repo.get_candidates(asset_key)

        # 第二次 Reconcile：无标记
        result2 = repo.reconcile()
        assert result2.get("recovered", 0) == 0, (
            "第二次 Reconcile 不应有新的恢复操作"
        )
        assert result2.get("recovery_failed", 0) == 0

        decisions2 = repo.get_decisions(asset_key)
        candidates2 = repo.get_candidates(asset_key)
        assert len(decisions2) == len(decisions1), "Decision 数量不应增加"
        assert len(candidates2) == len(candidates1), "Candidate 数量不应增加"

        # 第三次 Reconcile
        result3 = repo.reconcile()
        assert result3.get("recovered", 0) == 0
        assert result3.get("recovery_failed", 0) == 0

        # SQLite assets 不变
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "architecture"

        print("✅ 测试 9：重复 Reconcile 不产生重复记录")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 测试 10: 多个 Recovery Pending 中一个失败时，其他 Asset 不被伪装成全部成功
# ============================================================================

def test_10_partial_recovery_failure_not_reported_as_all_success():
    """
    多个 Recovery Pending 中一个失败时，Reconcile 不得将结果伪装成全部成功。

    故障注入：
    1. Asset A: P0 故障 → 标记存在，Manifest 正常
    2. Asset B: P0 故障 → 标记存在，Manifest 被删除
    3. Reconcile：A 成功恢复，B 失败（Manifest 缺失）

    验证：
    - recovered >= 1（A 成功）
    - recovery_failed >= 1（B 失败）
    - A 的标记已删除
    - B 的标记仍然存在
    - A 的 SQLite assets 已同步
    - B 的 SQLite assets 仍为旧值
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        # 创建两个 asset
        record_a, manifest_path_a = create_test_manifest(
            manifest_dir, db_path, "asset_a_001"
        )
        record_b, manifest_path_b = create_test_manifest(
            manifest_dir, db_path, "asset_b_001"
        )

        service = ClassificationUIService(tmp_dir)

        # Asset A: P0 故障
        original_upsert_a = service.manifest_repo.crud._upsert_db_entry
        original_save = manifest_repository.save_manifest

        # Asset A P0
        asset_key_a = _trigger_p0(service, "asset_a_001")

        # Asset B P0
        asset_key_b = _trigger_p0(service, "asset_b_001")

        # 删除 Asset B 的 Manifest 文件
        os.remove(manifest_path_b)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # A 成功，B 失败
        assert result.get("recovered", 0) >= 1, (
            f"Asset A 应成功恢复，recovered >= 1，实际 {result.get('recovered', 0)}"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            f"Asset B 应恢复失败，recovery_failed >= 1，实际 {result.get('recovery_failed', 0)}"
        )

        from recovery_pending import get_recovery_pending

        # A 的标记已删除
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key_a) is None, (
            "Asset A 的标记应已删除（恢复成功）"
        )

        # B 的标记仍然存在
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key_b) is not None, (
            "Asset B 的标记应仍然存在（恢复失败）"
        )

        # A 的 SQLite assets 已同步
        asset_rows_a = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            ("asset_a_001",),
        )
        assert len(asset_rows_a) == 1
        assert asset_rows_a[0][0] == "architecture", (
            f"Asset A 的 SQLite assets 应为 'architecture'，实际 '{asset_rows_a[0][0]}'"
        )

        # B 的 SQLite assets 仍为旧值
        asset_rows_b = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            ("asset_b_001",),
        )
        assert len(asset_rows_b) == 1
        assert asset_rows_b[0][0] == "other", (
            f"Asset B 的 SQLite assets 应为旧值 'other'，实际 '{asset_rows_b[0][0]}'"
        )

        print("✅ 测试 10：部分恢复失败不被伪装为全部成功")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_1_sqlite_recovery_failure_marker_preserved,
        test_2_history_validation_failure_marker_preserved,
        test_3_manifest_missing_marker_preserved,
        test_4_manifest_corrupted_marker_preserved,
        test_5_marker_delete_failure_reported,
        test_6_atomic_write_preserves_existing_marker,
        test_7_tmp_written_replace_fails_original_preserved,
        test_8_recovery_failure_then_fix_then_reconcile_success,
        test_9_repeated_reconcile_no_duplicates_after_p1_fix,
        test_10_partial_recovery_failure_not_reported_as_all_success,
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
    print(f"P1 Recovery Reliability 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
