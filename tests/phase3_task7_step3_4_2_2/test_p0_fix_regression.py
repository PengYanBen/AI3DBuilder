"""
P0 缺陷修复回归测试：覆盖用户要求的 10 项验证场景。

验证场景：
1. 正常 Override：三层数据一致
2. SQLite 更新失败，Manifest 恢复成功：状态正确
3. SQLite 更新失败，Manifest 恢复失败：系统明确记录未完成状态
4. History 不会静默丢失操作记录
5. Reconcile / Recovery 能够识别并处理未完成操作
6. 实例销毁并重建后，仍然能够识别未完成操作
7. 故障解除后，恢复流程可以成功完成
8. 恢复完成后，三层数据一致
9. 恢复完成后，可以正常执行下一次 Override
10. 重复执行 Recovery / Reconcile 不会产生重复记录或破坏一致性

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_p0_fix_regression.py -v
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
    tmp_dir = tempfile.mkdtemp(prefix="regression_test_")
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


def _make_override_params(asset_id, version, category="architecture",
                          subcategory="wall", role="structural_wall_segment"):
    _request_counter[0] += 1
    return {
        "asset_id": asset_id,
        "_request_id": f"req_regression_{_request_counter[0]}",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "Regression test",
    }


def _get_current_version(service, asset_id):
    manifest = service.manifest_repo.crud.read(asset_id)
    asset_key = service._get_asset_key(asset_id)
    return service._compute_current_version(asset_key, manifest)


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


# ============================================================================
# 验证场景 1：正常 Override — 三层数据一致
# ============================================================================

def test_scenario_1_normal_override_three_layers_consistent():
    """
    验证场景 1：正常 Override 操作后，Manifest、History JSON、SQLite 三层数据一致。

    - Manifest: classification 为新值
    - History JSON: 有对应的 Candidate + Decision
    - SQLite: Candidate + Decision + assets 表均为新值
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)
        _do_override(service, asset_id)

        # Manifest
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        # History JSON
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        candidates = repo.get_candidates(asset_key)
        assert len(decisions) == 1
        assert len(candidates) == 1
        assert decisions[0].resulting_classification.get("category") == "architecture"

        # SQLite
        cand_rows = query_sqlite(
            db_path,
            "SELECT category FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1
        assert cand_rows[0][0] == "architecture"

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 1

        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "architecture"

        print("✅ 场景 1：正常 Override — 三层数据一致")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 2：SQLite 更新失败，Manifest 恢复成功 — 状态正确
# ============================================================================

def test_scenario_2_sqlite_failure_manifest_recovery_success():
    """
    验证场景 2：SQLite 更新失败但 Manifest 恢复成功时，系统状态正确。

    - Manifest: 恢复到旧值（恢复成功）
    - History JSON: 回滚（Candidate + Decision 已删除）
    - SQLite: 旧值（_upsert_db_entry 失败，事务回滚）
    - 三层数据一致（旧值）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 故障注入：_upsert_db_entry 失败（但 save_manifest 成功，恢复也成功）
        original_upsert = service.manifest_repo.crud._upsert_db_entry
        service.manifest_repo.crud._upsert_db_entry = MagicMock(
            side_effect=sqlite3.OperationalError("Simulated SQLite failure")
        )

        exception_raised = False
        try:
            _do_override(service, asset_id)
        except sqlite3.OperationalError:
            exception_raised = True

        service.manifest_repo.crud._upsert_db_entry = original_upsert
        assert exception_raised, "SQLite 失败时应抛出异常"

        # Manifest: 旧值（恢复成功）
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "other", (
            "Manifest 应恢复到旧值 'other'（恢复成功）"
        )

        # History JSON: 回滚
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        if os.path.isfile(history_path):
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
            assert len(history.get("candidates", [])) == 0
            assert len(history.get("decisions", [])) == 0

        # SQLite assets: 旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "other"

        # 恢复标记文件不应存在（Manifest 恢复成功，不是 ManifestRecoveryError）
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key) is None

        print("✅ 场景 2：SQLite 失败 + Manifest 恢复成功 — 三层数据一致（旧值）")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 3：SQLite 更新失败，Manifest 恢复失败 — 系统明确记录未完成状态
# ============================================================================

def test_scenario_3_sqlite_failure_manifest_recovery_failure_records_pending():
    """
    验证场景 3：SQLite 更新失败且 Manifest 恢复也失败时，系统明确记录未完成状态。

    - ManifestRecoveryError 被抛出
    - Manifest: 新值（恢复失败）
    - History JSON: 保留 Candidate + Decision（不回滚）
    - SQLite assets: 旧值（_upsert_db_entry 失败）
    - 恢复标记文件: 存在，记录 old/new classification 和 error
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        original_upsert, original_save = _inject_p0_fault(service)
        version = _get_current_version(service, asset_id)

        error_raised = False
        try:
            service._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            error_raised = True

        _restore_fault(service, original_upsert, original_save)
        assert error_raised, "应抛出 ManifestRecoveryError"

        # Manifest: 新值
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        # History JSON: 保留
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1
        assert decisions[0].resulting_classification.get("category") == "architecture"

        # SQLite assets: 旧值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "other"

        # 恢复标记文件: 存在
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key)
        assert recovery_info is not None, "恢复标记文件应存在"
        assert recovery_info["old_classification"]["category"] == "other"
        assert recovery_info["new_classification"]["category"] == "architecture"
        assert "error" in recovery_info

        print("✅ 场景 3：SQLite 失败 + Manifest 恢复失败 — 系统明确记录未完成状态")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 4：History 不会静默丢失操作记录
