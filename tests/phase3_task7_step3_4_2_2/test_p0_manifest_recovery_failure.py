"""
P0 故障链测试：Manifest 更新成功 → SQLite 更新失败 → Manifest 恢复失败 → 保留 History + 恢复标记

验证 P0 缺陷修复后的正确行为：
当 manifest_repo.crud.update() 中 save_manifest 成功但 _upsert_db_entry 失败，
且 Manifest 恢复也失败时，_submit_override 不回滚 History，而是创建恢复标记文件，
保留 Manifest-History 一致性，后续可通过 Reconcile 恢复 SQLite assets 表。

修复方案核心：
- ManifestRecoveryError 时不回滚 History（Manifest 已是新值，History 保留 Decision 保持一致）
- 创建恢复标记文件记录未完成操作（SQLite assets 未同步）
- Reconcile 可识别恢复标记文件并同步 SQLite assets 表

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_p0_manifest_recovery_failure.py -v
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
    """创建临时项目目录结构"""
    tmp_dir = tempfile.mkdtemp(prefix="p0_test_")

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
    taxonomy_dst = os.path.join(schema_dir, "classification_taxonomy_v1_data.json")
    shutil.copy(taxonomy_src, taxonomy_dst)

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

    # 同时在 SQLite assets 表中创建初始记录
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


def _restore_fault(original_upsert, original_save):
    """恢复故障注入"""
    manifest_repository.save_manifest = original_save
    # original_upsert 的恢复由调用方负责（因为需要访问 service 实例）


def test_p0_manifest_recovery_failure_history_preserved_with_recovery_marker():
    """
    P0 故障链测试：验证 Manifest 恢复失败后 History 被保留 + 恢复标记文件已创建。

    修复后的预期行为：
    1. save_manifest(record) 成功 → Manifest 文件已更新为新值
    2. _upsert_db_entry 失败 → SQLite assets 未同步
    3. save_manifest(old_record) 恢复失败 → Manifest 仍为新值
    4. ManifestRecoveryError 抛出
    5. _submit_override 不回滚 History（保留 Decision + Candidate）
    6. 创建恢复标记文件记录未完成操作

    最终状态验证：
    - Manifest: 新值（architecture）— 恢复失败，未被回滚
    - History JSON: 保留 Candidate + Decision（不回滚）
    - SQLite: Candidate + Decision 已回滚（事务失败），assets 表仍为旧值
    - 恢复标记文件: 存在，记录了 old/new classification 和 error 信息
    - Manifest-History 一致：Manifest 显示新分类，History 有对应 Decision
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        original_upsert, original_save = _inject_p0_fault(service)

        params = {
            "asset_id": asset_id,
            "_request_id": "test_req_p0",
            "expected_version": "2026-01-01T00:00:00Z",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "tags": [],
            "notes": "P0 test override",
        }

        manifest_recovery_error_raised = False
        try:
            service._submit_override(params)
        except ManifestRecoveryError:
            manifest_recovery_error_raised = True

        _restore_fault(original_upsert, original_save)
        service.manifest_repo.crud._upsert_db_entry = original_upsert

        # 验证 1: ManifestRecoveryError 被抛出
        assert manifest_recovery_error_raised, "应抛出 ManifestRecoveryError"

        # 验证 2: Manifest 文件内容是新值（恢复失败）
        from manifest_writer import load_manifest
        manifest_after = load_manifest(manifest_path)
        assert manifest_after["classification"]["category"] == "architecture", (
            f"Manifest 应为新值 'architecture'（恢复失败），"
            f"实际 '{manifest_after['classification']['category']}'"
        )

        # 验证 3: History JSON 中保留了 Candidate 和 Decision（不回滚）
        history_path = os.path.join(history_dir, f"{asset_key}.json")
        assert os.path.isfile(history_path), "History JSON 文件应存在"
        with open(history_path, "r", encoding="utf-8") as f:
            history = json.load(f)
        assert len(history.get("candidates", [])) == 1, (
            f"History JSON 中应保留 1 个 Candidate（不回滚），"
            f"实际 {len(history.get('candidates', []))}"
        )
        assert len(history.get("decisions", [])) == 1, (
            f"History JSON 中应保留 1 个 Decision（不回滚），"
            f"实际 {len(history.get('decisions', []))}"
        )

        # 验证 4: SQLite 中 Candidate 和 Decision 记录存在（先于 manifest update 写入，事务已提交）
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1, (
            f"SQLite 中应有 1 条 Candidate（先于 manifest update 写入），实际 {len(cand_rows)}"
        )

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 1, (
            f"SQLite 中应有 1 条 Decision（先于 manifest update 写入），实际 {len(dec_rows)}"
        )

        # 验证 5: SQLite assets 表仍为旧值（_upsert_db_entry 失败）
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "other", (
            f"SQLite assets 应为旧值 'other'，实际 '{asset_rows[0][0]}'"
        )

        # 验证 6: 恢复标记文件已创建
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        )
        assert recovery_info is not None, "恢复标记文件应已创建"
        assert recovery_info["asset_key"] == asset_key
        assert recovery_info["asset_id"] == asset_id
        assert recovery_info["old_classification"]["category"] == "other"
        assert recovery_info["new_classification"]["category"] == "architecture"
        assert "error" in recovery_info

        # 验证 7: Manifest-History 一致（Manifest 新值 + History 有对应 Decision）
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1, (
            "History 中应有 1 条 Decision，与 Manifest 的 architecture 分类一致"
        )
        assert decisions[0].resulting_classification.get("category") == "architecture"

        print("✅ P0 修复验证：Manifest 恢复失败后 History 保留 + 恢复标记文件已创建")
        print(f"   Manifest classification: {manifest_after['classification']['category']}")
        print(f"   History decisions: {len(decisions)}")
        print(f"   SQLite assets category: {asset_rows[0][0]}（旧值，待 Reconcile 修复）")
        print(f"   恢复标记文件: 存在")
    finally:
        cleanup_test_env(tmp_dir)


