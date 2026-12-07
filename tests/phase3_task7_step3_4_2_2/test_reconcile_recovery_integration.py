"""
Reconcile 与 Recovery 集成测试：验证 Reconcile 能否修复各种不一致状态，
以及 Recovery 后系统能否恢复正常操作。

10 个测试场景：
1. Reconcile 基本功能：History JSON 有记录但 SQLite 缺少 → Reconcile 修复 SQLite
2. Reconcile 清理 SQLite 残留：SQLite 有多余记录 → Reconcile 删除
3. Reconcile 幂等性：重复执行结果不变
4. Reconcile 不修复 Manifest：Manifest 与 History 不一致 → Reconcile 不修复 Manifest
5. Reconcile 处理空 History 目录
6. Reconcile 处理多个 asset
7. Reconcile 过程中部分失败（JSON 损坏）不影响其他 asset
8. P0 故障后 Reconcile + 正常操作
9. Reconcile 后实例重建验证数据一致
10. Reconcile 修复 SQLite 删除失败残留

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_reconcile_recovery_integration.py -v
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
    tmp_dir = tempfile.mkdtemp(prefix="reconcile_test_")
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


def _get_current_version(service, asset_id):
    """获取 asset 的当前版本号（用于 expected_version 参数）"""
    manifest = service.manifest_repo.crud.read(asset_id)
    asset_key = service._get_asset_key(asset_id)
    return service._compute_current_version(asset_key, manifest)


_request_counter = [0]


def _make_override_params(asset_id, version, category="architecture",
                          subcategory="wall", role="structural_wall_segment"):
    _request_counter[0] += 1
    return {
        "asset_id": asset_id,
        "_request_id": f"req_reconcile_{_request_counter[0]}",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "Reconcile test",
    }


def _do_override(service, asset_id, **kwargs):
    """执行 override，自动获取当前版本号"""
    version = _get_current_version(service, asset_id)
    params = _make_override_params(asset_id, version, **kwargs)
    return service._submit_override(params)


def test_reconcile_repairs_sqlite_from_json():
    """
    场景 1：History JSON 有记录但 SQLite 缺少对应记录 → Reconcile 修复 SQLite。

    故障模拟：正常 override 后手动清空 SQLite，再 Reconcile 修复。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 正常执行一次 override
        result = _do_override(service, asset_id)
        assert result.get("candidate_id"), "override 应返回 candidate_id"

        # 验证 SQLite 有记录
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1

        # 手动清空 SQLite（模拟 SQLite 数据丢失）
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM classification_candidates WHERE asset_key = ?", (asset_key,))
        conn.execute("DELETE FROM classification_decisions WHERE asset_key = ?", (asset_key,))
        conn.execute("DELETE FROM classification_events WHERE asset_key = ?", (asset_key,))
        conn.commit()
        conn.close()

        # 验证 SQLite 已清空
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 0

        # 执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # 验证 Reconcile 修复了 SQLite
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1, (
            f"Reconcile 后 SQLite 应有 1 条 Candidate，实际 {len(cand_rows)}"
        )

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 1, (
            f"Reconcile 后 SQLite 应有 1 条 Decision，实际 {len(dec_rows)}"
        )

        print("✅ 场景 1：Reconcile 从 JSON 修复 SQLite — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_cleans_stale_sqlite_records():
    """
    场景 2：SQLite 有多余记录但 History JSON 中没有 → Reconcile 删除多余记录。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 正常执行一次 override
        _do_override(service, asset_id)

        # 在 SQLite 中插入一条 JSON 中不存在的多余 Candidate
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO classification_candidates "
            "(candidate_id, asset_key, source, category, subcategory, role, "
            "confidence, needs_review, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("stale_candidate_001", asset_key, "rules", "prop", "furniture",
             "decoration", 0.5, 1, "2026-01-01T00:00:00Z"),
        )
        conn.commit()
        conn.close()

        # 验证 SQLite 有 2 条 Candidate（1 真实 + 1 多余）
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 2

        # 执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # 验证多余记录被删除
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1, (
            f"Reconcile 后 SQLite 应只有 1 条 Candidate（多余已删除），实际 {len(cand_rows)}"
        )
        assert cand_rows[0][0] != "stale_candidate_001"

        print("✅ 场景 2：Reconcile 清理 SQLite 多余记录 — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_idempotent():
    """
    场景 3：Reconcile 幂等性 — 重复执行结果不变。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 正常执行一次 override
        _do_override(service, asset_id)

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)

        # 第一次 Reconcile
        result1 = repo.reconcile()

        # 记录第一次 Reconcile 后的 SQLite 状态
        cand_rows_1 = query_sqlite(
            db_path,
            "SELECT candidate_id, category FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        dec_rows_1 = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )

        # 第二次 Reconcile
        result2 = repo.reconcile()

        # 验证第二次 Reconcile 后 SQLite 状态不变
        cand_rows_2 = query_sqlite(
            db_path,
            "SELECT candidate_id, category FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        dec_rows_2 = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions WHERE asset_key = ?",
            (asset_key,),
        )

        assert cand_rows_1 == cand_rows_2, (
            "两次 Reconcile 后 Candidate 记录应完全一致"
        )
        assert dec_rows_1 == dec_rows_2, (
            "两次 Reconcile 后 Decision 记录应完全一致"
        )

        print("✅ 场景 3：Reconcile 幂等性 — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_does_not_fix_manifest():
    """
    场景 4：Manifest 与 History 不一致 → Reconcile 不修复 Manifest。

    模拟 Manifest 被外部修改为新值，但 History 中没有对应 Decision。
    Reconcile 只修复 SQLite 索引，不修复 Manifest 文件。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 直接修改 Manifest 文件为新值（模拟外部修改或 P0 故障残留）
        from manifest_writer import load_manifest, save_manifest
        manifest = load_manifest(manifest_path)
        manifest["classification"]["category"] = "architecture"
        manifest["classification"]["subcategory"] = "wall"
        manifest["classification"]["role"] = "structural_wall_segment"
        save_manifest(manifest, manifest_path)

        # History 中没有 Decision（没有执行过 override）
        # SQLite assets 表中分类也是旧值 "other"

        # 执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # 验证 Manifest 仍为新值（Reconcile 不修复 Manifest）
        manifest_after = load_manifest(manifest_path)
        assert manifest_after["classification"]["category"] == "architecture", (
            "Reconcile 不应修改 Manifest 文件"
        )

        # 验证 History 中仍没有 Decision
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 0, (
            "Reconcile 不应添加 Decision 到 History"
        )

        print("✅ 场景 4：Reconcile 不修复 Manifest — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_empty_history_dir():
    """
    场景 5：没有 History 文件时 Reconcile 正常执行。

    Reconcile 应返回 synced=0, deleted=0, failed=0，不抛异常。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)

        result = repo.reconcile()

        assert result["synced"] == 0
        assert result["deleted"] == 0
        assert result["failed"] == 0

        print("✅ 场景 5：Reconcile 处理空 History 目录 — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_multiple_assets():
    """
    场景 6：多个 asset 的 History 同时 Reconcile。

    创建 3 个 asset，分别执行 override，然后清空 SQLite，再 Reconcile。
    验证所有 asset 的 SQLite 都被修复。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        from classifier.history import ClassificationHistoryRepository

        asset_ids = ["asset_001", "asset_002", "asset_003"]
        asset_keys = []

        service = ClassificationUIService(tmp_dir)

        for aid in asset_ids:
            record, manifest_path = create_test_manifest(manifest_dir, db_path, aid)
            ak = service._get_asset_key(aid)
            asset_keys.append(ak)
            _do_override(service, aid)

        # 清空所有 SQLite 分类记录
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM classification_candidates")
        conn.execute("DELETE FROM classification_decisions")
        conn.execute("DELETE FROM classification_events")
        conn.commit()
        conn.close()

        # 执行 Reconcile
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        assert result["synced"] == 3, (
            f"应同步 3 个 asset，实际 {result['synced']}"
        )

        # 验证每个 asset 的 SQLite 都有记录
        for ak in asset_keys:
            cand_rows = query_sqlite(
                db_path,
                "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
                (ak,),
            )
            assert len(cand_rows) == 1, (
                f"asset_key={ak} 的 SQLite Candidate 应为 1 条"
            )

        print("✅ 场景 6：Reconcile 处理多个 asset — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_partial_failure_does_not_affect_others():
    """
    场景 7：某个 JSON 文件损坏，不影响其他 asset 的 Reconcile。

    创建 2 个 asset，其中一个的 History JSON 文件被损坏。
    Reconcile 应跳过损坏的文件，正常处理其他文件。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        from classifier.history import ClassificationHistoryRepository

        service = ClassificationUIService(tmp_dir)

        # asset_001: 正常
        record1, mp1 = create_test_manifest(manifest_dir, db_path, "asset_001")
        ak1 = service._get_asset_key("asset_001")
        _do_override(service, "asset_001")

        # asset_002: 正常 override 后损坏 JSON
        record2, mp2 = create_test_manifest(manifest_dir, db_path, "asset_002")
        ak2 = service._get_asset_key("asset_002")
        _do_override(service, "asset_002")

        # 损坏 asset_002 的 History JSON
        history_path_2 = os.path.join(history_dir, f"{ak2}.json")
        with open(history_path_2, "w", encoding="utf-8") as f:
            f.write("{ corrupted json content !!!")

        # 清空 SQLite
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM classification_candidates")
        conn.execute("DELETE FROM classification_decisions")
        conn.execute("DELETE FROM classification_events")
        conn.commit()
        conn.close()

        # 执行 Reconcile
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # asset_001 应被正常同步
        assert result["synced"] == 1, (
            f"应同步 1 个 asset（asset_001），实际 {result['synced']}"
        )
        assert result["failed"] == 1, (
            f"应失败 1 个 asset（asset_002 JSON 损坏），实际 {result['failed']}"
        )

        # 验证 asset_001 的 SQLite 有记录
        cand_rows_1 = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (ak1,),
        )
        assert len(cand_rows_1) == 1, (
            "asset_001 的 SQLite Candidate 应为 1 条"
        )

        print("✅ 场景 7：Reconcile 部分失败不影响其他 asset — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_p0_failure_then_reconcile_then_normal_operation():
    """
    场景 8：P0 故障后 Reconcile + 正常操作。

    修复后的行为：
    1. 触发 P0 故障链（Manifest 恢复失败）→ History 保留 Decision，恢复标记文件存在
    2. 执行 Reconcile → 同步 SQLite assets 表，重建 SQLite 索引，删除恢复标记
    3. 再次执行正常 override 操作
    4. 验证最终三者状态一致

    关键验证：P0 故障后，Reconcile 能修复 SQLite assets，然后正常操作能继续。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 触发 P0 故障链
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

        # 获取当前版本号用于 P0 override
        version_before = _get_current_version(service, asset_id)

        try:
            service._submit_override(
                _make_override_params(asset_id, version_before)
            )
        except ManifestRecoveryError:
            pass

        manifest_repository.save_manifest = original_save
        service.manifest_repo.crud._upsert_db_entry = original_upsert

        # P0 后状态：Manifest=architecture, History 保留 Decision, SQLite assets=旧值
        from manifest_writer import load_manifest
        manifest_after_p0 = load_manifest(manifest_path)
        assert manifest_after_p0["classification"]["category"] == "architecture"

        # 执行 Reconcile（修复 SQLite assets + 重建 SQLite 索引 + 删除恢复标记）
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        reconcile_result = repo.reconcile()

        # Reconcile 应报告恢复了至少 1 个 asset
        assert reconcile_result.get("recovered", 0) >= 1, (
            f"Reconcile 应报告至少 1 个恢复操作，实际 {reconcile_result.get('recovered', 0)}"
        )

        # Reconcile 后 Manifest 仍为 architecture
        manifest_after_reconcile = load_manifest(manifest_path)
        assert manifest_after_reconcile["classification"]["category"] == "architecture"

        # Reconcile 后 SQLite assets 已同步为新值
        asset_rows_after_reconcile = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows_after_reconcile) == 1
        assert asset_rows_after_reconcile[0][0] == "architecture", (
            f"Reconcile 后 SQLite assets 应为 'architecture'，实际 '{asset_rows_after_reconcile[0][0]}'"
        )

        # 恢复标记文件已删除
        from recovery_pending import get_recovery_pending
        assert get_recovery_pending(os.path.join(tmp_dir, "data"), asset_key) is None, (
            "Reconcile 后恢复标记文件应已删除"
        )

        # 再次执行正常 override（使用当前版本号）
        result = _do_override(
            service, asset_id,
            category="prop",
            subcategory="furniture",
            role="decoration",
        )
        assert result.get("candidate_id"), "override 应返回 candidate_id"

        # 验证最终三者一致
        manifest_final = load_manifest(manifest_path)
        assert manifest_final["classification"]["category"] == "prop"
        assert manifest_final["classification"]["subcategory"] == "furniture"
        assert manifest_final["classification"]["role"] == "decoration"

        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 2, (
            f"最终应有 2 条 Decision（P0 保留 1 条 + 新 override 1 条），实际 {len(decisions)}"
        )
        # 验证 Decision 顺序：第一条 architecture（P0 保留），第二条 prop（新 override）
        assert decisions[0].resulting_classification.get("category") == "architecture"
        assert decisions[1].resulting_classification.get("category") == "prop"

        candidates = repo.get_candidates(asset_key)
        assert len(candidates) == 2, (
            f"最终应有 2 条 Candidate，实际 {len(candidates)}"
        )

        # SQLite assets 表也应一致
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "prop"

        print("✅ 场景 8：P0 故障后 Reconcile + 正常操作恢复一致性 — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_then_instance_rebuild():
    """
    场景 9：Reconcile 后实例重建验证数据一致。

    1. 正常执行 override
    2. 清空 SQLite
    3. 执行 Reconcile 修复 SQLite
    4. 销毁 Service 实例
    5. 重新初始化 Service
    6. 验证数据一致
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 正常执行 override
        _do_override(service, asset_id)

        # 清空 SQLite
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM classification_candidates")
        conn.execute("DELETE FROM classification_decisions")
        conn.execute("DELETE FROM classification_events")
        conn.commit()
        conn.close()

        # 执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        repo.reconcile()

        # 销毁实例
        del service
        del repo

        # 重新初始化
        service2 = ClassificationUIService(tmp_dir)

        # 查询分类详情
        detail = service2._get_classification_detail({"asset_id": asset_id})

        current = detail.get("current", {})
        assert current.get("category") == "architecture", (
            f"重建后当前分类应为 architecture，实际 '{current.get('category')}'"
        )

        decisions = detail.get("decisions", [])
        assert len(decisions) == 1, (
            f"重建后应有 1 条 Decision，实际 {len(decisions)}"
        )

        candidates = detail.get("candidates", [])
        assert len(candidates) == 1, (
            f"重建后应有 1 条 Candidate，实际 {len(candidates)}"
        )

        # SQLite 也应一致
        asset_key2 = service2._get_asset_key(asset_id)
        cand_rows = query_sqlite(
            db_path,
            "SELECT category FROM classification_candidates WHERE asset_key = ?",
            (asset_key2,),
        )
        assert len(cand_rows) == 1
        assert cand_rows[0][0] == "architecture"

        print("✅ 场景 9：Reconcile 后实例重建数据一致 — 通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_reconcile_fixes_sqlite_delete_failure_residue():
    """
    场景 10：_rollback 中 SQLite 删除失败只记录警告 → Reconcile 修复残留。

    模拟 _rollback_candidate 中 SQLite 删除失败，导致 SQLite 中残留记录。
    Reconcile 应清理这些残留记录。
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 正常执行 override
        _do_override(service, asset_id)

        # 验证 SQLite 有记录
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1

        # 模拟 _rollback 中 SQLite 删除失败：
        # 手动在 SQLite 中插入一条 JSON 中不存在的记录（模拟回滚后 SQLite 残留）
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO classification_candidates "
            "(candidate_id, asset_key, source, category, subcategory, role, "
            "confidence, needs_review, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("residual_candidate_001", asset_key, "override", "architecture", "wall",
             "structural_wall_segment", 0.9, 1, "2026-01-01T00:00:00Z"),
        )
        conn.commit()
        conn.close()

        # 验证 SQLite 有 2 条 Candidate（1 真实 + 1 残留）
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 2

        # 执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        result = repo.reconcile()

        # 验证残留记录被删除
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1, (
            f"Reconcile 后应只有 1 条 Candidate（残留已清理），实际 {len(cand_rows)}"
        )
        assert cand_rows[0][0] != "residual_candidate_001"

        print("✅ 场景 10：Reconcile 修复 SQLite 删除失败残留 — 通过")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_reconcile_repairs_sqlite_from_json,
        test_reconcile_cleans_stale_sqlite_records,
        test_reconcile_idempotent,
        test_reconcile_does_not_fix_manifest,
        test_reconcile_empty_history_dir,
        test_reconcile_multiple_assets,
        test_reconcile_partial_failure_does_not_affect_others,
        test_p0_failure_then_reconcile_then_normal_operation,
        test_reconcile_then_instance_rebuild,
        test_reconcile_fixes_sqlite_delete_failure_residue,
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
    print(f"Reconcile 与 Recovery 集成测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