# ============================================================================

def test_scenario_4_history_not_silently_lost():
    """
    验证场景 4：ManifestRecoveryError 后 History 不会静默丢失操作记录。

    - ManifestRecoveryError 发生后，History JSON 中仍保留 Candidate + Decision
    - SQLite 中仍保留 Candidate + Decision（先于 manifest update 写入）
    - _get_classification_detail 返回的 decisions 列表不为空
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        original_upsert, original_save = _inject_p0_fault(service)
        version = _get_current_version(service, asset_id)

        try:
            service._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            pass

        _restore_fault(service, original_upsert, original_save)

        # History JSON 保留
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        assert os.path.isfile(history_path)
        with open(history_path, "r", encoding="utf-8") as f:
            history = json.load(f)
        assert len(history.get("candidates", [])) == 1
        assert len(history.get("decisions", [])) == 1

        # SQLite 保留
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 1

        # _get_classification_detail 返回 decisions 不为空
        detail = service._get_classification_detail({"asset_id": asset_id})
        decisions = detail.get("decisions", [])
        assert len(decisions) == 1, (
            "_get_classification_detail 应返回 1 条 Decision（History 未丢失）"
        )

        print("✅ 场景 4：History 不会静默丢失操作记录")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 5：Reconcile / Recovery 能够识别并处理未完成操作
# ============================================================================

def test_scenario_5_reconcile_identifies_and_handles_pending():
    """
    验证场景 5：Reconcile 能够识别恢复标记文件并处理未完成操作。

    - P0 故障后恢复标记文件存在
    - Reconcile 识别恢复标记文件
    - Reconcile 同步 SQLite assets 表（从 Manifest 读取新分类）
    - Reconcile 删除恢复标记文件
    - Reconcile 返回 recovered >= 1
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        original_upsert, original_save = _inject_p0_fault(service)
        version = _get_current_version(service, asset_id)

        try:
            service._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            pass

        _restore_fault(service, original_upsert, original_save)

        # 执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result["recovered"] >= 1, (
            f"Reconcile 应报告至少 1 个恢复操作，实际 {result['recovered']}"
        )

        # SQLite assets 已同步
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "architecture"

        # 恢复标记文件已删除
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key) is None

        print("✅ 场景 5：Reconcile 识别并处理未完成操作")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 6：实例销毁并重建后，仍然能够识别未完成操作
# ============================================================================

def test_scenario_6_instance_rebuild_identifies_pending():
    """
    验证场景 6：实例销毁并重建后，仍然能够识别未完成操作。

    - P0 故障后销毁 Service 实例
    - 重新初始化 Service
    - _get_classification_detail 返回 recovery_pending=True
    - recovery_info 包含 old/new classification
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service1 = ClassificationUIService(tmp_dir)
        asset_key = service1._get_asset_key(asset_id)

        original_upsert, original_save = _inject_p0_fault(service1)
        version = _get_current_version(service1, asset_id)

        try:
            service1._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            pass

        _restore_fault(service1, original_upsert, original_save)
        del service1

        # 重建实例
        service2 = ClassificationUIService(tmp_dir)
        detail = service2._get_classification_detail({"asset_id": asset_id})

        assert detail.get("recovery_pending") is True, (
            "重建后应返回 recovery_pending=True"
        )
        recovery_info = detail.get("recovery_info", {})
        assert recovery_info.get("old_classification", {}).get("category") == "other"
        assert recovery_info.get("new_classification", {}).get("category") == "architecture"
        assert "error" in recovery_info

        print("✅ 场景 6：实例重建后能识别未完成操作")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 7：故障解除后，恢复流程可以成功完成
# ============================================================================

def test_scenario_7_recovery_completes_after_fault_removed():
    """
    验证场景 7：故障解除后，恢复流程可以成功完成。

    - P0 故障 → 恢复标记文件存在
    - 移除故障（恢复 _upsert_db_entry 和 save_manifest）
    - 执行 Reconcile → SQLite assets 同步成功
    - 恢复标记文件已删除
    - recovered >= 1
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # P0 故障
        original_upsert, original_save = _inject_p0_fault(service)
        version = _get_current_version(service, asset_id)
        try:
            service._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            pass
        _restore_fault(service, original_upsert, original_save)

        # 故障已解除，执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result["recovered"] >= 1
        assert result["failed"] == 0

        # SQLite assets 已同步
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "architecture"

        # 恢复标记文件已删除
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key) is None

        print("✅ 场景 7：故障解除后恢复流程成功完成")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 8：恢复完成后，三层数据一致
