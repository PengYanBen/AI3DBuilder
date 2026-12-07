"""
连续操作与幂等性测试：验证多次连续操作后数据一致性、幂等性、异常恢复能力。

5 个测试序列：
A. 连续 override A→B→C→D→E，验证 History 顺序和最终状态
B. 相同 request_id 重复提交（幂等性），验证不重复产生历史事件
C. 异常后继续操作 — 第一次失败，第二次成功
D. 连续失败与恢复 — 多次失败后成功，验证不积累错误状态
E. 版本冲突场景 — 使用旧版本号提交，验证 CONFLICT 错误

执行命令：
    python -m pytest tests/phase3_task7_step3_4_2_2/test_consecutive_idempotent.py -v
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

from classification_ui_service import ClassificationUIService, _ConflictError
from database import init_database
from manifest_repository import ManifestRecoveryError
import manifest_repository


def setup_test_env():
    tmp_dir = tempfile.mkdtemp(prefix="consec_test_")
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
        "_request_id": request_id or f"req_consec_{_request_counter[0]}",
        "expected_version": version,
        "category": category,
        "subcategory": subcategory,
        "role": role,
        "facade_orientation": "unknown",
        "tags": [],
        "notes": "Consecutive test",
    }


def _do_override(service, asset_id, request_id=None, **kwargs):
    version = _get_current_version(service, asset_id)
    params = _make_override_params(asset_id, version, request_id=request_id, **kwargs)
    return service._submit_override(params)


# 分类序列定义（确保使用合法的 taxonomy 值）
SEQUENCE = [
    {"category": "architecture", "subcategory": "wall", "role": "structural_wall_segment"},
    {"category": "prop", "subcategory": "furniture", "role": "decoration"},
    {"category": "architecture", "subcategory": "door", "role": "door_module"},
    {"category": "architecture", "subcategory": "window", "role": "window_module"},
    {"category": "prop", "subcategory": "street_furniture", "role": "decoration"},
]


def test_sequence_a_consecutive_overrides_order():
    """
    序列 A：连续 override A→B→C→D→E，验证 History 顺序和最终状态。

    验证：
    1. 每次 override 后三者（Manifest/History/SQLite）一致
    2. History 中 Decision 数量递增
    3. 最终 Manifest 分类 = 最后一次 override 的分类
    4. History 中 Decision 顺序与操作顺序一致
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        from manifest_writer import load_manifest

        decision_categories = []

        for i, cls in enumerate(SEQUENCE):
            result = _do_override(service, asset_id, **cls)
            assert result.get("candidate_id"), (
                f"第 {i+1} 次 override 应返回 candidate_id"
            )

            # 验证 Manifest 已更新
            manifest = load_manifest(manifest_path)
            assert manifest["classification"]["category"] == cls["category"], (
                f"第 {i+1} 次后 Manifest category 应为 {cls['category']}"
            )

            # 验证 History Decision 数量递增
            from classifier.history import ClassificationHistoryRepository
            repo = ClassificationHistoryRepository(history_dir, db_path)
            decisions = repo.get_decisions(asset_key)
            assert len(decisions) == i + 1, (
                f"第 {i+1} 次后应有 {i+1} 条 Decision，实际 {len(decisions)}"
            )

            decision_categories.append(decisions[-1].resulting_classification.get("category", ""))

        # 验证最终 Manifest 分类 = 最后一次 override
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == SEQUENCE[-1]["category"]
        assert manifest["classification"]["subcategory"] == SEQUENCE[-1]["subcategory"]
        assert manifest["classification"]["role"] == SEQUENCE[-1]["role"]

        # 验证 History Decision 顺序与操作顺序一致
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 5

        for i, dec in enumerate(decisions):
            expected_cat = SEQUENCE[i]["category"]
            actual_cat = dec.resulting_classification.get("category", "")
            assert actual_cat == expected_cat, (
                f"Decision {i+1} 的 category 应为 {expected_cat}，"
                f"实际 {actual_cat}"
            )

        # 验证 SQLite assets 表一致
        asset_rows = query_sqlite(
            db_path,
            "SELECT category, subcategory, role FROM assets WHERE asset_id = ?",
            (asset_id,),
        )
        assert len(asset_rows) == 1
        assert asset_rows[0][0] == SEQUENCE[-1]["category"]
        assert asset_rows[0][1] == SEQUENCE[-1]["subcategory"]
        assert asset_rows[0][2] == SEQUENCE[-1]["role"]

        print("✅ 序列 A：连续 override A→B→C→D→E — History 顺序和最终状态正确")
    finally:
        cleanup_test_env(tmp_dir)