def test_p0_reconcile_fixes_recovery_pending():
    """
    P0 后续验证：Reconcile 能修复 P0 导致的 SQLite assets 不一致。

    修复后的预期行为：
    1. 触发 P0 故障链 → Manifest=新值, History 保留 Decision, SQLite assets=旧值
    2. 执行 Reconcile
    3. Reconcile 识别恢复标记文件
    4. Reconcile 同步 SQLite assets 表（从 Manifest 读取新分类）
    5. Reconcile 删除恢复标记文件
    6. Reconcile 从 History JSON 重建 SQLite Candidate/Decision 索引
    7. 三层数据一致

    验证：
    - Manifest: 新值（architecture）
    - History JSON: 有 Decision（architecture）
    - SQLite assets: 新值（architecture）— Reconcile 已修复
    - SQLite Candidate/Decision: 从 JSON 重建
    - 恢复标记文件: 已删除
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        original_upsert, original_save = _inject_p0_fault(service)

        params = {
            "asset_id": asset_id,
            "_request_id": "test_req_p0_reconcile",
            "expected_version": "2026-01-01T00:00:00Z",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "tags": [],
            "notes": "P0 reconcile test",
        }

        try:
            service._submit_override(params)
        except ManifestRecoveryError:
            pass

        _restore_fault(original_upsert, original_save)
        service.manifest_repo.crud._upsert_db_entry = original_upsert

        # 执行 Reconcile
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        reconcile_result = repo.reconcile()

        # 验证 1: Reconcile 报告恢复了 1 个 asset
        assert reconcile_result["recovered"] >= 1, (
            f"Reconcile 应报告至少 1 个恢复操作，实际 {reconcile_result.get('recovered', 0)}"
        )

        # 验证 2: Manifest 仍为新值
        from manifest_writer import load_manifest
        manifest_after = load_manifest(manifest_path)
        assert manifest_after["classification"]["category"] == "architecture", (
            "Reconcile 后 Manifest 应仍为新值 'architecture'"
        )

        # 验证 3: History 保留 Decision
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1, (
            f"Reconcile 后 History 应有 1 条 Decision，实际 {len(decisions)}"
        )
        assert decisions[0].resulting_classification.get("category") == "architecture"

        # 验证 4: SQLite assets 表已同步为新值
        asset_rows = query_sqlite(
            db_path,
            "SELECT category FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == "architecture", (
            f"Reconcile 后 SQLite assets 应为新值 'architecture'，实际 '{asset_rows[0][0]}'"
        )

        # 验证 5: SQLite Candidate/Decision 从 JSON 重建
        cand_rows = query_sqlite(
            db_path,
            "SELECT candidate_id FROM classification_candidates "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1, (
            f"Reconcile 后 SQLite 应有 1 条 Candidate（从 JSON 重建），实际 {len(cand_rows)}"
        )

        dec_rows = query_sqlite(
            db_path,
            "SELECT decision_id FROM classification_decisions "
            "WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(dec_rows) == 1, (
            f"Reconcile 后 SQLite 应有 1 条 Decision（从 JSON 重建），实际 {len(dec_rows)}"
        )

        # 验证 6: 恢复标记文件已删除
        from recovery_pending import get_recovery_pending
        recovery_info = get_recovery_pending(
            os.path.join(tmp_dir, "data"), asset_key
        )
        assert recovery_info is None, "Reconcile 后恢复标记文件应已删除"

        print("✅ P0 修复验证：Reconcile 能修复 P0 导致的 SQLite assets 不一致")
        print(f"   Manifest classification: {manifest_after['classification']['category']}")
        print(f"   History decisions: {len(decisions)}")
        print(f"   SQLite assets category: {asset_rows[0][0]}")
        print(f"   恢复标记文件: 已删除")
        print(f"   Reconcile recovered: {reconcile_result['recovered']}")
    finally:
        cleanup_test_env(tmp_dir)


def test_p0_instance_rebuild_identifies_recovery_pending():
    """
    P0 后续验证：实例重建后能识别未完成的恢复任务。

    修复后的预期行为：
    1. 触发 P0 故障链 → Manifest=新值, History 保留 Decision, 恢复标记文件存在
    2. 销毁当前 Service 实例
    3. 使用相同数据目录重新初始化 Service
    4. 查询分类详情，_get_classification_detail 返回 recovery_pending=True
    5. recovery_info 包含 old_classification 和 new_classification

    验证：
    - 当前分类来自 Manifest（新值 architecture）
    - History 中有 Decision（保留）
    - recovery_pending=True
    - recovery_info 包含 old/new classification
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        # 第一次实例：触发 P0 故障链
        service1 = ClassificationUIService(tmp_dir)

        original_upsert, original_save = _inject_p0_fault(service1)

        params = {
            "asset_id": asset_id,
            "_request_id": "test_req_p0_rebuild",
            "expected_version": "2026-01-01T00:00:00Z",
            "category": "architecture",
            "subcategory": "wall",
            "role": "structural_wall_segment",
            "facade_orientation": "unknown",
            "tags": [],
            "notes": "P0 rebuild test",
        }

        try:
            service1._submit_override(params)
        except ManifestRecoveryError:
            pass

        _restore_fault(original_upsert, original_save)
        service1.manifest_repo.crud._upsert_db_entry = original_upsert

        # 销毁第一个实例（模拟重启）
        del service1

        # 第二次实例：重新初始化
        service2 = ClassificationUIService(tmp_dir)

        # 查询分类详情
        detail = service2._get_classification_detail({"asset_id": asset_id})

        # 验证 1: 当前分类来自 Manifest（新值）
        current = detail.get("current", {})
        assert current.get("category") == "architecture", (
            f"重建后当前分类应来自 Manifest（新值 'architecture'），"
            f"实际 '{current.get('category')}'"
        )

        # 验证 2: History 中有 Decision（保留）
        decisions = detail.get("decisions", [])
        assert len(decisions) == 1, (
            f"重建后 History 中应有 1 条 Decision（保留），实际 {len(decisions)}"
        )

        # 验证 3: recovery_pending=True
        assert detail.get("recovery_pending") is True, (
            "重建后 _get_classification_detail 应返回 recovery_pending=True"
        )

        # 验证 4: recovery_info 包含 old/new classification
        recovery_info = detail.get("recovery_info", {})
        assert recovery_info, "recovery_info 不应为空"
        assert recovery_info.get("old_classification", {}).get("category") == "other", (
            f"recovery_info old_classification 应为 'other'，"
            f"实际 '{recovery_info.get('old_classification', {}).get('category')}'"
        )
        assert recovery_info.get("new_classification", {}).get("category") == "architecture", (
            f"recovery_info new_classification 应为 'architecture'，"
            f"实际 '{recovery_info.get('new_classification', {}).get('category')}'"
        )

        # 验证 5: recovery_info 包含 error 信息
        assert "error" in recovery_info, "recovery_info 应包含 error 信息"

        print("✅ P0 修复验证：实例重建后能识别 recovery_pending 状态")
        print(f"   当前分类（来自 Manifest）: {current.get('category')}")
        print(f"   History decisions: {len(decisions)}")
        print(f"   recovery_pending: {detail.get('recovery_pending')}")
        print(f"   recovery_info old: {recovery_info.get('old_classification', {}).get('category')}")
        print(f"   recovery_info new: {recovery_info.get('new_classification', {}).get('category')}")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_p0_manifest_recovery_failure_history_preserved_with_recovery_marker,
        test_p0_reconcile_fixes_recovery_pending,
        test_p0_instance_rebuild_identifies_recovery_pending,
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
    print(f"P0 故障链测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