# ============================================================================

def test_scenario_8_three_layers_consistent_after_recovery():
    """
    验证场景 8：Reconcile 恢复完成后，Manifest、History JSON、SQLite 三层数据一致。

    - P0 故障 → Reconcile → 三层数据一致
    - Manifest: architecture
    - History JSON: 1 条 Decision (architecture)
    - SQLite: Candidate + Decision + assets 均为 architecture
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        original_upsert, original_save = _inject_p0_fault(service)
        version = _get_current_version(service, asset_id)
        try:
            service._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            pass
        _restore_fault(service, original_upsert, original_save)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        repo.reconcile()

        # Manifest
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        # History JSON
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1
        assert decisions[0].resulting_classification.get("category") == "architecture"

        # SQLite Candidate
        cand_rows = query_sqlite(
            db_path,
            "SELECT category FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1
        assert cand_rows[0][0] == "architecture"

        # SQLite Decision
        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 1

        # SQLite assets
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "architecture"

        print("✅ 场景 8：恢复完成后三层数据一致")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 9：恢复完成后，可以正常执行下一次 Override
# ============================================================================

def test_scenario_9_next_override_after_recovery():
    """
    验证场景 9：Reconcile 恢复完成后，可以正常执行下一次 Override。

    - P0 故障 → Reconcile → 正常 Override → 三层数据一致
    - 最终 History 有 2 条 Decision（P0 保留 1 条 + 新 override 1 条）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # P0 故障
        original_upsert, original_save = _inject_p0_fault(service)
        version = _get_current_version(service, asset_id)
        try:
            service._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            pass
        _restore_fault(service, original_upsert, original_save)

        # Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        repo.reconcile()

        # 下一次 Override
        result = _do_override(
            service, asset_id,
            category="prop", subcategory="furniture", role="decoration",
        )
        assert result.get("candidate_id"), "恢复后 override 应成功"

        # 三层数据一致
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "prop"

        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 2
        assert decisions[0].resulting_classification.get("category") == "architecture"
        assert decisions[1].resulting_classification.get("category") == "prop"

        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "prop"

        print("✅ 场景 9：恢复完成后可以正常执行下一次 Override")
    finally:
        cleanup_test_env(tmp_dir)


# ============================================================================
# 验证场景 10：重复执行 Recovery / Reconcile 不会产生重复记录或破坏一致性
# ============================================================================

def test_scenario_10_repeated_reconcile_no_duplicates():
    """
    验证场景 10：重复执行 Reconcile 不会产生重复记录或破坏一致性。

    - P0 故障 → Reconcile → 再次 Reconcile → 三层数据仍然一致
    - Candidate/Decision 数量不增加
    - assets 表分类不改变
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # P0 故障
        original_upsert, original_save = _inject_p0_fault(service)
        version = _get_current_version(service, asset_id)
        try:
            service._submit_override(_make_override_params(asset_id, version))
        except ManifestRecoveryError:
            pass
        _restore_fault(service, original_upsert, original_save)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 第一次 Reconcile
        result1 = repo.reconcile()
        assert result1["recovered"] >= 1

        # 记录第一次 Reconcile 后的状态
        decisions1 = repo.get_decisions(asset_key)
        candidates1 = repo.get_candidates(asset_key)
        cand_rows1 = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        dec_rows1 = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )

        # 第二次 Reconcile（重复执行）
        result2 = repo.reconcile()
        assert result2["recovered"] == 0, (
            "第二次 Reconcile 不应有新的恢复操作（恢复标记文件已删除）"
        )

        # 验证记录数量没有增加
        decisions2 = repo.get_decisions(asset_key)
        candidates2 = repo.get_candidates(asset_key)
        assert len(decisions2) == len(decisions1), (
            "重复 Reconcile 不应增加 Decision 数量"
        )
        assert len(candidates2) == len(candidates1), (
            "重复 Reconcile 不应增加 Candidate 数量"
        )

        cand_rows2 = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        dec_rows2 = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows2) == len(cand_rows1)
        assert len(dec_rows2) == len(dec_rows1)

        # 第三次 Reconcile（再次重复）
        result3 = repo.reconcile()
        assert result3["recovered"] == 0

        # 三层数据仍然一致
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert asset_rows[0][0] == "architecture"

        print("✅ 场景 10：重复 Reconcile 不产生重复记录或破坏一致性")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_scenario_1_normal_override_three_layers_consistent,
        test_scenario_2_sqlite_failure_manifest_recovery_success,
        test_scenario_3_sqlite_failure_manifest_recovery_failure_records_pending,
        test_scenario_4_history_not_silently_lost,
        test_scenario_5_reconcile_identifies_and_handles_pending,
        test_scenario_6_instance_rebuild_identifies_pending,
        test_scenario_7_recovery_completes_after_fault_removed,
        test_scenario_8_three_layers_consistent_after_recovery,
        test_scenario_9_next_override_after_recovery,
        test_scenario_10_repeated_reconcile_no_duplicates,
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
    print(f"P0 修复回归测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