def test_sequence_b_idempotent_request_id():
    """
    序列 B：相同 request_id 重复提交（幂等性）。

    验证：
    1. 第一次 override 成功
    2. 使用相同 request_id 再次提交 → 返回幂等结果（candidate_id 为空）
    3. History 中不重复产生 Decision
    4. Manifest 分类不变
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 第一次 override
        version = _get_current_version(service, asset_id)
        params = _make_override_params(
            asset_id, version, request_id="idempotent_test_001"
        )
        result1 = service._submit_override(params)
        assert result1.get("candidate_id"), "第一次 override 应返回 candidate_id"
        assert not result1.get("idempotent"), "第一次不应是幂等返回"

        # 使用相同 request_id 再次提交
        version2 = _get_current_version(service, asset_id)
        params2 = _make_override_params(
            asset_id, version2, request_id="idempotent_test_001",
            category="prop", subcategory="furniture", role="decoration",
        )
        result2 = service._submit_override(params2)

        # 验证幂等返回
        assert result2.get("idempotent") == True, (
            "相同 request_id 应返回幂等结果"
        )
        assert result2.get("candidate_id") == "", (
            "幂等返回时 candidate_id 应为空"
        )
        assert result2.get("decision_id") == "", (
            "幂等返回时 decision_id 应为空"
        )

        # 验证 History 中只有 1 条 Decision
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1, (
            f"幂等提交不应产生新 Decision，应有 1 条，实际 {len(decisions)}"
        )

        # 验证 Manifest 分类仍是第一次的值（architecture）
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture", (
            "幂等提交不应改变 Manifest 分类"
        )

        print("✅ 序列 B：相同 request_id 重复提交 — 幂等性验证通过")
    finally:
        cleanup_test_env(tmp_dir)


def test_sequence_c_exception_then_continue():
    """
    序列 C：异常后继续操作 — 第一次失败，第二次成功。

    验证：
    1. 第一次 override 失败（SQLite trigger）
    2. 移除故障
    3. 第二次 override 成功
    4. 三者最终状态一致
    5. History 中只有 1 条 Decision（不积累失败状态的记录）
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
            _do_override(service, asset_id)
            assert False, "第一次操作应失败"
        except ClassificationHistoryError:
            pass

        # 移除 trigger
        conn = sqlite3.connect(db_path)
        conn.execute("DROP TRIGGER fail_event_insert")
        conn.commit()
        conn.close()

        # 第二次：正常操作
        result = _do_override(service, asset_id)
        assert result.get("candidate_id"), "第二次操作应成功"

        # 验证三者一致
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1, (
            f"应有 1 条 Decision（不积累失败），实际 {len(decisions)}"
        )

        candidates = repo.get_candidates(asset_key)
        assert len(candidates) == 1, (
            f"应有 1 条 Candidate（不积累失败），实际 {len(candidates)}"
        )

        # SQLite 也应一致
        cand_rows = query_sqlite(
            db_path,
            "SELECT category FROM classification_candidates WHERE asset_key = ?",
            (asset_key,),
        )
        assert len(cand_rows) == 1
        assert cand_rows[0][0] == "architecture"

        print("✅ 序列 C：异常后继续操作 — 不积累错误状态")
    finally:
        cleanup_test_env(tmp_dir)


