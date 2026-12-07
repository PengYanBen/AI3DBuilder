"""
应用重启与持久化恢复测试：验证实例销毁后重新初始化时数据完整性和恢复能力。

3 个测试场景：
1. 正常重启 — override 后销毁实例，重新初始化，验证数据完整且不重复
2. 重启后继续操作 — override → 重启 → 再次 override → 验证一致性
3. P0 故障后重启 — P0 故障 → 重启 → 验证系统能识别不一致并继续操作

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_restart_recovery.py -v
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
    tmp_dir = tempfile.mkdtemp(prefix="restart_test_")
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


def _make_override_params(asset_id, version, request_id=None,
                          category="architecture", subcategory="wall",
                          role="structural_wall_segment"):
    _request_counter[0] += 1
    return {
        "asset_id": asset_id,
        "_request_id": request_id or f"req_restart_{_request_counter[0]}",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "Restart test",
    }


def _do_override(service, asset_id, request_id=None, **kwargs):
    version = _get_current_version(service, asset_id)
    params = _make_override_params(asset_id, version, request_id=request_id, **kwargs)
    return service._submit_override(params)


def test_normal_restart_data_integrity():
    """
    场景 1：正常重启 — override 后销毁实例，重新初始化，验证数据完整且不重复。

    验证：
    1. override 后销毁 Service 实例
    2. 重新初始化 Service
    3. 查询分类详情，验证数据完整
    4. History 中 Decision 数量正确（不重复）
    5. SQLite 中记录数量正确（不重复）
    6. Manifest 分类正确
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        # 第一次实例：执行 override
        service1 = ClassificationUIService(tmp_dir)
        asset_key = service1._get_asset_key(asset_id)
        _do_override(service1, asset_id)

        # 销毁实例
        del service1

        # 第二次实例：重新初始化
        service2 = ClassificationUIService(tmp_dir)

        # 查询分类详情
        detail = service2._get_classification_detail({"asset_id": asset_id})

        # 验证当前分类
        current = detail.get("current", {})
        assert current.get("category") == "architecture", (
            f"重启后当前分类应为 architecture，实际 '{current.get('category')}'"
        )

        # 验证 History 数据完整
        decisions = detail.get("decisions", [])
        assert len(decisions) == 1, (
            f"重启后应有 1 条 Decision，实际 {len(decisions)}"
        )

        candidates = detail.get("candidates", [])
        assert len(candidates) == 1, (
            f"重启后应有 1 条 Candidate，实际 {len(candidates)}"
        )

        # 验证 SQLite 数据完整
        asset_key2 = service2._get_asset_key(asset_id)
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key2,),
        )
        assert len(cand_rows) == 1, (
            f"重启后 SQLite 应有 1 条 Candidate，实际 {len(cand_rows)}"
        )

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key2,),
        )
        assert len(dec_rows) == 1, (
            f"重启后 SQLite 应有 1 条 Decision，实际 {len(dec_rows)}"
        )

        # 验证 Manifest 分类正确
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        print("✅ 场景 1：正常重启 — 数据完整且不重复")
    finally:
        cleanup_test_env(tmp_dir)


