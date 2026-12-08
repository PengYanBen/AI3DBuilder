"""
Final Reliability Follow-up 故障注入测试。

测试场景：
T18: 损坏 Recovery Pending 时调用 _get_classification_detail()，不得抛出 UnboundLocalError
T19: Recovery Pending 内容为合法 JSON 数组（结构损坏）
T20: Recovery Pending 内容为合法 JSON 字符串或 null（结构损坏）
T21: Recovery Pending 缺少必需字段（结构损坏）
T22: Recovery Pending 字段类型错误（结构损坏）
T23: Manifest confidence 为字符串时不得误报恢复成功
T24: Manifest needs_review 类型错误时不得误报恢复成功
T25: Recovery Pending 创建时发生 OSError，原始 ManifestRecoveryError 和创建失败错误均能追踪
T26: 创建标记失败后，系统明确报告无法自动恢复（无标记文件存在）

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_final_followup.py -v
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

from classification_ui_service import (
    ClassificationUIService,
    _RecoveryMarkerCreationError,
)
from database import init_database
from manifest_repository import ManifestRecoveryError
import manifest_repository


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="final_fu_test_")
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
        "_request_id": f"req_final_{_request_counter[0]}",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "Final follow-up test",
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


def _get_recovery_dir(tmp_dir):
    return os.path.join(
        tmp_dir, "data", "tmp", "classification_recovery"
    )


# ============================================================================
# T18: 损坏 Recovery Pending 时调用 _get_classification_detail()，
#      不得抛出 UnboundLocalError
# ============================================================================

def test_T18_corrupted_marker_no_unbound_local_error():
    """
    损坏 Recovery Pending 文件时调用 _get_classification_detail()，
    不得抛出 UnboundLocalError，应正常返回分类详情，
    并包含 recovery_corrupted=true 和错误信息。

    故障注入：
    1. P0 故障 → 标记存在
    2. 手动损坏标记文件内容（JSON 语法错误）
    3. 调用 _get_classification_detail()

    验证：
    - 不抛出 UnboundLocalError 或任何异常
    - 返回结果包含 recovery_corrupted=true
    - 返回结果包含 recovery_corrupted_error
    - 返回结果包含正常的 asset_id、current、candidates 等字段
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 损坏标记文件
        recovery_dir = _get_recovery_dir(tmp_dir)
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")
        with open(marker_path, "w", encoding="utf-8") as f:
            f.write("{ corrupted json !!!")

        # 调用 _get_classification_detail，不得抛出异常
        result = service._get_classification_detail({"asset_id": asset_id})

        # 正常返回分类详情
        assert result is not None, "应正常返回结果"
        assert result.get("asset_id") == asset_id
        assert "current" in result, "应包含 current 字段"
        assert "candidates" in result, "应包含 candidates 字段"
        assert "decisions" in result, "应包含 decisions 字段"
        assert "events" in result, "应包含 events 字段"

        # 损坏标记信息
        assert result.get("recovery_corrupted") is True, (
            "应包含 recovery_corrupted=true"
        )
        assert result.get("recovery_corrupted_error"), (
            "应包含 recovery_corrupted_error 错误信息"
        )

        print("✅ T18：损坏标记 → _get_classification_detail 正常返回，"
              "无 UnboundLocalError")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T19: Recovery Pending 内容为合法 JSON 数组（结构损坏）
# ============================================================================