def test_sequence_d_multiple_failures_then_success():
    """
    序列 D：连续失败与恢复 — 多次失败后成功，验证不积累错误状态。

    验证：
    1. 第一次失败（trigger）
    2. 第二次失败（trigger）
    3. 移除 trigger
    4. 第三次成功
    5. History 中只有 1 条 Decision
    6. SQLite 中只有 1 条 Candidate
    7. Manifest 分类 = 第三次的分类
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 创建 trigger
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

        # 第一次失败
        try:
            _do_override(service, asset_id)
        except ClassificationHistoryError:
            pass

        # 第二次失败
        try:
            _do_override(service, asset_id)
        except ClassificationHistoryError:
            pass

        # 移除 trigger
        conn = sqlite3.connect(db_path)
        conn.execute("DROP TRIGGER fail_event_insert")
        conn.commit()
        conn.close()

        # 第三次成功
        result = _do_override(service, asset_id)
        assert result.get("candidate_id"), "第三次操作应成功"

        # 验证不积累错误状态
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1, (
            f"应有 1 条 Decision（2次失败不积累），实际 {len(decisions)}"
        )

        candidates = repo.get_candidates(asset_key)
        assert len(candidates) == 1, (
            f"应有 1 条 Candidate（2次失败不积累），实际 {len(candidates)}"
        )

        # SQLite 也应只有 1 条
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

        # Manifest 分类正确
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture"

        print("✅ 序列 D：连续失败与恢复 — 不积累错误状态")
    finally:
        cleanup_test_env(tmp_dir)


def test_sequence_e_version_conflict():
    """
    序列 E：版本冲突场景 — 使用旧版本号提交，验证 CONFLICT 错误。

    验证：
    1. 第一次 override 成功（version=v1）
    2. 使用旧版本号 v1 再次提交 → 抛出 _ConflictError
    3. ConflictError 中包含当前分类数据和最新 version
    4. Manifest 分类不变（仍是第一次的值）
    5. History 中只有 1 条 Decision
    """
    tmp_dir, manifest_dir, history_dir, db_path = setup_test_env()
    try:
        record, manifest_path = create_test_manifest(manifest_dir, db_path)
        asset_id = "test_asset_001"

        service = ClassificationUIService(tmp_dir)
        asset_key = service._get_asset_key(asset_id)

        # 第一次 override 成功
        version_v1 = _get_current_version(service, asset_id)
        result1 = _do_override(service, asset_id)
        assert result1.get("candidate_id"), "第一次 override 应成功"

        # 获取第一次后的新版本号
        version_v2 = _get_current_version(service, asset_id)
        assert version_v1 != version_v2, (
            "override 后版本号应已更新"
        )

        # 使用旧版本号 v1 再次提交 → 应抛出 _ConflictError
        conflict_raised = False
        conflict_details = None
        try:
            params = _make_override_params(
                asset_id, version_v1,
                category="prop", subcategory="furniture", role="decoration",
            )
            service._submit_override(params)
        except _ConflictError as e:
            conflict_raised = True
            conflict_details = e.details

        assert conflict_raised, "使用旧版本号应抛出 _ConflictError"

        # 验证 ConflictError 中包含当前分类数据和最新 version
        assert conflict_details is not None
        assert "current" in conflict_details, "ConflictError 应包含 current 分类数据"
        assert "version" in conflict_details, "ConflictError 应包含最新 version"
        assert conflict_details["version"] == version_v2, (
            "ConflictError 中的 version 应为最新版本号"
        )

        # 验证 Manifest 分类不变（仍是第一次的 architecture）
        from manifest_writer import load_manifest
        manifest = load_manifest(manifest_path)
        assert manifest["classification"]["category"] == "architecture", (
            "版本冲突不应改变 Manifest 分类"
        )

        # 验证 History 中只有 1 条 Decision
        from classifier.history import ClassificationHistoryRepository
        repo = ClassificationHistoryRepository(history_dir, db_path)
        decisions = repo.get_decisions(asset_key)
        assert len(decisions) == 1, (
            f"版本冲突不应产生新 Decision，应有 1 条，实际 {len(decisions)}"
        )

        print("✅ 序列 E：版本冲突 — 使用旧版本号提交被正确拒绝")
    finally:
        cleanup_test_env(tmp_dir)


if __name__ == "__main__":
    tests = [
        test_sequence_a_consecutive_overrides_order,
        test_sequence_b_idempotent_request_id,
        test_sequence_c_exception_then_continue,
        test_sequence_d_multiple_failures_then_success,
        test_sequence_e_version_conflict,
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
    print(f"连续操作与幂等性测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    sys.exit(0 if failed == 0 else 1)