def test_restart_then_continue_operation():
    """
    场景 2：重启后继续操作 — override → 重启 → 再次 override → 验证一致性。

    验证：
    1. 第一次 override（architecture）
    2. 销毁实例，重新初始化
    3. 第二次 override（prop）
    4. 三者最终状态一致
    5. History 中有 2 条 Decision（顺序正确）
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        # 第一次实例：override → architecture
        service1 = ClassificationUIService(tmp_dir)
        asset_key = service1._get_asset_key(asset_id)
        _do_override(service1, asset_id)

        # 销毁实例
        del service1

        # 第二次实例：override → prop
        service2 = ClassificationUIService(tmp_dir)
        result = _do_override(
            service2, asset_id,
            category="prop", subcategory="furniture", role="decoration",
        )
        assert result.get("candidate_id"), "重启后 override 应成功"

        # 验证三者最终状态一致
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "prop"
        assert manifest["classification"]["subcategory"] == "furniture"
        assert manifest["classification"]["role"] == "decoration"

        # 验证 History 有 2 条 Decision
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 2, (
            f"应有 2 条 Decision，实际 {len(decisions)}"
        )

        # 验证 Decision 顺序
        assert decisions[0].resulting_classification.get("category") == "architecture"
        assert decisions[1].resulting_classification.get("category") == "prop"

        # 验证 SQLite assets 表一致
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "prop"

        print("✅ 场景 2：重启后继续操作 — 数据一致")
    finally:
        cleanup_test_env(tmp_dir)


def test_p0_failure_then_restart_then_operation():
    """
    场景 3：P0 故障后重启 — P0 故障 → 重启 → Reconcile → 正常操作。

    修复后的行为：
    1. 触发 P0 故障链（Manifest 恢复失败）→ History 保留 Decision，恢复标记文件存在
    2. 销毁实例，重新初始化
    3. _get_classification_detail 返回 recovery_pending=True
    4. 执行 Reconcile 修复 SQLite assets 表
    5. 执行正常 override 恢复一致性
    6. 最终三者状态一致
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        # 第一次实例：触发 P0 故障链
        service1 = ClassificationUIService(tmp_dir)
        asset_key = service1._get_asset_key(asset_id)

        original_upsert = service1.manifest_repo.crud._upsert_db_entry
        service1.manifest_repo.crud._upsert_db_entry = MagicMock(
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

        version_before = _get_current_version(service1, asset_id)

        try:
            service1._submit_override(
                _make_override_params(asset_id, version_before)
            )
        except ManifestRecoveryError:
            pass

        manifest_repository.save_manifest = original_save
        service1.manifest_repo.crud._upsert_db_entry = original_upsert

        # 销毁实例（模拟重启）
        del service1

        # 第二次实例：重新初始化
        service2 = ClassificationUIService(tmp_dir)

        # 验证系统识别 recovery_pending 状态
        detail = service2._get_classification_detail({"asset_id": asset_id})
        current = detail.get("current", {})
        assert current.get("category") == "architecture", (
            "重启后 Manifest 分类应为 architecture（P0 故障残留）"
        )
        decisions = detail.get("decisions", [])
        assert len(decisions) == 1, (
            "重启后 History 中应有 1 条 Decision（P0 修复后保留）"
        )
        assert detail.get("recovery_pending") is True, (
            "重启后应返回 recovery_pending=True"
        )

        # 执行 Reconcile 修复 SQLite assets 表
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        reconcile_result = repo.reconcile()
        assert reconcile_result.get("recovered", 0) >= 1, (
            "Reconcile 应报告至少 1 个恢复操作"
        )

        # 验证 Reconcile 后 SQLite assets 已同步
        asset_rows_after = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows_after) == 1
        assert asset_rows_after[0][0] == "architecture", (
            "Reconcile 后 SQLite assets 应为 architecture"
        )

        # 执行正常 override 恢复一致性
        result = _do_override(
            service2, asset_id,
            category="prop", subcategory="furniture", role="decoration",
        )
        assert result.get("candidate_id"), "P0 重启后 override 应成功"

        # 验证最终三者一致
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "prop"
        assert manifest["classification"]["subcategory"] == "furniture"
        assert manifest["classification"]["role"] == "decoration"

        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 2, (
            f"最终应有 2 条 Decision（P0 保留 1 条 + 新 override 1 条），实际 {len(decisions)}"
        )
        assert decisions[0].resulting_classification.get("category") == "architecture"
        assert decisions[1].resulting_classification.get("category") == "prop"

        # SQLite assets 表一致
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "prop"

        print("✅ 场景 3：P0 故障后重启 — Reconcile + 正常操作恢复一致性")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_normal_restart_data_integrity,
        test_restart_then_continue_operation,
        test_p0_failure_then_restart_then_operation,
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
    print(f"应用重启与持久化恢复测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