def test_T19_recovery_pending_json_array_structure_corrupted():
    """
    Recovery Pending 文件内容为合法 JSON 数组时，
    属于结构损坏（不是 JSON 语法错误），必须被 Reconcile 发现并报告。

    故障注入：
    1. P0 故障 → 标记存在
    2. 将标记文件内容改为合法 JSON 数组 [1, 2, 3]
    3. Reconcile → get_all_recovery_pending → 结构验证失败 → corrupted_list

    验证：
    - corrupted_markers >= 1
    - 损坏的标记文件不被删除
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        # 将标记文件内容改为合法 JSON 数组
        recovery_dir = _get_recovery_dir(tmp_dir)
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")
        with open(marker_path, "w", encoding="utf-8") as f:
            json.dump([1, 2, 3], f)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("corrupted_markers", 0) >= 1, (
            f"JSON 数组属于结构损坏，corrupted_markers >= 1，"
            f"实际 {result.get('corrupted_markers', 0)}"
        )

        # 损坏的标记文件不被删除
        assert os.path.isfile(marker_path), (
            "结构损坏的标记文件不应被删除"
        )

        print("✅ T19：Recovery Pending 为 JSON 数组 → 结构损坏，被报告")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T20: Recovery Pending 内容为合法 JSON 字符串或 null（结构损坏）
# ============================================================================

def test_T20_recovery_pending_json_string_null_structure_corrupted():
    """
    Recovery Pending 文件内容为合法 JSON 字符串或 null 时，
    属于结构损坏，必须被 Reconcile 发现并报告。

    故障注入：
    1. P0 故障 → 标记存在
    2. 将标记文件内容改为 JSON 字符串 "hello"
    3. Reconcile → 结构验证失败 → corrupted_list
    4. 将标记文件内容改为 JSON null
    5. Reconcile → 结构验证失败 → corrupted_list

    验证：
    - 两种情况 corrupted_markers >= 1
    - 损坏的标记文件不被删除
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        # --- 子测试 1: JSON 字符串 ---
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        recovery_dir = _get_recovery_dir(tmp_dir)
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")

        # JSON 字符串
        with open(marker_path, "w", encoding="utf-8") as f:
            json.dump("hello world", f)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("corrupted_markers", 0) >= 1, (
            f"JSON 字符串属于结构损坏，corrupted_markers >= 1，"
            f"实际 {result.get('corrupted_markers', 0)}"
        )
        assert os.path.isfile(marker_path), "标记文件不应被删除"

        print("✅ T20a：Recovery Pending 为 JSON 字符串 → 结构损坏")
    finally:
        cleanup_test_env(tmp_dir)

    # --- 子测试 2: JSON null ---
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        recovery_dir = _get_recovery_dir(tmp_dir)
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")

        # JSON null
        with open(marker_path, "w", encoding="utf-8") as f:
            json.dump(None, f)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("corrupted_markers", 0) >= 1, (
            f"JSON null 属于结构损坏，corrupted_markers >= 1，"
            f"实际 {result.get('corrupted_markers', 0)}"
        )
        assert os.path.isfile(marker_path), "标记文件不应被删除"

        print("✅ T20b：Recovery Pending 为 JSON null → 结构损坏")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T21: Recovery Pending 缺少必需字段（结构损坏）
# ============================================================================

def test_T21_recovery_pending_missing_required_field():
    """
    Recovery Pending 文件 JSON 解析成功但缺少必需字段时，
    属于结构损坏，必须被 Reconcile 发现并报告。

    故障注入：
    1. P0 故障 → 标记存在
    2. 将标记文件内容改为缺少 asset_id 字段的 JSON dict
    3. Reconcile → 结构验证失败 → corrupted_list

    验证：
    - corrupted_markers >= 1
    - 损坏的标记文件不被删除
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        recovery_dir = _get_recovery_dir(tmp_dir)
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")

        # 缺少 asset_id 字段
        incomplete_data = {
            "asset_key": asset_key,
            "manifest_path": manifest_path,
            "old_classification": {},
            "new_classification": {},
            "error": "test error",
            "created_at": "2026-01-01T00:00:00Z",
        }
        with open(marker_path, "w", encoding="utf-8") as f:
            json.dump(incomplete_data, f)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("corrupted_markers", 0) >= 1, (
            f"缺少必需字段属于结构损坏，corrupted_markers >= 1，"
            f"实际 {result.get('corrupted_markers', 0)}"
        )
        assert os.path.isfile(marker_path), "标记文件不应被删除"

        print("✅ T21：Recovery Pending 缺少必需字段 → 结构损坏")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T22: Recovery Pending 字段类型错误（结构损坏）
# ============================================================================

def test_T22_recovery_pending_field_type_error():
    """
    Recovery Pending 文件 JSON 解析成功但字段类型错误时，
    属于结构损坏，必须被 Reconcile 发现并报告。

    故障注入：
    1. P0 故障 → 标记存在
    2. 将标记文件中 asset_id 改为数字（类型错误）
    3. Reconcile → 结构验证失败 → corrupted_list

    验证：
    - corrupted_markers >= 1
    - 损坏的标记文件不被删除
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = _trigger_p0(service, asset_id)

        recovery_dir = _get_recovery_dir(tmp_dir)
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")

        # asset_id 类型错误（数字而非字符串）
        type_error_data = {
            "asset_key": asset_key,
            "asset_id": 12345,
            "manifest_path": manifest_path,
            "old_classification": {},
            "new_classification": {},
            "error": "test error",
            "created_at": "2026-01-01T00:00:00Z",
        }
        with open(marker_path, "w", encoding="utf-8") as f:
            json.dump(type_error_data, f)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("corrupted_markers", 0) >= 1, (
            f"字段类型错误属于结构损坏，corrupted_markers >= 1，"
            f"实际 {result.get('corrupted_markers', 0)}"
        )
        assert os.path.isfile(marker_path), "标记文件不应被删除"

        print("✅ T22：Recovery Pending 字段类型错误 → 结构损坏")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T23: Manifest confidence 为字符串时不得误报恢复成功
# ============================================================================

def test_T23_manifest_confidence_string_recovery_fails():
    """
    Manifest 中 classification.confidence 为字符串时，
    不得误报恢复成功，恢复必须失败且标记保留。

    故障注入：
    1. P0 故障 → 标记存在
    2. 修改 Manifest 中 confidence 为字符串 "0.9"
    3. Reconcile → confidence 类型验证失败 → recovery_failed

    验证：
    - recovery_failed >= 1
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

        # 修改 Manifest 中 confidence 为字符串
        from manifest_writer import load_manifest, save_manifest
        manifest = load_manifest(manifest_path)
        manifest["classification"]["confidence"] = "0.9"
        save_manifest(manifest, manifest_path)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("recovered", 0) == 0, (
            "confidence 为字符串时 recovered 应为 0"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            "confidence 为字符串时 recovery_failed >= 1"
        )

        # 标记保留
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is not None, "confidence 为字符串时标记必须保留"

        # SQLite assets 仍为旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "other", (
            "SQLite assets 应仍为旧值 'other'"
        )

        print("✅ T23：Manifest confidence 为字符串 → 恢复失败，标记保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T24: Manifest needs_review 类型错误时不得误报恢复成功
# ============================================================================

def test_T24_manifest_needs_review_type_error_recovery_fails():
    """
    Manifest 中 classification.needs_review 类型错误（非 bool）时，
    不得误报恢复成功，恢复必须失败且标记保留。

    故障注入：
    1. P0 故障 → 标记存在
    2. 修改 Manifest 中 needs_review 为字符串 "yes"
    3. Reconcile → needs_review 类型验证失败 → recovery_failed

    验证：
    - recovery_failed >= 1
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

        # 修改 Manifest 中 needs_review 为字符串
        from manifest_writer import load_manifest, save_manifest
        manifest = load_manifest(manifest_path)
        manifest["classification"]["needs_review"] = "yes"
        save_manifest(manifest, manifest_path)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("recovered", 0) == 0, (
            "needs_review 类型错误时 recovered 应为 0"
        )
        assert result.get("recovery_failed", 0) >= 1, (
            "needs_review 类型错误时 recovery_failed >= 1"
        )

        # 标记保留
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        ) is not None, "needs_review 类型错误时标记必须保留"

        # SQLite assets 仍为旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "other", (
            "SQLite assets 应仍为旧值 'other'"
        )

        print("✅ T24：Manifest needs_review 类型错误 → 恢复失败，标记保留")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T25: Recovery Pending 创建时发生 OSError，原始 ManifestRecoveryError
#      和创建失败错误均能追踪
# ============================================================================

def test_T25_recovery_pending_creation_oserror_both_errors_tracked():
    """
    ManifestRecoveryError 发生后，create_recovery_pending 也失败时，
    原始 ManifestRecoveryError 和标记创建错误必须都能追踪。

    故障注入：
    1. mock _upsert_db_entry 失败 + save_manifest 恢复失败 → ManifestRecoveryError
    2. mock create_recovery_pending 抛出 OSError
    3. _submit_override → _RecoveryMarkerCreationError

    验证：
    - 抛出 _RecoveryMarkerCreationError（不是 ManifestRecoveryError 或 OSError）
    - original_error 是 ManifestRecoveryError
    - marker_error 是 OSError
    - asset_id 和 asset_key 可追踪
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)

        # 注入 P0 故障
        original_upsert, original_save = _inject_p0_fault(service)

        # 注入 create_recovery_pending 失败
        import recovery_pending
        original_create = recovery_pending.create_recovery_pending

        def failing_create(*args, **kwargs):
            raise OSError("Simulated marker creation failure")

        recovery_pending.create_recovery_pending = failing_create

        version = _get_current_version(service, asset_id)
        try:
            service._submit_override(_make_override_params(asset_id, version))
            assert False, "应抛出 _RecoveryMarkerCreationError"
        except _RecoveryMarkerCreationError as e:
            # 原始 ManifestRecoveryError 可追踪
            assert isinstance(e.original_error, ManifestRecoveryError), (
                f"original_error 应为 ManifestRecoveryError，"
                f"实际 {type(e.original_error).__name__}"
            )
            # 标记创建错误可追踪
            assert isinstance(e.marker_error, OSError), (
                f"marker_error 应为 OSError，"
                f"实际 {type(e.marker_error).__name__}"
            )
            # asset_id 和 asset_key 可追踪
            assert e.asset_id == asset_id
            assert e.asset_key == service._get_asset_key(asset_id)
            # 错误消息包含两个错误的信息
            assert "ManifestRecoveryError" in str(e) or \
                   "SQLite sync failed" in str(e) or \
                   "Manifest recovery" in str(e), (
                "错误消息应包含原始 ManifestRecoveryError 信息"
            )
            assert "marker creation" in str(e).lower() or \
                   "OSError" in str(e), (
                "错误消息应包含标记创建错误信息"
            )
        finally:
            _restore_fault(service, original_upsert, original_save)
            recovery_pending.create_recovery_pending = original_create

        print("✅ T25：标记创建失败 → 两个错误均可追踪")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# T26: 创建标记失败后，系统明确报告无法自动恢复
# ============================================================================

def test_T26_no_marker_no_auto_recovery():
    """
    create_recovery_pending 失败后，无恢复标记文件存在。
    Reconcile 无法通过恢复标记发现跨存储不一致。
    系统必须明确报告：无标记文件，无法自动恢复。

    故障注入：
    1. P0 故障 + create_recovery_pending 失败 → 无标记文件
    2. Manifest 已是新值，SQLite assets 仍是旧值
    3. Reconcile → 无恢复标记可处理 → recovered=0, recovery_failed=0

    验证：
    - 无恢复标记文件存在
    - Reconcile 的 recovered == 0, recovery_failed == 0
    - Manifest 中分类为新值（architecture）
    - SQLite assets 中分类为旧值（other）——跨存储不一致
    - 这种不一致无法通过 Reconcile 自动发现（因为没有标记文件）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)

        # 注入 P0 故障
        original_upsert, original_save = _inject_p0_fault(service)

        # 注入 create_recovery_pending 失败
        import recovery_pending
        original_create = recovery_pending.create_recovery_pending

        def failing_create(*args, **kwargs):
            raise OSError("Simulated marker creation failure")

        recovery_pending.create_recovery_pending = failing_create

        version = _get_current_version(service, asset_id)
        try:
            service._submit_override(_make_override_params(asset_id, version))
        except _RecoveryMarkerCreationError:
            pass  # 预期异常
        finally:
            _restore_fault(service, original_upsert, original_save)
            recovery_pending.create_recovery_pending = original_create

        asset_key = service._get_asset_key(asset_id)

        # 无恢复标记文件存在
        recovery_dir = _get_recovery_dir(tmp_dir)
        marker_path = os.path.join(recovery_dir, f"{asset_key}.json")
        assert not os.path.isfile(marker_path), (
            "标记创建失败后不应有标记文件"
        )

        # Manifest 已是新值
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture", (
            "Manifest 应已更新为新分类 'architecture'"
        )

        # SQLite assets 仍是旧值——跨存储不一致
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "other", (
            "SQLite assets 应仍为旧值 'other'——跨存储不一致"
        )

        # Reconcile 无法发现这种不一致（无标记文件）
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result.get("recovered", 0) == 0, (
            "无标记文件时 recovered 应为 0"
        )
        assert result.get("recovery_failed", 0) == 0, (
            "无标记文件时 recovery_failed 应为 0（没有标记可处理）"
        )
        assert result.get("corrupted_markers", 0) == 0, (
            "无标记文件时 corrupted_markers 应为 0"
        )

        # SQLite assets 仍然不一致
        asset_rows_after = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows_after[0][0] == "other", (
            "Reconcile 后 SQLite assets 仍为旧值——无法自动恢复"
        )

        print("✅ T26：无标记文件 → Reconcile 无法发现跨存储不一致，"
              "明确报告无法自动恢复")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 主入口
# ============================================================================

if __name__ == "__main__":
    tests = [
        test_T18_corrupted_marker_no_unbound_local_error,
        test_T19_recovery_pending_json_array_structure_corrupted,
        test_T20_recovery_pending_json_string_null_structure_corrupted,
        test_T21_recovery_pending_missing_required_field,
        test_T22_recovery_pending_field_type_error,
        test_T23_manifest_confidence_string_recovery_fails,
        test_T24_manifest_needs_review_type_error_recovery_fails,
        test_T25_recovery_pending_creation_oserror_both_errors_tracked,
        test_T26_no_marker_no_auto_recovery,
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
    print(f"Final Follow-up 测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
